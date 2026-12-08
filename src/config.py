"""Configuration, verified RSS sources, edition slots, and environment settings for Daily News Agent."""

from __future__ import annotations

import os
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path

from dotenv import load_dotenv

# Paths
ROOT_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT_DIR / "data"
SENT_ARTICLES_PATH = DATA_DIR / "sent_articles.json"
PREVIEW_HTML_PATH = ROOT_DIR / "preview.html"
DOCS_DIR = ROOT_DIR / "docs"
DOCS_ARCHIVE_DIR = DOCS_DIR / "archive"

VN_TZ = timezone(timedelta(hours=7))

# Load .env if present (does not override existing environment variables)
load_dotenv(ROOT_DIR / ".env")


@dataclass(frozen=True)
class RSSSource:
    """Represents a single RSS/Atom news feed source."""

    name: str
    url: str
    category: str
    language: str = "vi"


CATEGORY_ORDER: tuple[str, ...] = ("AI", "Kinh tế", "Chính trị")

CATEGORY_DISPLAY_TITLES: dict[str, str] = {
    "AI": "I. AI & Công nghệ",
    "Kinh tế": "II. Kinh tế & Tài chính",
    "Chính trị": "III. Chính trị & Thế giới",
}

EDITION_ORDER: tuple[str, ...] = ("sang", "toi")

EDITION_META: dict[str, dict[str, str]] = {
    "sang": {
        "label": "Bản tin Sáng",
        "short_label": "Sáng",
        "icon": "☀️",
        "schedule_hint": "07:00",
        "headline_prefix": "☀️ BẢN TIN SÁNG",
    },
    "toi": {
        "label": "Bản tin Tối",
        "short_label": "Tối",
        "icon": "🌙",
        "schedule_hint": "19:30",
        "headline_prefix": "🌙 BẢN TIN TỐI",
    },
}


def detect_edition_slot(now_utc: datetime | None = None) -> str:
    """Auto-detect 'sang' (morning) or 'toi' (evening) based on Vietnam time (GMT+7)."""
    now_vn = (now_utc or datetime.now(timezone.utc)).astimezone(VN_TZ)
    return "sang" if now_vn.hour < 14 else "toi"


# All 25 RSS URLs verified live (HTTP 200 + valid RSS/Atom XML)
RSS_SOURCES: dict[str, list[RSSSource]] = {
    "AI": [
        RSSSource(
            name="Báo Chính phủ (KH&CN)",
            url="https://baochinhphu.vn/khoa-hoc-cong-nghe.rss",
            category="AI",
            language="vi",
        ),
        RSSSource(
            name="VietnamPlus (TTXVN)",
            url="https://www.vietnamplus.vn/rss/cong-nghe-318.rss",
            category="AI",
            language="vi",
        ),
        RSSSource(
            name="VnExpress Khoa học & Công nghệ",
            url="https://vnexpress.net/rss/khoa-hoc-cong-nghe.rss",
            category="AI",
            language="vi",
        ),
        RSSSource(
            name="MIT Technology Review",
            url="https://www.technologyreview.com/feed/",
            category="AI",
            language="en",
        ),
        RSSSource(
            name="The Verge",
            url="https://www.theverge.com/rss/ai-artificial-intelligence/index.xml",
            category="AI",
            language="en",
        ),
        RSSSource(
            name="TechCrunch AI",
            url="https://techcrunch.com/category/artificial-intelligence/feed/",
            category="AI",
            language="en",
        ),
        RSSSource(
            name="Ars Technica",
            url="https://feeds.arstechnica.com/arstechnica/index",
            category="AI",
            language="en",
        ),
        RSSSource(
            name="OpenAI News",
            url="https://openai.com/news/rss.xml",
            category="AI",
            language="en",
        ),
    ],
    "Kinh tế": [
        RSSSource(
            name="Báo Chính phủ (Kinh tế)",
            url="https://baochinhphu.vn/kinh-te.rss",
            category="Kinh tế",
            language="vi",
        ),
        RSSSource(
            name="VietnamPlus (TTXVN)",
            url="https://www.vietnamplus.vn/rss/kinh-te-311.rss",
            category="Kinh tế",
            language="vi",
        ),
        RSSSource(
            name="VnExpress Kinh doanh",
            url="https://vnexpress.net/rss/kinh-doanh.rss",
            category="Kinh tế",
            language="vi",
        ),
        RSSSource(
            name="VnEconomy",
            url="https://vneconomy.vn/tin-moi.rss",
            category="Kinh tế",
            language="vi",
        ),
        RSSSource(
            name="BBC Business",
            url="https://feeds.bbci.co.uk/news/business/rss.xml",
            category="Kinh tế",
            language="en",
        ),
        RSSSource(
            name="CNBC Economy",
            url="https://search.cnbc.com/rs/search/combinedcms/view.xml?partnerId=wrss01&id=20910258",
            category="Kinh tế",
            language="en",
        ),
        RSSSource(
            name="Financial Times",
            url="https://www.ft.com/rss/home",
            category="Kinh tế",
            language="en",
        ),
        RSSSource(
            name="The Economist",
            url="https://www.economist.com/finance-and-economics/rss.xml",
            category="Kinh tế",
            language="en",
        ),
    ],
    "Chính trị": [
        RSSSource(
            name="Báo Chính phủ",
            url="https://baochinhphu.vn/chinh-tri.rss",
            category="Chính trị",
            language="vi",
        ),
        RSSSource(
            name="Báo Nhân Dân",
            url="https://nhandan.vn/rss/chinhtri-1171.rss",
            category="Chính trị",
            language="vi",
        ),
        RSSSource(
            name="VietnamPlus (TTXVN)",
            url="https://www.vietnamplus.vn/rss/chinh-tri-209.rss",
            category="Chính trị",
            language="vi",
        ),
        RSSSource(
            name="VnExpress Thời sự",
            url="https://vnexpress.net/rss/thoi-su.rss",
            category="Chính trị",
            language="vi",
        ),
        RSSSource(
            name="VnExpress Thế giới",
            url="https://vnexpress.net/rss/the-gioi.rss",
            category="Chính trị",
            language="vi",
        ),
        RSSSource(
            name="BBC World",
            url="https://feeds.bbci.co.uk/news/world/rss.xml",
            category="Chính trị",
            language="en",
        ),
        RSSSource(
            name="Al Jazeera",
            url="https://www.aljazeera.com/xml/rss/all.xml",
            category="Chính trị",
            language="en",
        ),
        RSSSource(
            name="UN News",
            url="https://news.un.org/feed/subscribe/en/news/all/rss.xml",
            category="Chính trị",
            language="en",
        ),
        RSSSource(
            name="France 24",
            url="https://www.france24.com/en/rss",
            category="Chính trị",
            language="en",
        ),
    ],
}

