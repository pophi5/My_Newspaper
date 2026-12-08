"""Mobile-first GitHub Pages static site publisher (PWA-ready) with Morning/Evening edition tabs."""

from __future__ import annotations

import html
import json
import logging
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from src.config import (
    DOCS_ARCHIVE_DIR,
    DOCS_DIR,
    EDITION_META,
    EDITION_ORDER,
    VN_TZ,
    detect_edition_slot,
)
from src.notifier import sanitize_telegram_html

logger = logging.getLogger(__name__)

_SECTION_PATTERNS: list[tuple[str, str, str, re.Pattern[str]]] = [
    ("ai", "AI & Công nghệ", "🤖", re.compile(r"<b>\s*I\.\s*AI\b.*?</b>", re.IGNORECASE)),
    ("economy", "Kinh tế & Tài chính", "📈", re.compile(r"<b>\s*II\.\s*Kinh\s*tế\b.*?</b>", re.IGNORECASE)),
    ("politics", "Chính trị & Thế giới", "🌍", re.compile(r"<b>\s*III\.\s*Chính\s*trị\b.*?</b>", re.IGNORECASE)),
]

_ANCHOR_TAG_RE = re.compile(r'<a\s+href="([^"]+)"[^>]*>(.*?)</a>', re.IGNORECASE | re.DOTALL)
_TITLE_LINE_RE = re.compile(r"^<b>\s*[☀️🌤️🌙🧪]?\s*BẢN TIN\b.*?</b>\s*$", re.IGNORECASE)


def _enhance_links_for_web(fragment: str) -> str:
    """Open citation links in new tabs with safe rel attributes and pill styling."""
    return _ANCHOR_TAG_RE.sub(
        r'<a class="source-link" href="\1" target="_blank" rel="noopener noreferrer">\2 ↗</a>',
        fragment,
    )


def _parse_digest_to_sections(telegram_html: str) -> tuple[str, list[dict[str, Any]]]:
    """Parse validated Telegram HTML digest into structured sections and news items for web layout."""
    cleaned = sanitize_telegram_html(telegram_html)
    lines = [line.strip() for line in cleaned.splitlines()]

    headline = ""
    sections: list[dict[str, Any]] = []
    current_section: dict[str, Any] | None = None
    current_item_lines: list[str] = []

    def _flush_item() -> None:
        nonlocal current_item_lines
        if current_section is not None and current_item_lines:
            raw_item = "\n".join(current_item_lines).strip()
            if raw_item:
                current_section["items"].append(raw_item)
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
        "name": "Bản Tin Hằng Ngày — Daily News Agent",
        "short_name": "Bản Tin",
        "description": "Tổng hợp bản tin Sáng & Tối về AI, Kinh tế & Chính trị từ các nguồn báo chí uy tín.",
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


def _load_daily_record(archive_dir: Path, date_iso: str, date_display: str) -> dict[str, Any]:
    """Load persisted daily record storing both 'sang' and 'toi' editions for `date_iso`."""
    daily_json = archive_dir / f"{date_iso}.json"
    if daily_json.exists():
        try:
            data = json.loads(daily_json.read_text(encoding="utf-8"))
            if isinstance(data, dict) and isinstance(data.get("editions"), dict):
                return data
        except Exception as exc:
            logger.warning("Không đọc được %s (%s), khởi tạo lại.", daily_json, exc)
    return {
        "date": date_iso,
        "date_display": date_display,
        "latest_edition": "sang",
        "editions": {},
    }


def _load_editions_index(archive_dir: Path) -> list[dict[str, Any]]:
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
    editions: list[dict[str, Any]],
    archive_dir: Path,
    retention_days: int,
    today_vn: datetime,
) -> list[dict[str, Any]]:
    cutoff_date = (today_vn - timedelta(days=retention_days)).date()
    kept: list[dict[str, Any]] = []

    for item in editions:
        date_str = str(item.get("date", ""))
        try:
            edition_date = datetime.strptime(date_str, "%Y-%m-%d").date()
        except ValueError:
            continue
        if edition_date >= cutoff_date:
            kept.append(item)
        else:
            for ext in (".html", ".json"):
                old_file = archive_dir / f"{date_str}{ext}"
                if old_file.exists():
                    try:
                        old_file.unlink()
                    except OSError:
                        pass

    by_date = {str(item["date"]): item for item in kept}
    return sorted(by_date.values(), key=lambda x: str(x["date"]), reverse=True)


