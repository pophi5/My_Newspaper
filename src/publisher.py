"""Mobile-first GitHub Pages static site publisher (PWA-ready) for Daily News Agent."""

from __future__ import annotations

import html
import json
import logging
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path

from src.config import DOCS_ARCHIVE_DIR, DOCS_DIR
from src.notifier import sanitize_telegram_html

logger = logging.getLogger(__name__)

VN_TZ = timezone(timedelta(hours=7))

_SECTION_PATTERNS: list[tuple[str, str, str, re.Pattern[str]]] = [
    ("ai", "AI & Công nghệ", "🤖", re.compile(r"<b>\s*I\.\s*AI\b.*?</b>", re.IGNORECASE)),
    ("economy", "Kinh tế & Tài chính", "📈", re.compile(r"<b>\s*II\.\s*Kinh\s*tế\b.*?</b>", re.IGNORECASE)),
    ("politics", "Chính trị & Thế giới", "🌍", re.compile(r"<b>\s*III\.\s*Chính\s*trị\b.*?</b>", re.IGNORECASE)),
]

_ANCHOR_TAG_RE = re.compile(r'<a\s+href="([^"]+)"[^>]*>(.*?)</a>', re.IGNORECASE | re.DOTALL)
_TITLE_LINE_RE = re.compile(r"^<b>\s*☀️?\s*BẢN TIN SÁNG.*?</b>\s*$", re.IGNORECASE)


def _enhance_links_for_web(fragment: str) -> str:
    """Open citation links in new tabs with safe rel attributes and pill styling."""
    return _ANCHOR_TAG_RE.sub(
        r'<a class="source-link" href="\1" target="_blank" rel="noopener noreferrer">\2 ↗</a>',
        fragment,
    )


def _parse_digest_to_sections(telegram_html: str) -> tuple[str, list[dict[str, object]]]:
    """Parse validated Telegram HTML digest into structured sections and news items for web layout."""
    cleaned = sanitize_telegram_html(telegram_html)
    lines = [line.strip() for line in cleaned.splitlines()]

    headline = ""
    sections: list[dict[str, object]] = []
    current_section: dict[str, object] | None = None
    current_item_lines: list[str] = []

    def _flush_item() -> None:
        nonlocal current_item_lines
        if current_section is not None and current_item_lines:
            raw_item = "\n".join(current_item_lines).strip()
            if raw_item:
                items = current_section["items"]
                assert isinstance(items, list)
                items.append(raw_item)
        current_item_lines = []

    for line in lines:
        if not line:
            _flush_item()
            continue

        if not headline and _TITLE_LINE_RE.match(line):
            headline = html.unescape(re.sub(r"</?b>", "", line, flags=re.IGNORECASE).strip())
            continue

        matched_section = None
        for sec_id, sec_label, sec_icon, pattern in _SECTION_PATTERNS:
            if pattern.search(line):
                raw_h = html.unescape(re.sub(r"</?b>", "", line, flags=re.IGNORECASE).strip())
                matched_section = (sec_id, sec_label, sec_icon, raw_h)
                break

        if matched_section is not None:
            _flush_item()
            sec_id, sec_label, sec_icon, raw_heading = matched_section
            current_section = {
                "id": sec_id,
                "label": sec_label,
                "icon": sec_icon,
                "heading": raw_heading,
                "items": [],
            }
            sections.append(current_section)
            continue

        if current_section is None:
            current_section = {
                "id": "overview",
                "label": "Điểm tin",
                "icon": "📰",
                "heading": "Điểm tin nổi bật",
                "items": [],
            }
            sections.append(current_section)

        if line.startswith(("•", "-", "▪")):
            _flush_item()
            current_item_lines.append(line.lstrip("•-▪ ").strip())
        else:
            current_item_lines.append(line)

    _flush_item()
    return headline, sections


