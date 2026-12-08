"""RSS feed fetcher with UTC normalization, 24h filtering, and sent-history deduplication."""

from __future__ import annotations

import calendar
import html
import json
import logging
import re
from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any
from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse

import feedparser
import requests
from dateutil import parser as date_parser

from src.config import CATEGORY_ORDER, RSS_SOURCES, VN_TZ, RSSSource, Settings

logger = logging.getLogger(__name__)

_TRACKING_PARAMS = {
    "utm_source",
    "utm_medium",
    "utm_campaign",
    "utm_term",
    "utm_content",
    "utm_id",
    "fbclid",
    "gclid",
    "mc_cid",
    "mc_eid",
    "at_medium",
    "at_campaign",
}
_HTML_TAG_RE = re.compile(r"<[^>]+>")


@dataclass
class Article:
    """Normalized news article structure passed across pipeline stages."""

    category: str
    source_name: str
    title: str
    url: str
    published_at: str  # ISO-8601 UTC string
    summary_rss: str = ""
    full_text: str = ""
    extraction_method: str = ""

    def to_llm_payload(self) -> dict[str, str]:
        """Serialize fixed metadata + extracted text for strict citation in Gemini."""
        return {
            "category": self.category,
            "source_name": self.source_name,
            "title": self.title,
            "url": self.url,
            "published_at": self.published_at,
            "full_text": self.full_text,
        }


def normalize_url(url: str) -> str:
    """Normalize article URL by stripping tracking query params and fragments."""
    raw = (url or "").strip()
    if not raw:
        return ""
    try:
        parsed = urlparse(raw)
        filtered_query = [
            (k, v)
            for k, v in parse_qsl(parsed.query, keep_blank_values=False)
            if k.lower() not in _TRACKING_PARAMS
        ]
        clean_query = urlencode(filtered_query)
        cleaned = parsed._replace(query=clean_query, fragment="")
        return urlunparse(cleaned)
    except Exception:
        return raw


def _clean_html_snippet(text: str) -> str:
    if not text:
        return ""
    no_tags = _HTML_TAG_RE.sub(" ", text)
    unescaped = html.unescape(no_tags)
    return re.sub(r"\s+", " ", unescaped).strip()


def parse_entry_published_utc(
    entry: Any,
    default_tz: timezone = timezone.utc,
) -> datetime | None:
    """Extract and normalize an RSS/Atom entry timestamp to timezone-aware UTC.

    For feeds that emit naive local timestamps (e.g. baochinhphu.vn in GMT+7),
    `default_tz` ensures accurate conversion into UTC.
    """
    for field in ("published", "updated", "created"):
        raw_str = entry.get(field)
        if raw_str and isinstance(raw_str, str):
            try:
                dt = date_parser.parse(raw_str)
                if dt.tzinfo is None:
                    dt = dt.replace(tzinfo=default_tz)
                return dt.astimezone(timezone.utc)
            except (ValueError, TypeError, OverflowError):
                continue

    for field in ("published_parsed", "updated_parsed", "created_parsed"):
        parsed_struct = entry.get(field)
        if parsed_struct:
            try:
                ts = calendar.timegm(parsed_struct)
                return datetime.fromtimestamp(ts, tz=timezone.utc)
            except (OverflowError, OSError, ValueError, TypeError):
                continue

    return None


def load_sent_articles(path: Path) -> dict[str, str]:
    """Load previously sent article URLs mapped to their UTC ISO timestamps."""
    if not path.exists():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(data, dict):
            return {str(k): str(v) for k, v in data.items()}
        logger.warning("Unexpected format in %s; resetting sent history.", path)
        return {}
    except Exception as exc:
        logger.warning("Failed to read %s (%s); starting with empty history.", path, exc)
        return {}


def prune_sent_articles(
    sent_articles: dict[str, str],
    retention_days: int = 7,
    now_utc: datetime | None = None,
) -> dict[str, str]:
    """Remove sent article URLs older than `retention_days`."""
    now = now_utc or datetime.now(timezone.utc)
    cutoff = now - timedelta(days=retention_days)
    pruned: dict[str, str] = {}

    for url, ts_str in sent_articles.items():
        try:
            dt = date_parser.parse(ts_str)
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
            dt_utc = dt.astimezone(timezone.utc)
            if dt_utc >= cutoff:
                pruned[url] = dt_utc.isoformat()
        except Exception:
            # Drop malformed timestamps during cleanup
            continue

    removed_count = len(sent_articles) - len(pruned)
    if removed_count > 0:
        logger.info("Pruned %d expired URL(s) older than %d days.", removed_count, retention_days)
    return pruned