def _render_edition_panel(slot: str, edition_data: dict[str, Any], is_active: bool) -> str:
    """Render all 3 news sections for a single edition ('sang' or 'toi')."""
    sections = edition_data.get("sections", [])
    updated = str(edition_data.get("updated_display", ""))
    meta = EDITION_META.get(slot, EDITION_META["sang"])

    sections_html_parts: list[str] = []
    for sec in sections:
        sec_id = str(sec.get("id", "overview"))
        sec_icon = str(sec.get("icon", "📰"))
        sec_heading = str(sec.get("heading", ""))
        items = sec.get("items", [])

        if items:
            cards_html = "\n".join(_render_item_card(str(item)) for item in items)
        else:
            cards_html = '<div class="empty-note">Không có tin mới nổi bật trong khung giờ này.</div>'

        sections_html_parts.append(
            f'<section data-sec="{html.escape(sec_id)}" class="news-section">'
            f'<h2 class="section-title"><span class="sec-icon">{sec_icon}</span> {html.escape(sec_heading)}</h2>'
            f'<div class="cards-stack">{cards_html}</div>'
            f"</section>"
        )

    active_cls = " active" if is_active else ""
    edition_banner = (
        f'<div class="edition-meta-bar">'
        f'<span>{meta["icon"]} <b>{html.escape(meta["label"])}</b></span>'
        f'<span>Cập nhật {html.escape(updated)} (GMT+7)</span>'
        f"</div>"
    )
    return (
        f'<div class="edition-panel{active_cls}" data-edition="{html.escape(slot)}">'
        f"{edition_banner}"
        f'{"".join(sections_html_parts)}'
        f"</div>"
    )


