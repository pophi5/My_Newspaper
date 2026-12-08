"""News aggregation & summarization using the official google-genai SDK with strict citation checks."""

from __future__ import annotations

import html
import json
import logging
import re
from datetime import datetime, timedelta, timezone

from google import genai
from google.genai import errors as genai_errors
from google.genai import types

from src.config import CATEGORY_DISPLAY_TITLES, CATEGORY_ORDER, EDITION_META, VN_TZ, Settings, detect_edition_slot
from src.fetcher import Article
from src.notifier import sanitize_telegram_html

logger = logging.getLogger(__name__)

FALLBACK_GEMINI_MODELS: tuple[str, ...] = (
    "gemini-3.5-flash-lite",
    "gemini-3.5-flash",
)

SYSTEM_INSTRUCTION = """Bạn là Biên tập viên trưởng (Senior News Editor) chuyên tổng hợp bản tin hằng ngày (bản tin Sáng và bản tin Tối) bằng tiếng Việt chuẩn xác, khách quan và giàu thông tin.

BẮT BUỘC TUÂN THỦ CÁC QUY TẮC SAU:
1. CẤU TRÚC 3 MỤC RÕ RÀNG:
   - Mở đầu bằng đúng dòng tiêu đề bản tin được yêu cầu trong prompt (ví dụ: <b>☀️ BẢN TIN SÁNG — DD/MM/YYYY</b> hoặc <b>🌙 BẢN TIN TỐI — DD/MM/YYYY</b>).
   - Chia thành đúng 3 mục theo thứ tự:
     <b>I. AI &amp; Công nghệ</b>
     <b>II. Kinh tế &amp; Tài chính</b>
     <b>III. Chính trị &amp; Thế giới</b>
   - Nếu một mục không có bài báo đầu vào, ghi ngắn gọn: <i>Không có tin mới nổi bật trong khung giờ vừa qua.</i>

2. CHỌN LỌC & GỘP TIN THÔNG MINH:
   - Chỉ chọn lọc 3–5 tin quan trọng, có tác động lớn nhất cho mỗi mục (nếu dữ liệu đầu vào ít hơn 3 bài thì tóm tắt toàn bộ bài có sẵn).
   - Ưu tiên các thông tin chính sách, quyết định điều hành từ nguồn chính thống (Báo Chính phủ, Nhân Dân, VietnamPlus/TTXVN, UN News) kết hợp tin kinh tế/công nghệ lớn trong nước và quốc tế.
   - Nếu nhiều báo đưa tin về cùng một sự kiện, BẮT BUỘC gộp thành 1 tin duy nhất nhưng liệt kê đầy đủ các nguồn đưa tin ở cuối tin đó.

3. PHONG CÁCH TÓM TẮT & MẪU TRÍCH DẪN:
   - Viết hoàn toàn bằng tiếng Việt chuẩn xác, cô đọng trong 2–3 câu cho mỗi tin; nêu bật số liệu cụ thể, quyết định quan trọng, nhân vật/tổ chức hoặc tác động chính.
   - Không suy diễn, không thêm thông tin ngoài bài báo đầu vào.
   - Mỗi tin bắt đầu bằng tiêu đề in đậm (ví dụ: `• <b>Tiêu đề ngắn gọn:</b> Nội dung tóm tắt...`) và kết thúc bằng trích dẫn link gốc theo ĐÚNG mẫu thẻ HTML:
     `— Nguồn: <a href="URL_Gốc">Tên_Báo</a>`
     (Khi gộp nhiều nguồn: `— Nguồn: <a href="URL_1">Tên_Báo_1</a>, <a href="URL_2">Tên_Báo_2</a>`).

4. QUY TẮC CHỐNG BỊA LINK (STRICT CITATION — TUYỆT ĐỐI):
   - Chỉ được sử dụng chính xác chuỗi `url` có sẵn trong dữ liệu JSON đầu vào cho thuộc tính `href`.
   - NGHIÊM CẤM tự tạo, rút gọn, sửa đổi hoặc suy đoán bất kỳ URL nào.
   - Tên báo hiển thị trong thẻ `<a>` phải khớp với `source_name` trong dữ liệu đầu vào.

5. ĐỊNH DẠNG HTML CHO TELEGRAM:
   - Chỉ xuất nội dung bản tin thuần HTML tương thích Telegram `HTML` parse mode.
   - CHỈ dùng các thẻ: `<b>`, `<i>`, `<a href="...">`.
   - KHÔNG dùng Markdown (`**`, `##`, `- [text](url)`), KHÔNG bọc trong ```html, KHÔNG dùng `<p>`, `<br>`, `<h1>`, `<ul>`, `<li>`, `<div>`.
   - Dùng ký tự xuống dòng bình thường để tách đoạn và thoát ký tự `&` thành `&amp;`, `<` thành `&lt;`, `>` thành `&gt;` trong phần văn bản thường.
"""

