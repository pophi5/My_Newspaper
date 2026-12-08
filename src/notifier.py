"""Telegram HTML notifier with safe escaping, tag-aware chunking (<=4096 chars), and preview HTML export."""

from __future__ import annotations

import html
import logging
import re
import time
from html.parser import HTMLParser
from pathlib import Path

import requests

from src.config import Settings

logger = logging.getLogger(__name__)

TELEGRAM_MAX_LENGTH = 4096
TELEGRAM_API_BASE = "https://api.telegram.org"

# Tags officially supported by Telegram Bot API HTML parse mode
_ALLOWED_TAGS = {
    "b",
    "strong",
    "i",
    "em",
    "u",
    "ins",
    "s",
    "strike",
    "del",
    "a",
    "code",
    "pre",
    "blockquote",
}

_TAG_TOKEN_RE = re.compile(r"(<[^>]+>)")


class _TelegramHTMLSanitizer(HTMLParser):
    """Sanitize arbitrary HTML into strictly valid Telegram Bot API HTML."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=False)
        self._parts: list[str] = []
        self._open_stack: list[str] = []
        self._skip_depth: int = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        tag_l = tag.lower()
        if tag_l in ("script", "style"):
            self._skip_depth += 1
            return
        if self._skip_depth > 0:
            return
        if tag_l in ("br",):
            self._parts.append("\n")
            return
        if tag_l in ("p", "div", "li", "h1", "h2", "h3", "h4"):
            if self._parts and not self._parts[-1].endswith("\n"):
                self._parts.append("\n")
            if tag_l in ("h1", "h2", "h3", "h4"):
                self._parts.append("<b>")
                self._open_stack.append("b")
            return
        if tag_l not in _ALLOWED_TAGS:
            return

        if tag_l == "a":
            href = ""
            for k, v in attrs:
                if k.lower() == "href" and v:
                    href = v.strip()
                    break
            if href.startswith(("http://", "https://")):
                safe_href = html.escape(html.unescape(href), quote=True)
                self._parts.append(f'<a href="{safe_href}">')
                self._open_stack.append("a")
            return

        self._parts.append(f"<{tag_l}>")
        self._open_stack.append(tag_l)

    def handle_endtag(self, tag: str) -> None:
        tag_l = tag.lower()
        if tag_l in ("script", "style"):
            if self._skip_depth > 0:
                self._skip_depth -= 1
            return
        if self._skip_depth > 0:
            return
        if tag_l in ("p", "div", "li"):
            if self._parts and not self._parts[-1].endswith("\n"):
                self._parts.append("\n")
            return
        if tag_l in ("h1", "h2", "h3", "h4"):
            tag_l = "b"
        if tag_l not in _ALLOWED_TAGS:
            return
        if tag_l in self._open_stack:
            # Close tags in LIFO order up to matching tag
            while self._open_stack:
                top = self._open_stack.pop()
                self._parts.append(f"</{top}>")
                if top == tag_l:
                    break

    def handle_data(self, data: str) -> None:
        if self._skip_depth > 0:
            return
        self._parts.append(html.escape(data, quote=False))

    def handle_entityref(self, name: str) -> None:
        if self._skip_depth > 0:
            return
        # Preserve standard XML/HTML entities safely
        if name in ("amp", "lt", "gt", "quot"):
            self._parts.append(f"&{name};")
        else:
            decoded = html.unescape(f"&{name};")
            self._parts.append(html.escape(decoded, quote=False))

    def handle_charref(self, name: str) -> None:
        if self._skip_depth > 0:
            return
        decoded = html.unescape(f"&#{name};")
        self._parts.append(html.escape(decoded, quote=False))

    def get_html(self) -> str:
        # Auto-close any dangling unclosed tags
        while self._open_stack:
            top = self._open_stack.pop()
            self._parts.append(f"</{top}>")
        result = "".join(self._parts)
        result = re.sub(r"\n{3,}", "\n\n", result)
        return result.strip()


def sanitize_telegram_html(raw_html: str) -> str:
    """Convert raw HTML into safe, balanced Telegram HTML."""
    parser = _TelegramHTMLSanitizer()
    parser.feed(raw_html)
    parser.close()
    return parser.get_html()


def _track_open_tags(text: str) -> list[tuple[str, str]]:
    """Return stack of (tag_name, full_opening_tag) still open at the end of `text`."""
    stack: list[tuple[str, str]] = []
    for token in _TAG_TOKEN_RE.findall(text):
        if token.startswith("</"):
            close_name = token[2:-1].strip().lower()
            for i in range(len(stack) - 1, -1, -1):
                if stack[i][0] == close_name:
                    stack.pop(i)
                    break
        elif not token.endswith("/>"):
            inner = token[1:-1].strip()
            if inner:
                tag_name = inner.split()[0].lower()
                if tag_name in _ALLOWED_TAGS:
                    stack.append((tag_name, token))
    return stack


def _safe_split_index(text: str, limit: int) -> int:
    """Find a split index <= limit that prefers paragraph/line/space breaks and never splits inside an HTML tag."""
    if len(text) <= limit:
        return len(text)

    candidate = text[:limit]

    # Avoid cutting inside an incomplete HTML tag `<...`
    last_lt = candidate.rfind("<")
    last_gt = candidate.rfind(">")
    if last_lt > last_gt:
        candidate = candidate[:last_lt]

    # Prefer splitting at double newline, then single newline, then space
    for sep in ("\n\n", "\n", " "):
        idx = candidate.rfind(sep)
        if idx > int(len(candidate) * 0.35):
            return idx + len(sep)

    return max(1, len(candidate))


def split_telegram_html(text: str, max_length: int = TELEGRAM_MAX_LENGTH) -> list[str]:
    """Split a Telegram HTML message into valid chunks each <= max_length characters."""
    cleaned = text.strip()
    if len(cleaned) <= max_length:
        return [cleaned]

    # Reserve small headroom for closing/reopening tags across chunk boundaries
    effective_limit = max(500, max_length - 120)
    chunks: list[str] = []
    remaining = cleaned

    while remaining:
        if len(remaining) <= max_length:
            chunks.append(remaining.strip())
            break

        split_at = _safe_split_index(remaining, effective_limit)
        head = remaining[:split_at].rstrip()
        tail = remaining[split_at:].lstrip()

        open_tags = _track_open_tags(head)
        if open_tags:
            closing = "".join(f"</{name}>" for name, _ in reversed(open_tags))
            reopening = "".join(full_tag for _, full_tag in open_tags)
            head = head + closing
            tail = reopening + tail

        chunks.append(head)
        remaining = tail

    return [c for c in chunks if c]


def send_telegram_digest(html_content: str, settings: Settings) -> int:
    """Send HTML news digest to Telegram, automatically splitting long messages."""
    if not settings.telegram_bot_token or not settings.telegram_chat_id:
        raise ValueError(
            "Thiếu TELEGRAM_BOT_TOKEN hoặc TELEGRAM_CHAT_ID trong biến môi trường / file .env."
        )

    safe_html = sanitize_telegram_html(html_content)
    chunks = split_telegram_html(safe_html, max_length=TELEGRAM_MAX_LENGTH)
    endpoint = f"{TELEGRAM_API_BASE}/bot{settings.telegram_bot_token}/sendMessage"

    logger.info("Đang gửi bản tin Telegram (%d phần)...", len(chunks))

    for idx, chunk in enumerate(chunks, start=1):
        payload = {
            "chat_id": settings.telegram_chat_id,
            "text": chunk,
            "parse_mode": "HTML",
            "disable_web_page_preview": True,
        }

        last_error: Exception | None = None
        for attempt in range(1, 4):
            try:
                resp = requests.post(
                    endpoint,
                    json=payload,
                    timeout=settings.request_timeout_seconds,
                )
                if resp.status_code == 429:
                    retry_after = 3
                    try:
                        retry_after = int(resp.json().get("parameters", {}).get("retry_after", 3))
                    except Exception:
                        pass
                    logger.warning("Telegram rate limit (429), đợi %ds rồi thử lại...", retry_after)
                    time.sleep(retry_after)
                    continue

                if resp.status_code != 200:
                    raise RuntimeError(f"Telegram API HTTP {resp.status_code}: {resp.text}")

                body = resp.json()
                if not body.get("ok"):
                    raise RuntimeError(f"Telegram API error: {body}")

                logger.info("Đã gửi thành công phần %d/%d (%d ký tự).", idx, len(chunks), len(chunk))
                last_error = None
                break
            except Exception as exc:
                last_error = exc
                logger.warning("Lỗi gửi phần %d/%d (lần thử %d/3): %s", idx, len(chunks), attempt, exc)
                if attempt < 3:
                    time.sleep(2 * attempt)

        if last_error is not None:
            raise last_error

        # Small delay between consecutive messages to preserve ordering
        if idx < len(chunks):
            time.sleep(0.5)

    return len(chunks)


def save_preview_html(
    telegram_html: str,
    output_path: Path,
    title: str = "Daily News Agent — Preview",
) -> Path:
    """Save the Telegram HTML digest as a clean standalone HTML file for browser inspection."""
    chunks = split_telegram_html(sanitize_telegram_html(telegram_html), max_length=TELEGRAM_MAX_LENGTH)
    rendered_chunks = []
    for idx, chunk in enumerate(chunks, start=1):
        rendered_body = chunk.replace("\n", "<br>\n")
        rendered_chunks.append(
            f'<section class="card">'
            f'<div class="meta">Telegram Message {idx}/{len(chunks)} — {len(chunk)} / {TELEGRAM_MAX_LENGTH} ký tự</div>'
            f'<div class="content">{rendered_body}</div>'
            f"</section>"
        )

    page = f"""<!DOCTYPE html>
<html lang="vi">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>{html.escape(title)}</title>
  <style>
    body {{
      font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, Helvetica, Arial, sans-serif;
      background: #f3f5f9;
      color: #1f2937;
      margin: 0;
      padding: 24px;
      line-height: 1.6;
    }}
    .container {{
      max-width: 780px;
      margin: 0 auto;
    }}
    .card {{
      background: #ffffff;
      border-radius: 12px;
      box-shadow: 0 2px 10px rgba(0, 0, 0, 0.06);
      padding: 24px 28px;
      margin-bottom: 20px;
    }}
    .meta {{
      font-size: 12px;
      color: #6b7280;
      border-bottom: 1px solid #e5e7eb;
      padding-bottom: 8px;
      margin-bottom: 16px;
      font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
    }}
    a {{
      color: #2563eb;
      text-decoration: none;
    }}
    a:hover {{
      text-decoration: underline;
    }}
  </style>
</head>
<body>
  <div class="container">
    {"".join(rendered_chunks)}
  </div>
</body>
</html>
"""
    output_path.write_text(page, encoding="utf-8")
    logger.info("Đã lưu bản nháp HTML tại: %s", output_path)
    return output_path