def _render_html_page(
    *,
    daily_record: dict[str, Any],
    editions_index: list[dict[str, Any]],
    is_archive_page: bool,
    build_version: str = "",
) -> str:
    """Render a standalone, mobile-first HTML page with Morning/Evening tabs and Dark Mode."""
    date_iso = str(daily_record["date"])
    date_display = str(daily_record["date_display"])
    day_editions: dict[str, dict[str, Any]] = daily_record["editions"]
    active_slot = str(daily_record.get("latest_edition", "sang"))
    if active_slot not in day_editions:
        active_slot = next(iter(day_editions.keys()), "sang")

    active_data = day_editions[active_slot]
    active_meta = EDITION_META.get(active_slot, EDITION_META["sang"])
    header_title = str(active_data.get("headline") or f"{active_meta['headline_prefix']} — {date_display}")
    updated_display = str(active_data.get("updated_display", date_display))

    asset_prefix = "../" if is_archive_page else "./"
    archive_prefix = "./" if is_archive_page else "./archive/"

    # Morning / Evening segmented tab controls
    tab_buttons: list[str] = []
    for slot in EDITION_ORDER:
        meta = EDITION_META[slot]
        exists = slot in day_editions
        if exists:
            act = " active" if slot == active_slot else ""
            time_badge = str(day_editions[slot].get("time_short", meta["schedule_hint"]))
            tab_buttons.append(
                f'<button type="button" class="edition-tab{act}" data-tab="{slot}" '
                f'onclick="switchEdition(\'{slot}\')">'
                f'{meta["icon"]} {html.escape(meta["label"])} <span class="tab-time">{html.escape(time_badge)}</span>'
                f"</button>"
            )
        else:
            tab_buttons.append(
                f'<button type="button" class="edition-tab pending" disabled title="Chưa tới khung giờ phát hành">'
                f'{meta["icon"]} {html.escape(meta["label"])} <span class="tab-time">{meta["schedule_hint"]}</span>'
                f"</button>"
            )

    # Render edition content panels
    panels_html = "".join(
        _render_edition_panel(slot, day_editions[slot], is_active=(slot == active_slot))
        for slot in EDITION_ORDER
        if slot in day_editions
    )

    # Sticky section jump pills (target active edition's sections via JS)
    nav_pills = (
        '<button type="button" class="nav-pill" onclick="jumpToSection(\'ai\')">🤖 AI &amp; Công nghệ</button>'
        '<button type="button" class="nav-pill" onclick="jumpToSection(\'economy\')">📈 Kinh tế &amp; Tài chính</button>'
        '<button type="button" class="nav-pill" onclick="jumpToSection(\'politics\')">🌍 Chính trị &amp; Thế giới</button>'
    )

    archive_links_parts: list[str] = []
    for ed in editions_index[:14]:
        ed_date = str(ed["date"])
        ed_label = str(ed.get("label", ed_date))
        slots = ed.get("slots", [])
        slot_icons = "".join(EDITION_META[s]["icon"] for s in EDITION_ORDER if s in slots)
        active_cls = " active" if ed_date == date_iso else ""
        href = f"{archive_prefix}{ed_date}.html"
        chip_text = f"{ed_label} {slot_icons}".strip()
        archive_links_parts.append(
            f'<a class="archive-chip{active_cls}" href="{href}">{html.escape(chip_text)}</a>'
        )

    back_banner = (
        f'<div class="back-bar"><a href="{asset_prefix}index.html">← Quay về bản tin mới nhất</a></div>'
        if is_archive_page
        else ""
    )

    edition_headlines_js = json.dumps(
        {
            slot: str(day_editions[slot].get("headline") or f"{EDITION_META[slot]['headline_prefix']} — {date_display}")
            for slot in EDITION_ORDER
            if slot in day_editions
        },
        ensure_ascii=False,
    )
    current_version_js = json.dumps(build_version)
    is_live_index_js = "false" if is_archive_page else "true"
    refresh_btn_html = (
        ""
        if is_archive_page
        else '<button id="refresh-btn" class="theme-btn" type="button" onclick="checkForNewEdition(true)" title="Kiểm tra tin mới">↻</button>'
    )

    page_title = f"Bản Tin Ngày {date_display}"

    return f"""<!DOCTYPE html>
<html lang="vi">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0, viewport-fit=cover">
  <meta http-equiv="Cache-Control" content="no-cache, no-store, must-revalidate">
  <meta http-equiv="Pragma" content="no-cache">
  <meta name="theme-color" content="#0f172a">
  <meta name="apple-mobile-web-app-capable" content="yes">
  <meta name="apple-mobile-web-app-status-bar-style" content="black-translucent">
  <meta name="apple-mobile-web-app-title" content="Bản Tin">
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
      padding: calc(18px + env(safe-area-inset-top)) 16px 20px;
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
    .hero-actions {{
      display: flex;
      align-items: center;
      gap: 6px;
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
    .update-toast {{
      position: fixed;
      left: 50%;
      bottom: calc(20px + env(safe-area-inset-bottom));
      transform: translateX(-50%) translateY(20px);
      background: #0f172a;
      color: #ffffff;
      border: 1px solid rgba(255, 255, 255, 0.16);
      padding: 9px 16px;
      border-radius: 999px;
      font-size: 13px;
      font-weight: 600;
      box-shadow: 0 8px 24px rgba(0, 0, 0, 0.28);
      opacity: 0;
      pointer-events: none;
      transition: opacity 0.2s ease, transform 0.2s ease;
      z-index: 100;
      white-space: nowrap;
    }}
    .update-toast.show {{
      opacity: 1;
      transform: translateX(-50%) translateY(0);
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
    .edition-tabs {{
      display: grid;
      grid-template-columns: 1fr 1fr;
      gap: 8px;
      margin-top: 14px;
    }}
    .edition-tab {{
      display: flex;
      align-items: center;
      justify-content: center;
      gap: 6px;
      padding: 9px 10px;
      border-radius: 10px;
      border: 1px solid rgba(255, 255, 255, 0.2);
      background: rgba(255, 255, 255, 0.1);
      color: #e2e8f0;
      font-size: 13.5px;
      font-weight: 600;
      cursor: pointer;
      transition: background 0.15s ease, color 0.15s ease;
    }}
    .edition-tab.active {{
      background: #ffffff;
      color: #0f172a;
      border-color: #ffffff;
      box-shadow: 0 2px 8px rgba(0, 0, 0, 0.18);
    }}
    .edition-tab.pending {{
      opacity: 0.48;
      cursor: not-allowed;
    }}
    .tab-time {{
      font-size: 11.5px;
      opacity: 0.78;
      font-weight: 500;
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
      color: var(--text);
      background: var(--surface-alt);
      border: 1px solid var(--border);
      border-radius: 999px;
      padding: 6px 13px;
      font-size: 13.5px;
      font-weight: 600;
      white-space: nowrap;
      cursor: pointer;
    }}
    .nav-pill:hover {{
      border-color: var(--accent);
      color: var(--accent);
    }}
    .container {{
      max-width: 760px;
      margin: 0 auto;
      padding: 16px 14px calc(36px + env(safe-area-inset-bottom));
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
    .edition-panel {{
      display: none;
    }}
    .edition-panel.active {{
      display: block;
    }}
    .edition-meta-bar {{
      display: flex;
      justify-content: space-between;
      align-items: center;
      flex-wrap: wrap;
      gap: 6px;
      font-size: 13px;
      color: var(--text-muted);
      margin-bottom: 16px;
      padding: 8px 12px;
      background: var(--surface);
      border: 1px solid var(--border);
      border-radius: 10px;
    }}
    .news-section {{
      margin-bottom: 28px;
      scroll-margin-top: 66px;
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
    var EDITION_HEADLINES = {edition_headlines_js};
    var CURRENT_VERSION = {current_version_js};
    var IS_LIVE_INDEX = {is_live_index_js};
    var _lastCheckMs = 0;

    (function() {{
      var saved = localStorage.getItem("news-theme");
      var preferDark = window.matchMedia && window.matchMedia("(prefers-color-scheme: dark)").matches;
      document.documentElement.setAttribute("data-theme", saved || (preferDark ? "dark" : "light"));
      if (window.location.search && window.location.search.indexOf("v=") !== -1 && window.history && window.history.replaceState) {{
        window.history.replaceState(null, "", window.location.pathname + window.location.hash);
      }}
    }})();
    function showToast(msg) {{
      var el = document.getElementById("update-toast");
      if (!el) return;
      el.textContent = msg;
      el.classList.add("show");
      clearTimeout(el._timer);
      el._timer = setTimeout(function() {{ el.classList.remove("show"); }}, 2400);
    }}
    function checkForNewEdition(manual) {{
      if (!IS_LIVE_INDEX || !CURRENT_VERSION) return;
      var now = Date.now();
      if (!manual && now - _lastCheckMs < 30000) return;
      _lastCheckMs = now;
      fetch("./latest.json?t=" + now, {{ cache: "no-store" }})
        .then(function(r) {{ return r.ok ? r.json() : null; }})
        .then(function(data) {{
          if (data && data.version && data.version !== CURRENT_VERSION) {{
            showToast("🔄 Đang cập nhật bản tin mới...");
            window.location.replace("./index.html?v=" + encodeURIComponent(data.version));
          }} else if (manual) {{
            showToast("✅ Bạn đang xem bản tin mới nhất");
          }}
        }})
        .catch(function() {{
          if (manual) showToast("⚠️ Không kiểm tra được kết nối mạng");
        }});
    }}
    function toggleTheme() {{
      var cur = document.documentElement.getAttribute("data-theme");
      var next = cur === "dark" ? "light" : "dark";
      document.documentElement.setAttribute("data-theme", next);
      localStorage.setItem("news-theme", next);
      var btn = document.getElementById("theme-toggle");
      if (btn) btn.textContent = next === "dark" ? "☀️ Sáng" : "🌙 Tối";
    }}
    function switchEdition(slot) {{
      document.querySelectorAll(".edition-panel").forEach(function(el) {{
        el.classList.toggle("active", el.getAttribute("data-edition") === slot);
      }});
      document.querySelectorAll(".edition-tab[data-tab]").forEach(function(btn) {{
        btn.classList.toggle("active", btn.getAttribute("data-tab") === slot);
      }});
      var h1 = document.getElementById("hero-headline");
      if (h1 && EDITION_HEADLINES[slot]) {{
        h1.textContent = EDITION_HEADLINES[slot];
      }}
      window.scrollTo({{ top: 0, behavior: "smooth" }});
    }}
    function jumpToSection(secId) {{
      var activePanel = document.querySelector(".edition-panel.active");
      if (!activePanel) return;
      var target = activePanel.querySelector('[data-sec="' + secId + '"]');
      if (target) target.scrollIntoView({{ behavior: "smooth", block: "start" }});
    }}
    window.addEventListener("DOMContentLoaded", function() {{
      var btn = document.getElementById("theme-toggle");
      if (btn) {{
        var cur = document.documentElement.getAttribute("data-theme");
        btn.textContent = cur === "dark" ? "☀️ Sáng" : "🌙 Tối";
      }}
      if (IS_LIVE_INDEX) {{
        checkForNewEdition(false);
        document.addEventListener("visibilitychange", function() {{
          if (document.visibilityState === "visible") checkForNewEdition(false);
        }});
        window.addEventListener("pageshow", function(e) {{
          if (e.persisted) checkForNewEdition(false);
        }});
        window.addEventListener("focus", function() {{ checkForNewEdition(false); }});
        setInterval(function() {{
          if (document.visibilityState === "visible") checkForNewEdition(false);
        }}, 15 * 60 * 1000);
      }}
    }});
  </script>
</head>
<body>
  <header class="hero">
    <div class="hero-inner">
      <div class="hero-top">
        <span class="brand-badge">Daily News Agent · Sáng 07:00 &amp; Tối 19:30</span>
        <div class="hero-actions">
          {refresh_btn_html}
          <button id="theme-toggle" class="theme-btn" type="button" onclick="toggleTheme()">🌙 Tối</button>
        </div>
      </div>
      <h1 id="hero-headline">{html.escape(header_title)}</h1>
      <div class="hero-meta">Cập nhật mới nhất lúc {html.escape(updated_display)} (GMT+7) · AI · Kinh tế · Chính trị</div>
      <div class="edition-tabs" role="tablist" aria-label="Chọn bản tin Sáng hoặc Tối">
        {"".join(tab_buttons)}
      </div>
    </div>
  </header>

  <nav class="sticky-nav" aria-label="Chuyển nhanh chuyên mục">
    <div class="sticky-nav-inner">
      {nav_pills}
    </div>
  </nav>

  <main class="container">
    {back_banner}
    {panels_html}

    <section class="archive-box">
      <h3 class="archive-title">🗂️ Lưu trữ các ngày gần đây</h3>
      <div class="archive-list">
        {"".join(archive_links_parts)}
      </div>
    </section>

    <footer class="footer">
      Tự động tổng hợp lúc 07:00 Sáng &amp; 19:30 Tối (GMT+7) bởi Daily News Agent · Trích dẫn trực tiếp từ nguồn báo chính thống.
    </footer>
  </main>
  <div id="update-toast" class="update-toast" role="status" aria-live="polite"></div>
</body>
</html>
"""