_ANCHOR_RE = re.compile(
    r'<a\s+href=(["\'])(.*?)\1[^>]*>(.*?)</a>',
    re.IGNORECASE | re.DOTALL,
)
_CODE_FENCE_RE = re.compile(r"^```(?:html)?\s*\n?|\n?```\s*$", re.IGNORECASE)


def build_user_prompt(
    articles_by_category: dict[str, list[Article]],
    now_utc: datetime | None = None,
    edition: str | None = None,
) -> str:
    """Package articles with strict fixed metadata into JSON input for Gemini."""
    now = now_utc or datetime.now(timezone.utc)
    now_vn = now.astimezone(VN_TZ)
    date_str = now_vn.strftime("%d/%m/%Y")
    slot = edition if edition in EDITION_META else detect_edition_slot(now)
    headline_tag = f"<b>{EDITION_META[slot]['headline_prefix']} — {date_str}</b>"

    structured_input: dict[str, list[dict[str, str]]] = {}
    for category in CATEGORY_ORDER:
        label = CATEGORY_DISPLAY_TITLES[category]
        articles = articles_by_category.get(category, [])
        structured_input[label] = [article.to_llm_payload() for article in articles]

    payload_json = json.dumps(structured_input, ensure_ascii=False, indent=2)
    return (
        f"Hôm nay là ngày {date_str} (giờ Việt Nam, GMT+7). Đây là số {EDITION_META[slot]['label']}.\n"
        f"BẮT BUỘC mở đầu bằng đúng dòng tiêu đề: {headline_tag}\n"
        "Dưới đây là toàn bộ dữ liệu bài báo mới đã thu thập (định dạng JSON). "
        "Hãy biên tập bản tin theo đúng quy tắc trong System Instruction và chỉ sử dụng "
        "các `url` có chính xác trong JSON này:\n\n"
        f"{payload_json}"
    )


def enforce_strict_citations(
    html_text: str,
    allowed_urls: set[str],
) -> tuple[str, list[str]]:
    """Verify every <a href="..."> link in LLM output exists verbatim in input URLs."""
    invalid_urls: list[str] = []

    def _check_anchor(match: re.Match[str]) -> str:
        raw_href = match.group(2).strip()
        unescaped_href = html.unescape(raw_href)
        label = match.group(3)

        if unescaped_href in allowed_urls:
            safe_href = html.escape(unescaped_href, quote=True)
            return f'<a href="{safe_href}">{label}</a>'

        invalid_urls.append(unescaped_href)
        logger.warning("Phát hiện URL không tồn tại trong đầu vào -> đã gỡ bỏ link: %s", unescaped_href)
        return label

    cleaned = _ANCHOR_RE.sub(_check_anchor, html_text)
    return cleaned, invalid_urls