_PLACEHOLDER_PREFIXES = ("your_", "changeme", "replace_")


def _clean_env(name: str, default: str = "") -> str:
    value = os.getenv(name, default).strip()
    if any(value.lower().startswith(p) for p in _PLACEHOLDER_PREFIXES):
        return ""
    return value


def _int_env(name: str, default: int) -> int:
    raw = os.getenv(name, "").strip()
    if not raw:
        return default
    try:
        return int(raw)
    except ValueError:
        return default


def _bool_env(name: str, default: bool) -> bool:
    raw = os.getenv(name, "").strip().lower()
    if not raw:
        return default
    return raw in ("1", "true", "yes", "on")


@dataclass(frozen=True)
class Settings:
    """Runtime configuration loaded from environment variables."""

    gemini_api_key: str
    gemini_model: str
    telegram_bot_token: str
    telegram_chat_id: str
    jina_api_key: str
    publish_github_pages: bool
    pages_archive_days: int
    lookback_hours: int
    retention_days: int
    max_articles_per_category: int
    max_chars_per_article: int
    request_timeout_seconds: int
    user_agent: str

    @classmethod
    def from_env(cls) -> "Settings":
        return cls(
            gemini_api_key=_clean_env("GEMINI_API_KEY"),
            gemini_model=os.getenv("GEMINI_MODEL", "gemini-2.5-flash").strip() or "gemini-2.5-flash",
            telegram_bot_token=_clean_env("TELEGRAM_BOT_TOKEN"),
            telegram_chat_id=_clean_env("TELEGRAM_CHAT_ID"),
            jina_api_key=_clean_env("JINA_API_KEY"),
            publish_github_pages=_bool_env("PUBLISH_GITHUB_PAGES", True),
            pages_archive_days=_int_env("PAGES_ARCHIVE_DAYS", 60),
            lookback_hours=_int_env("LOOKBACK_HOURS", 24),
            retention_days=_int_env("RETENTION_DAYS", 7),
            max_articles_per_category=_int_env("MAX_ARTICLES_PER_CATEGORY", 14),
            max_chars_per_article=_int_env("MAX_CHARS_PER_ARTICLE", 4000),
            request_timeout_seconds=_int_env("REQUEST_TIMEOUT_SECONDS", 20),
            user_agent=(
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/126.0.0.0 Safari/537.36"
            ),
        )