def publish_github_pages(
    telegram_html: str,
    now_utc: datetime | None = None,
    edition: str | None = None,
    docs_dir: Path = DOCS_DIR,
    archive_dir: Path = DOCS_ARCHIVE_DIR,
    retention_days: int = 60,
) -> tuple[Path, Path]:
    """Generate mobile-friendly GitHub Pages site (`docs/index.html` + daily archive with Sáng/Tối tabs)."""
    now = now_utc or datetime.now(timezone.utc)
    now_vn = now.astimezone(VN_TZ)
    slot = edition if edition in EDITION_META else detect_edition_slot(now)

    date_iso = now_vn.strftime("%Y-%m-%d")
    date_display = now_vn.strftime("%d/%m/%Y")
    updated_display = now_vn.strftime("%H:%M · %d/%m/%Y")
    time_short = now_vn.strftime("%H:%M")

    docs_dir.mkdir(parents=True, exist_ok=True)
    archive_dir.mkdir(parents=True, exist_ok=True)
    _write_pwa_assets(docs_dir)

    headline, sections = _parse_digest_to_sections(telegram_html)
    meta = EDITION_META[slot]

    daily_record = _load_daily_record(archive_dir, date_iso=date_iso, date_display=date_display)
    daily_record["date"] = date_iso
    daily_record["date_display"] = date_display
    daily_record["latest_edition"] = slot
    daily_record["editions"][slot] = {
        "headline": headline or f"{meta['headline_prefix']} — {date_display}",
        "updated_display": updated_display,
        "time_short": time_short,
        "sections": sections,
    }

    (archive_dir / f"{date_iso}.json").write_text(
        json.dumps(daily_record, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )

    available_slots = [s for s in EDITION_ORDER if s in daily_record["editions"]]
    editions_index = _load_editions_index(archive_dir)
    editions_index.append({"date": date_iso, "label": date_display, "slots": available_slots})
    editions_index = _prune_old_editions(
        editions=editions_index,
        archive_dir=archive_dir,
        retention_days=retention_days,
        today_vn=now_vn,
    )

    (archive_dir / "editions.json").write_text(
        json.dumps(editions_index, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )

    build_version = now_vn.isoformat(timespec="seconds")

    (docs_dir / "latest.json").write_text(
        json.dumps(
            {
                "version": build_version,
                "date": date_iso,
                "edition": slot,
                "updated_display": updated_display,
            },
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )

    archive_html = _render_html_page(
        daily_record=daily_record,
        editions_index=editions_index,
        is_archive_page=True,
        build_version=build_version,
    )
    archive_path = archive_dir / f"{date_iso}.html"
    archive_path.write_text(archive_html, encoding="utf-8")

    index_html = _render_html_page(
        daily_record=daily_record,
        editions_index=editions_index,
        is_archive_page=False,
        build_version=build_version,
    )
    index_path = docs_dir / "index.html"
    index_path.write_text(index_html, encoding="utf-8")

    logger.info(
        "Đã xuất bản GitHub Pages (%s) tại %s và %s (%d ngày lưu trữ).",
        meta["label"],
        index_path,
        archive_path,
        len(editions_index),
    )
    return index_path, archive_path