def _render_item_card(raw_item: str) -> str:
    """Render a single news bullet into a clean mobile card with separated citation footer."""
    lines = [ln.strip() for ln in raw_item.splitlines() if ln.strip()]
    body_lines: list[str] = []
    source_line = ""

    for ln in lines:
        if ln.startswith(("— Nguồn:", "- Nguồn:", "Nguồn:")):
            source_line = re.sub(r"^[—\-]\s*Nguồn:\s*|^Nguồn:\s*", "", ln).strip()
        elif "— Nguồn:" in ln:
            before, after = ln.split("— Nguồn:", 1)
            if before.strip():
                body_lines.append(before.strip())
            source_line = after.strip()
        else:
            body_lines.append(ln)

    body_html = _enhance_links_for_web("<br>".join(body_lines))
    source_html = ""
    if source_line:
        source_html = (
            f'<div class="item-source">'
            f'<span class="source-label">Nguồn:</span> {_enhance_links_for_web(source_line)}'
            f"</div>"
        )

    return f'<article class="news-card"><div class="news-body">{body_html}</div>{source_html}</article>'


def _write_pwa_assets(docs_dir: Path) -> None:
    """Write .nojekyll, manifest.json, and SVG icon for GitHub Pages + mobile home-screen install."""
    (docs_dir / ".nojekyll").write_text("", encoding="utf-8")

    manifest = {
        "name": "Bản Tin Sáng — Daily News Agent",
        "short_name": "Bản Tin Sáng",
        "description": "Tổng hợp tin tức hằng ngày về AI, Kinh tế & Chính trị từ các nguồn báo chí uy tín.",
        "start_url": "./index.html",
        "display": "standalone",
        "background_color": "#f8fafc",
        "theme_color": "#0f172a",
        "icons": [
            {
                "src": "./icon.svg",
                "sizes": "any",
                "type": "image/svg+xml",
                "purpose": "any maskable",
            }
        ],
    }
    (docs_dir / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )

    icon_svg = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 512 512">
  <defs>
    <linearGradient id="bg" x1="0" y1="0" x2="1" y2="1">
      <stop offset="0%" stop-color="#0f172a"/>
      <stop offset="100%" stop-color="#1d4ed8"/>
    </linearGradient>
  </defs>
  <rect width="512" height="512" rx="112" fill="url(#bg)"/>
  <circle cx="372" cy="144" r="52" fill="#fbbf24"/>
  <rect x="96" y="136" width="184" height="36" rx="18" fill="#ffffff"/>
  <rect x="96" y="216" width="320" height="28" rx="14" fill="#cbd5e1"/>
  <rect x="96" y="276" width="288" height="28" rx="14" fill="#cbd5e1"/>
  <rect x="96" y="336" width="224" height="28" rx="14" fill="#94a3b8"/>
</svg>
"""
    (docs_dir / "icon.svg").write_text(icon_svg, encoding="utf-8")


def _load_editions_index(archive_dir: Path) -> list[dict[str, str]]:
    index_path = archive_dir / "editions.json"
    if not index_path.exists():
        return []
    try:
        data = json.loads(index_path.read_text(encoding="utf-8"))
        if isinstance(data, list):
            return [item for item in data if isinstance(item, dict) and "date" in item]
    except Exception as exc:
        logger.warning("Không đọc được editions.json (%s), khởi tạo lại.", exc)
    return []


def _prune_old_editions(
    editions: list[dict[str, str]],
    archive_dir: Path,
    retention_days: int,
    today_vn: datetime,
) -> list[dict[str, str]]:
    cutoff_date = (today_vn - timedelta(days=retention_days)).date()
    kept: list[dict[str, str]] = []

    for item in editions:
        date_str = item.get("date", "")
        try:
            edition_date = datetime.strptime(date_str, "%Y-%m-%d").date()
        except ValueError:
            continue
        if edition_date >= cutoff_date:
            kept.append(item)
        else:
            old_file = archive_dir / f"{date_str}.html"
            if old_file.exists():
                try:
                    old_file.unlink()
                except OSError:
                    pass

    # Deduplicate and sort newest first
    by_date = {item["date"]: item for item in kept}
    return sorted(by_date.values(), key=lambda x: x["date"], reverse=True)


def _render_html_page(
    *,
    headline: str,
    sections: list[dict[str, object]],
    date_iso: str,
    date_display: str,
    updated_display: str,
    editions: list[dict[str, str]],
    is_archive_page: bool,
) -> str:
    """Render a standalone, mobile-first HTML page with Dark Mode toggle and archive navigation."""
    asset_prefix = "../" if is_archive_page else "./"
    archive_prefix = "./" if is_archive_page else "./archive/"

    nav_pills = "".join(
        f'<a class="nav-pill" href="#{sec["id"]}">{sec["icon"]} {html.escape(str(sec["label"]))}</a>'
        for sec in sections
    )

    sections_html_parts: list[str] = []
    for sec in sections:
        items = sec["items"]
        assert isinstance(items, list)
        if items:
            cards_html = "\n".join(_render_item_card(item) for item in items)
        else:
            cards_html = '<div class="empty-note">Không có tin mới nổi bật trong 24 giờ qua.</div>'

        sections_html_parts.append(
            f'<section id="{sec["id"]}" class="news-section">'
            f'<h2 class="section-title"><span class="sec-icon">{sec["icon"]}</span> {html.escape(str(sec["heading"]))}</h2>'
            f'<div class="cards-stack">{cards_html}</div>'
            f"</section>"
        )

    archive_links_parts: list[str] = []
    for ed in editions[:14]:
        ed_date = ed["date"]
        ed_label = ed.get("label", ed_date)
        active_cls = " active" if ed_date == date_iso else ""
        href = f"{archive_prefix}{ed_date}.html"
        archive_links_parts.append(
            f'<a class="archive-chip{active_cls}" href="{href}">{html.escape(ed_label)}</a>'
        )

    back_banner = (
        f'<div class="back-bar"><a href="{asset_prefix}index.html">← Quay về bản tin mới nhất</a></div>'
        if is_archive_page
        else ""
    )

    page_title = f"Bản Tin Sáng — {date_display}"
    header_title = headline or f"☀️ BẢN TIN SÁNG — {date_display}"

    return f"""<!DOCTYPE html>