def save_sent_articles(
    path: Path,
    sent_articles: dict[str, str],
    retention_days: int = 7,
    now_utc: datetime | None = None,
) -> dict[str, str]:
    """Prune old history and persist sent article URLs atomically."""
    cleaned = prune_sent_articles(sent_articles, retention_days=retention_days, now_utc=now_utc)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = path.with_suffix(".json.tmp")
    tmp_path.write_text(
        json.dumps(cleaned, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    tmp_path.replace(path)
    return cleaned


def _fetch_single_source(
    source: RSSSource,
    cutoff_utc: datetime,
    now_utc: datetime,
    sent_urls: set[str],
    settings: Settings,
) -> list[tuple[datetime, Article]]:
    """Fetch and filter recent unseen articles from one RSS feed."""
    headers = {
        "User-Agent": settings.user_agent,
        "Accept": "application/rss+xml, application/atom+xml, application/xml, text/xml;q=0.9, */*;q=0.8",
    }
    resp = requests.get(source.url, headers=headers, timeout=settings.request_timeout_seconds)
    resp.raise_for_status()

    parsed = feedparser.parse(resp.content)
    if parsed.bozo and not parsed.entries:
        raise ValueError(f"Malformed feed XML: {parsed.bozo_exception}")

    future_tolerance = now_utc + timedelta(minutes=15)
    collected: list[tuple[datetime, Article]] = []
    seen_in_feed: set[str] = set()

    default_tz = VN_TZ if source.language == "vi" else timezone.utc

    for entry in parsed.entries:
        raw_link = entry.get("link") or entry.get("id") or ""
        url = normalize_url(raw_link)
        if not url or not url.startswith(("http://", "https://")):
            continue
        if url in sent_urls or url in seen_in_feed:
            continue

        published_utc = parse_entry_published_utc(entry, default_tz=default_tz)
        if published_utc is None:
            continue
        if published_utc < cutoff_utc or published_utc > future_tolerance:
            continue

        title = _clean_html_snippet(entry.get("title", ""))
        if not title:
            continue

        raw_summary = entry.get("summary") or entry.get("description") or ""
        summary_rss = _clean_html_snippet(raw_summary)

        seen_in_feed.add(url)
        collected.append(
            (
                published_utc,
                Article(
                    category=source.category,
                    source_name=source.name,
                    title=title,
                    url=url,
                    published_at=published_utc.isoformat(),
                    summary_rss=summary_rss,
                ),
            )
        )

    # Sort newest first within this source
    collected.sort(key=lambda item: item[0], reverse=True)
    return collected


def _interleave_by_source(
    source_buckets: list[list[Article]],
    max_items: int,
) -> list[Article]:
    """Round-robin interleave articles across sources so every outlet is represented."""
    selected: list[Article] = []
    seen_urls: set[str] = set()
    index = 0

    while len(selected) < max_items:
        added_this_round = False
        for bucket in source_buckets:
            if index < len(bucket):
                article = bucket[index]
                if article.url not in seen_urls:
                    selected.append(article)
                    seen_urls.add(article.url)
                    if len(selected) >= max_items:
                        break
                added_this_round = True
        if not added_this_round:
            break
        index += 1

    return selected


def fetch_all_articles(
    settings: Settings,
    sent_articles: dict[str, str],
    now_utc: datetime | None = None,
) -> dict[str, list[Article]]:
    """Fetch recent, unsent articles across all configured RSS categories."""
    now = now_utc or datetime.now(timezone.utc)
    cutoff = now - timedelta(hours=settings.lookback_hours)
    sent_urls = {normalize_url(u) for u in sent_articles.keys()}

    results: dict[str, list[Article]] = defaultdict(list)

    for category in CATEGORY_ORDER:
        sources = RSS_SOURCES.get(category, [])
        per_source_articles: list[list[Article]] = []

        for source in sources:
            try:
                items = _fetch_single_source(
                    source=source,
                    cutoff_utc=cutoff,
                    now_utc=now,
                    sent_urls=sent_urls,
                    settings=settings,
                )
                articles = [article for _, article in items]
                logger.info(
                    "[%s] %-30s -> %2d bài mới trong %dh qua",
                    category,
                    source.name,
                    len(articles),
                    settings.lookback_hours,
                )
                if articles:
                    per_source_articles.append(articles)
            except Exception as exc:
                logger.error(
                    "[%s] Lỗi khi đọc RSS '%s' (%s): %s",
                    category,
                    source.name,
                    source.url,
                    exc,
                )

        selected = _interleave_by_source(
            per_source_articles,
            max_items=settings.max_articles_per_category,
        )
        results[category] = selected
        logger.info(
            "[%s] Tổng chọn lọc đưa vào trích xuất: %d bài (giới hạn %d)",
            category,
            len(selected),
            settings.max_articles_per_category,
        )

    return dict(results)
