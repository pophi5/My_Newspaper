"""Full-text article extractor using Jina Reader with automatic Trafilatura fallback."""

from __future__ import annotations

import logging
import re
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass

import requests
import trafilatura

from src.config import Settings
from src.fetcher import Article

logger = logging.getLogger(__name__)

JINA_READER_BASE = "https://r.jina.ai/"
MIN_VALID_TEXT_LENGTH = 150

_JINA_BLOCK_MARKERS = (
    "verify you are human",
    "enable javascript and cookies to continue",
    "access denied",
    "403 forbidden",
    "just a moment...",
    "attention required! | cloudflare",
)

_IMAGE_MD_RE = re.compile(r"!\[[^\]]*\]\([^)]+\)")
_MULTI_NEWLINE_RE = re.compile(r"\n{3,}")


@dataclass
class ExtractionStats:
    """Summary metrics for an extraction batch."""

    total: int = 0
    jina_ok: int = 0
    trafilatura_ok: int = 0
    rss_fallback: int = 0


def _clean_jina_markdown(raw_text: str) -> str:
    """Strip Jina Reader preamble headers and noisy image markdown."""
    text = raw_text.strip()
    marker = "Markdown Content:"
    if marker in text:
        text = text.split(marker, 1)[1].strip()

    # Remove inline markdown images that bloat tokens without adding factual content
    text = _IMAGE_MD_RE.sub("", text)
    text = _MULTI_NEWLINE_RE.sub("\n\n", text)
    return text.strip()


def _is_usable_text(text: str) -> bool:
    if not text or len(text.strip()) < MIN_VALID_TEXT_LENGTH:
        return False
    lowered = text[:600].lower()
    if any(marker in lowered for marker in _JINA_BLOCK_MARKERS):
        return False
    return True


def _truncate_text(text: str, max_chars: int) -> str:
    cleaned = text.strip()
    if len(cleaned) <= max_chars:
        return cleaned
    truncated = cleaned[:max_chars]
    # Prefer cutting cleanly at last whitespace to avoid broken words
    last_space = truncated.rfind(" ")
    if last_space > int(max_chars * 0.8):
        truncated = truncated[:last_space]
    return truncated.rstrip() + "…"


def extract_via_jina(url: str, settings: Settings) -> str | None:
    """Fetch clean article text via Jina Reader (https://r.jina.ai/<url>)."""
    jina_url = f"{JINA_READER_BASE}{url}"
    headers = {
        "User-Agent": settings.user_agent,
        "Accept": "text/plain",
        "X-Return-Format": "markdown",
    }
    if settings.jina_api_key:
        headers["Authorization"] = f"Bearer {settings.jina_api_key}"

    try:
        resp = requests.get(
            jina_url,
            headers=headers,
            timeout=settings.request_timeout_seconds,
        )
        if resp.status_code != 200:
            logger.debug("Jina Reader HTTP %d for %s", resp.status_code, url)
            return None

        cleaned = _clean_jina_markdown(resp.text)
        if not _is_usable_text(cleaned):
            logger.debug("Jina Reader returned unusable/short content for %s", url)
            return None
        return cleaned
    except requests.RequestException as exc:
        logger.debug("Jina Reader error for %s: %s", url, exc)
        return None


def extract_via_trafilatura(url: str, settings: Settings) -> str | None:
    """Fallback extraction using direct HTTP fetch + Trafilatura."""
    headers = {
        "User-Agent": settings.user_agent,
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        "Accept-Language": "vi-VN,vi;q=0.9,en-US;q=0.8,en;q=0.7",
    }
    try:
        resp = requests.get(
            url,
            headers=headers,
            timeout=settings.request_timeout_seconds,
        )
        if resp.status_code != 200 or not resp.text:
            logger.debug("Direct fetch HTTP %d for %s", resp.status_code, url)
            return None

        extracted = trafilatura.extract(
            resp.text,
            url=url,
            include_comments=False,
            include_tables=False,
            favor_precision=True,
            no_fallback=False,
        )
        if extracted and _is_usable_text(extracted):
            return extracted.strip()
        return None
    except Exception as exc:
        logger.debug("Trafilatura fallback error for %s: %s", url, exc)
        return None


def extract_article_content(article: Article, settings: Settings) -> Article:
    """Populate `article.full_text` via Jina Reader, falling back to Trafilatura then RSS summary."""
    text = extract_via_jina(article.url, settings)
    if text:
        article.full_text = _truncate_text(text, settings.max_chars_per_article)
        article.extraction_method = "jina"
        return article

    logger.info("Jina Reader thất bại/timeout -> fallback Trafilatura: %s", article.url)
    text = extract_via_trafilatura(article.url, settings)
    if text:
        article.full_text = _truncate_text(text, settings.max_chars_per_article)
        article.extraction_method = "trafilatura"
        return article

    logger.warning("Không trích xuất được toàn văn, dùng tóm tắt RSS: %s", article.url)
    fallback_text = article.summary_rss or article.title
    article.full_text = _truncate_text(fallback_text, settings.max_chars_per_article)
    article.extraction_method = "rss_summary"
    return article


def extract_all_articles(
    articles_by_category: dict[str, list[Article]],
    settings: Settings,
    max_workers: int = 4,
) -> ExtractionStats:
    """Extract full text concurrently for all fetched articles across categories."""
    all_articles = [
        article
        for articles in articles_by_category.values()
        for article in articles
    ]
    stats = ExtractionStats(total=len(all_articles))
    if not all_articles:
        return stats

    worker_count = max(1, min(max_workers, len(all_articles)))
    with ThreadPoolExecutor(max_workers=worker_count) as executor:
        future_map = {
            executor.submit(extract_article_content, article, settings): article
            for article in all_articles
        }
        for future in as_completed(future_map):
            article = future_map[future]
            try:
                future.result()
            except Exception as exc:
                logger.error("Lỗi ngoại lệ khi trích xuất %s: %s", article.url, exc)
                article.full_text = _truncate_text(
                    article.summary_rss or article.title,
                    settings.max_chars_per_article,
                )
                article.extraction_method = "rss_summary"

            if article.extraction_method == "jina":
                stats.jina_ok += 1
            elif article.extraction_method == "trafilatura":
                stats.trafilatura_ok += 1
            else:
                stats.rss_fallback += 1

    logger.info(
        "Hoàn tất trích xuất %d bài: Jina=%d | Trafilatura=%d | RSS fallback=%d",
        stats.total,
        stats.jina_ok,
        stats.trafilatura_ok,
        stats.rss_fallback,
    )
    return stats