<html lang="vi">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0, viewport-fit=cover">
  <meta name="theme-color" content="#0f172a">
  <meta name="apple-mobile-web-app-capable" content="yes">
  <meta name="apple-mobile-web-app-status-bar-style" content="black-translucent">
  <meta name="apple-mobile-web-app-title" content="Bản Tin Sáng">
  <link rel="manifest" href="{asset_prefix}manifest.json">
  <link rel="icon" type="image/svg+xml" href="{asset_prefix}icon.svg">
  <link rel="apple-touch-icon" href="{asset_prefix}icon.svg">
  <title>{html.escape(page_title)}</title>
  <style>
    :root {{
      --bg: #f1f5f9;
      --surface: #ffffff;
      --surface-alt: #f8fafc;
      --text: #0f172a;
      --text-muted: #475569;
      --border: #e2e8f0;
      --accent: #2563eb;
      --accent-soft: #eff6ff;
      --header-bg: linear-gradient(135deg, #0f172a 0%, #1e3a8a 100%);
      --shadow: 0 2px 10px rgba(15, 23, 42, 0.06);
    }}
    [data-theme="dark"] {{
      --bg: #0b1120;
      --surface: #111827;
      --surface-alt: #1e293b;
      --text: #f1f5f9;
      --text-muted: #94a3b8;
      --border: #1f2937;
      --accent: #60a5fa;
      --accent-soft: rgba(59, 130, 246, 0.14);
      --header-bg: linear-gradient(135deg, #020617 0%, #172554 100%);
      --shadow: 0 2px 12px rgba(0, 0, 0, 0.35);
    }}
    * {{ box-sizing: border-box; }}
    html {{ scroll-behavior: smooth; }}
    body {{
      margin: 0;
      font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, "Helvetica Neue", Arial, sans-serif;
      background: var(--bg);
      color: var(--text);
      line-height: 1.68;
      font-size: 16px;
      -webkit-font-smoothing: antialiased;
    }}
    .hero {{
      background: var(--header-bg);
      color: #ffffff;
      padding: calc(20px + env(safe-area-inset-top)) 16px 22px;
    }}
    .hero-inner {{
      max-width: 760px;
      margin: 0 auto;
    }}
    .hero-top {{
      display: flex;
      justify-content: space-between;
      align-items: center;
      gap: 12px;
      margin-bottom: 10px;
    }}
    .brand-badge {{
      font-size: 12px;
      font-weight: 600;
      letter-spacing: 0.04em;
      text-transform: uppercase;
      color: #bfdbfe;
    }}
    .theme-btn {{
      background: rgba(255, 255, 255, 0.14);
      color: #ffffff;
      border: 1px solid rgba(255, 255, 255, 0.22);
      border-radius: 999px;
      padding: 6px 12px;
      font-size: 13px;
      cursor: pointer;
    }}
    .hero h1 {{
      margin: 0 0 6px;
      font-size: clamp(20px, 5vw, 26px);
      line-height: 1.3;
      letter-spacing: -0.01em;
    }}
    .hero-meta {{
      font-size: 13px;
      color: #cbd5e1;
    }}
    .sticky-nav {{
      position: sticky;
      top: 0;
      z-index: 20;
      background: var(--surface);
      border-bottom: 1px solid var(--border);
      padding: 10px 12px;
      backdrop-filter: blur(8px);
    }}
    .sticky-nav-inner {{
      max-width: 760px;
      margin: 0 auto;
      display: flex;
      gap: 8px;
      overflow-x: auto;
      scrollbar-width: none;
    }}
    .sticky-nav-inner::-webkit-scrollbar {{ display: none; }}
    .nav-pill {{
      flex: 0 0 auto;
      text-decoration: none;
      color: var(--text);
      background: var(--surface-alt);
      border: 1px solid var(--border);
      border-radius: 999px;
      padding: 6px 13px;
      font-size: 13.5px;
      font-weight: 600;
      white-space: nowrap;
    }}
    .nav-pill:hover {{
      border-color: var(--accent);
      color: var(--accent);
    }}
    .container {{
      max-width: 760px;
      margin: 0 auto;
      padding: 18px 14px calc(36px + env(safe-area-inset-bottom));
    }}
    .back-bar {{
      margin-bottom: 14px;
    }}
    .back-bar a {{
      color: var(--accent);
      text-decoration: none;
      font-weight: 600;
      font-size: 14px;
    }}
    .news-section {{
      margin-bottom: 28px;
      scroll-margin-top: 64px;
    }}
    .section-title {{
      font-size: 18px;
      margin: 0 0 12px;
      display: flex;
      align-items: center;
      gap: 8px;
      color: var(--text);
    }}
    .cards-stack {{
      display: flex;
      flex-direction: column;
      gap: 12px;
    }}
    .news-card {{
      background: var(--surface);
      border: 1px solid var(--border);
      border-radius: 14px;
      padding: 16px 18px;
      box-shadow: var(--shadow);
    }}
    .news-body b {{
      color: var(--text);
    }}
    .item-source {{
      margin-top: 12px;
      padding-top: 10px;
      border-top: 1px dashed var(--border);
      font-size: 13.5px;
      color: var(--text-muted);
      display: flex;
      flex-wrap: wrap;
      align-items: center;
      gap: 6px;
    }}
    .source-label {{
      font-weight: 600;
    }}
    .source-link {{
      display: inline-flex;
      align-items: center;
      color: var(--accent);
      background: var(--accent-soft);
      padding: 3px 10px;
      border-radius: 999px;
      text-decoration: none;
      font-weight: 600;
      font-size: 13px;
    }}
    .source-link:hover {{
      text-decoration: underline;
    }}
    .empty-note {{
      background: var(--surface);
      border: 1px dashed var(--border);
      border-radius: 12px;
      padding: 14px 16px;
      color: var(--text-muted);
      font-style: italic;
    }}
    .archive-box {{
      margin-top: 32px;
      background: var(--surface);
      border: 1px solid var(--border);
      border-radius: 14px;
      padding: 16px 18px;
    }}
    .archive-title {{
      margin: 0 0 10px;
      font-size: 15px;
      font-weight: 700;
    }}
    .archive-list {{
      display: flex;
      flex-wrap: wrap;
      gap: 8px;
    }}
    .archive-chip {{
      text-decoration: none;
      font-size: 13px;
      font-weight: 600;
      color: var(--text-muted);
      background: var(--surface-alt);
      border: 1px solid var(--border);
      padding: 5px 11px;
      border-radius: 8px;
    }}
    .archive-chip.active {{
      color: #ffffff;
      background: var(--accent);
      border-color: var(--accent);
    }}
    .footer {{
      text-align: center;
      margin-top: 24px;
      font-size: 12.5px;
      color: var(--text-muted);
    }}
  </style>
  <script>
    (function() {{
      var saved = localStorage.getItem("news-theme");
      var preferDark = window.matchMedia && window.matchMedia("(prefers-color-scheme: dark)").matches;
      document.documentElement.setAttribute("data-theme", saved || (preferDark ? "dark" : "light"));
    }})();
    function toggleTheme() {{
      var cur = document.documentElement.getAttribute("data-theme");
      var next = cur === "dark" ? "light" : "dark";
      document.documentElement.setAttribute("data-theme", next);
      localStorage.setItem("news-theme", next);
      var btn = document.getElementById("theme-toggle");
      if (btn) btn.textContent = next === "dark" ? "☀️ Sáng" : "🌙 Tối";
    }}
    window.addEventListener("DOMContentLoaded", function() {{
      var btn = document.getElementById("theme-toggle");
      if (btn) {{
        var cur = document.documentElement.getAttribute("data-theme");
        btn.textContent = cur === "dark" ? "☀️ Sáng" : "🌙 Tối";
      }}
    }});
  </script>
</head>
<body>
  <header class="hero">
    <div class="hero-inner">
      <div class="hero-top">
        <span class="brand-badge">Daily News Agent</span>
        <button id="theme-toggle" class="theme-btn" type="button" onclick="toggleTheme()">🌙 Tối</button>
      </div>
      <h1>{html.escape(header_title)}</h1>
      <div class="hero-meta">Cập nhật lúc {html.escape(updated_display)} (GMT+7) · AI · Kinh tế · Chính trị</div>
    </div>
  </header>

  <nav class="sticky-nav" aria-label="Chuyển nhanh chuyên mục">
    <div class="sticky-nav-inner">
      {nav_pills}
    </div>
  </nav>

  <main class="container">
    {back_banner}
    {"".join(sections_html_parts)}

    <section class="archive-box">
      <h3 class="archive-title">🗂️ Lưu trữ các số gần đây</h3>
      <div class="archive-list">
        {"".join(archive_links_parts)}
      </div>
    </section>

    <footer class="footer">
      Tự động tổng hợp mỗi sáng 07:00 (GMT+7) bởi Daily News Agent · Trích dẫn trực tiếp từ nguồn báo gốc.
    </footer>
  </main>
</body>
</html>
"""


def publish_github_pages(
    telegram_html: str,
    now_utc: datetime | None = None,
    docs_dir: Path = DOCS_DIR,
    archive_dir: Path = DOCS_ARCHIVE_DIR,
    retention_days: int = 60,
) -> tuple[Path, Path]:
    """Generate mobile-friendly GitHub Pages site (`docs/index.html` + daily archive)."""
    now_vn = (now_utc or datetime.now(timezone.utc)).astimezone(VN_TZ)
    date_iso = now_vn.strftime("%Y-%m-%d")
    date_display = now_vn.strftime("%d/%m/%Y")
    updated_display = now_vn.strftime("%H:%M · %d/%m/%Y")

    docs_dir.mkdir(parents=True, exist_ok=True)
    archive_dir.mkdir(parents=True, exist_ok=True)
    _write_pwa_assets(docs_dir)

    headline, sections = _parse_digest_to_sections(telegram_html)

    editions = _load_editions_index(archive_dir)
    editions.append({"date": date_iso, "label": date_display})
    editions = _prune_old_editions(
        editions=editions,
        archive_dir=archive_dir,
        retention_days=retention_days,
        today_vn=now_vn,
    )

    (archive_dir / "editions.json").write_text(
        json.dumps(editions, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )

    archive_html = _render_html_page(
        headline=headline,
        sections=sections,
        date_iso=date_iso,
        date_display=date_display,
        updated_display=updated_display,
        editions=editions,
        is_archive_page=True,
    )
    archive_path = archive_dir / f"{date_iso}.html"
    archive_path.write_text(archive_html, encoding="utf-8")

    index_html = _render_html_page(
        headline=headline,
        sections=sections,
        date_iso=date_iso,
        date_display=date_display,
        updated_display=updated_display,
        editions=editions,
        is_archive_page=False,
    )
    index_path = docs_dir / "index.html"
    index_path.write_text(index_html, encoding="utf-8")

    logger.info(
        "Đã xuất bản GitHub Pages tại %s và lưu trữ tại %s (%d số lưu trữ).",
        index_path,
        archive_path,
        len(editions),
    )
    return index_path, archive_path