def summarize_news(
    articles_by_category: dict[str, list[Article]],
    settings: Settings,
    now_utc: datetime | None = None,
    edition: str | None = None,
) -> str:
    """Call Gemini via google-genai SDK to generate a strictly cited Vietnamese digest."""
    if not settings.gemini_api_key:
        raise ValueError(
            "Thiếu GEMINI_API_KEY trong biến môi trường hoặc file .env. "
            "Vui lòng thiết lập API key trước khi tóm tắt bằng Gemini."
        )

    allowed_urls = {
        article.url
        for articles in articles_by_category.values()
        for article in articles
    }
    if not allowed_urls:
        raise ValueError("Không có bài báo nào để tóm tắt.")

    user_prompt = build_user_prompt(articles_by_category, now_utc=now_utc, edition=edition)
    logger.info(
        "Đang gọi Gemini (%s) với %d bài báo đầu vào (~%d ký tự prompt)...",
        settings.gemini_model,
        len(allowed_urls),
        len(user_prompt),
    )

    client = genai.Client(
        api_key=settings.gemini_api_key,
        http_options=types.HttpOptions(timeout=90_000),
    )
    candidate_models: list[str] = [settings.gemini_model]
    for fallback in FALLBACK_GEMINI_MODELS:
        if fallback not in candidate_models:
            candidate_models.append(fallback)

    response = None
    last_error: Exception | None = None
    for idx, model_name in enumerate(candidate_models):
        try:
            response = client.models.generate_content(
                model=model_name,
                contents=user_prompt,
                config=types.GenerateContentConfig(
                    system_instruction=SYSTEM_INSTRUCTION,
                    temperature=0.2,
                ),
            )
            if idx > 0:
                logger.info("Đã tóm tắt thành công bằng model dự phòng: %s", model_name)
            break
        except genai_errors.APIError as exc:
            last_error = exc
            if getattr(exc, "code", None) == 404 and idx + 1 < len(candidate_models):
                logger.warning(
                    "Model '%s' không khả dụng (404 NOT_FOUND) -> tự động chuyển sang '%s'.",
                    model_name,
                    candidate_models[idx + 1],
                )
                continue
            raise

    if response is None:
        raise RuntimeError(f"Không thể gọi Gemini API: {last_error}")

    raw_text = (response.text or "").strip()
    if not raw_text:
        raise RuntimeError("Gemini trả về nội dung rỗng.")

    # Strip accidental markdown code fences if the model wrapped the HTML
    cleaned = _CODE_FENCE_RE.sub("", raw_text).strip()

    # Enforce strict citation whitelist against input URLs
    validated_html, invalid_urls = enforce_strict_citations(cleaned, allowed_urls)
    if invalid_urls:
        logger.warning("Đã loại bỏ %d link bịa/không khớp nguồn gốc.", len(invalid_urls))

    # Sanitize HTML to guarantee compatibility with Telegram HTML parse mode
    return sanitize_telegram_html(validated_html)


def build_offline_dry_run_digest(
    articles_by_category: dict[str, list[Article]],
    now_utc: datetime | None = None,
    edition: str | None = None,
) -> str:
    """Build a structured Telegram-HTML inspection draft when GEMINI_API_KEY is not yet configured."""
    now = now_utc or datetime.now(timezone.utc)
    now_vn = now.astimezone(VN_TZ)
    slot = edition if edition in EDITION_META else detect_edition_slot(now)
    prefix = EDITION_META[slot]["headline_prefix"]
    lines: list[str] = [
        f"<b>{prefix} — {now_vn.strftime('%d/%m/%Y')}</b>",
        "<i>Chế độ --dry-run (chưa có GEMINI_API_KEY nên hiển thị dữ liệu đã thu thập &amp; trích xuất thực tế).</i>",
        "",
    ]

    for category in CATEGORY_ORDER:
        display_title = html.escape(CATEGORY_DISPLAY_TITLES[category])
        lines.append(f"<b>{display_title}</b>")
        articles = articles_by_category.get(category, [])
        if not articles:
            lines.append("<i>Không có bài mới trong 24 giờ qua.</i>")
            lines.append("")
            continue

        for article in articles[:5]:
            safe_title = html.escape(article.title)
            safe_source = html.escape(article.source_name)
            safe_url = html.escape(article.url, quote=True)
            snippet_raw = article.full_text[:240].replace("\n", " ").strip()
            safe_snippet = html.escape(snippet_raw)
            meta = f"[{article.extraction_method or 'raw'} | {len(article.full_text)} ký tự | {article.published_at}]"
            lines.append(
                f"• <b>{safe_title}</b>\n"
                f"  {safe_snippet}…\n"
                f"  <i>{html.escape(meta)}</i> — Nguồn: <a href=\"{safe_url}\">{safe_source}</a>"
            )
        lines.append("")

    return "\n".join(lines).strip()
