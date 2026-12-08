"""Main entrypoint orchestrating RSS fetch, full-text extraction, Gemini summarization, and Telegram delivery."""

from __future__ import annotations

import argparse
import logging
import sys
from dataclasses import replace
from datetime import datetime, timezone
from pathlib import Path

from src.config import PREVIEW_HTML_PATH, SENT_ARTICLES_PATH, Settings, detect_edition_slot
from src.extractor import extract_all_articles
from src.fetcher import (
    fetch_all_articles,
    load_sent_articles,
    prune_sent_articles,
    save_sent_articles,
)
from src.notifier import save_preview_html, send_telegram_digest
from src.publisher import publish_github_pages
from src.summarizer import build_offline_dry_run_digest, summarize_news

logger = logging.getLogger("daily_news_agent")


def _configure_logging(verbose: bool = False) -> None:
    # Ensure UTF-8 stdout/stderr on Windows terminals for Vietnamese output
    if hasattr(sys.stdout, "reconfigure"):
        try:
            sys.stdout.reconfigure(encoding="utf-8")
        except Exception:
            pass
    if hasattr(sys.stderr, "reconfigure"):
        try:
            sys.stderr.reconfigure(encoding="utf-8")
        except Exception:
            pass

    logging.basicConfig(
        level=logging.DEBUG if verbose else logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="daily-news-agent",
        description="Thu thập, tóm tắt tin tức hằng ngày (AI, Kinh tế, Chính trị) và gửi về Telegram.",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Chạy thu thập & tạo bản nháp lưu ra preview.html mà không gửi Telegram hay cập nhật sent_articles.json.",
    )
    parser.add_argument(
        "--publish-pages",
        action="store_true",
        help="Xuất bản trang web di động vào docs/index.html (kể cả khi đang chạy --dry-run).",
    )
    parser.add_argument(
        "--edition",
        choices=["auto", "sang", "toi"],
        default="auto",
        help="Chọn số bản tin: 'sang' (Sáng), 'toi' (Tối), hoặc 'auto' tự nhận theo giờ GMT+7.",
    )
    parser.add_argument(
        "--limit-per-category",
        type=int,
        default=None,
        help="Giới hạn số bài tối đa mỗi nhóm (ghi đè MAX_ARTICLES_PER_CATEGORY).",
    )
    parser.add_argument(
        "--lookback-hours",
        type=int,
        default=None,
        help="Số giờ quét bài mới tính từ hiện tại (ghi đè LOOKBACK_HOURS, mặc định 24).",
    )
    parser.add_argument(
        "--preview-path",
        type=Path,
        default=PREVIEW_HTML_PATH,
        help=f"Đường dẫn file HTML xem trước khi chạy --dry-run (mặc định: {PREVIEW_HTML_PATH.name}).",
    )
    parser.add_argument(
        "--verbose",
        action="store_true",
        help="Hiển thị log chi tiết mức DEBUG.",
    )
    return parser.parse_args(argv)


def run_pipeline(args: argparse.Namespace) -> int:
    now_utc = datetime.now(timezone.utc)
    settings = Settings.from_env()

    if args.limit_per_category is not None:
        settings = replace(settings, max_articles_per_category=max(1, args.limit_per_category))
    if args.lookback_hours is not None:
        settings = replace(settings, lookback_hours=max(1, args.lookback_hours))

    edition = detect_edition_slot(now_utc) if args.edition == "auto" else args.edition

    logger.info(
        "=== Khởi chạy Daily News Agent (edition=%s | dry_run=%s | lookback=%dh | limit=%d/nhóm | model=%s) ===",
        edition,
        args.dry_run,
        settings.lookback_hours,
        settings.max_articles_per_category,
        settings.gemini_model,
    )

    # 1. Load & prune sent article history (>7 days)
    sent_articles = load_sent_articles(SENT_ARTICLES_PATH)
    sent_articles = prune_sent_articles(
        sent_articles,
        retention_days=settings.retention_days,
        now_utc=now_utc,
    )

    # 2. Fetch RSS feeds across 3 categories
    articles_by_category = fetch_all_articles(
        settings=settings,
        sent_articles=sent_articles,
        now_utc=now_utc,
    )
    all_articles = [
        article
        for articles in articles_by_category.values()
        for article in articles
    ]

    if not all_articles:
        logger.info("Không có bài báo mới nào trong %d giờ qua. Kết thúc.", settings.lookback_hours)
        if not args.dry_run:
            save_sent_articles(
                SENT_ARTICLES_PATH,
                sent_articles,
                retention_days=settings.retention_days,
                now_utc=now_utc,
            )
        return 0

    # 3. Extract full text (Jina Reader -> Trafilatura -> RSS fallback)
    extract_all_articles(articles_by_category, settings=settings)

    # 4. Summarize via Gemini (or produce offline inspection draft in --dry-run when no key is set)
    if settings.gemini_api_key:
        digest_html = summarize_news(
            articles_by_category=articles_by_category,
            settings=settings,
            now_utc=now_utc,
            edition=edition,
        )
    elif args.dry_run:
        logger.warning(
            "Chưa thiết lập GEMINI_API_KEY trong .env — tạo bản nháp kiểm tra dữ liệu đầu vào (preview.html)."
        )
        digest_html = build_offline_dry_run_digest(
            articles_by_category=articles_by_category,
            now_utc=now_utc,
            edition=edition,
        )
    else:
        logger.error(
            "Thiếu GEMINI_API_KEY! Vui lòng cấu hình trong .env hoặc GitHub Secrets trước khi chạy thật."
        )
        return 1

    # 5. Deliver or preview
    if args.dry_run:
        save_preview_html(digest_html, output_path=args.preview_path)
        if args.publish_pages:
            publish_github_pages(
                digest_html,
                now_utc=now_utc,
                edition=edition,
                retention_days=settings.pages_archive_days,
            )
        print("\n" + "=" * 60)
        print("BẢN NHÁP BẢN TIN (--dry-run)")
        print("=" * 60)
        print(digest_html)
        print("=" * 60)
        logger.info("Hoàn tất --dry-run. Không gửi Telegram và không thay đổi data/sent_articles.json.")
        return 0

    delivered_channels: list[str] = []

    if settings.publish_github_pages or args.publish_pages:
        publish_github_pages(
            digest_html,
            now_utc=now_utc,
            edition=edition,
            retention_days=settings.pages_archive_days,
        )
        delivered_channels.append("GitHub Pages (docs/index.html)")

    has_telegram = bool(settings.telegram_bot_token and settings.telegram_chat_id)
    if has_telegram:
        send_telegram_digest(digest_html, settings=settings)
        delivered_channels.append("Telegram")
    else:
        logger.info("Chưa cấu hình TELEGRAM_BOT_TOKEN/TELEGRAM_CHAT_ID — bỏ qua gửi Telegram.")

    if not delivered_channels:
        logger.error(
            "Không có kênh phát hành nào được bật! Hãy bật PUBLISH_GITHUB_PAGES=true hoặc cấu hình Telegram."
        )
        return 1

    logger.info("Đã phát hành bản tin thành công tới: %s", ", ".join(delivered_channels))

    # 6. Persist sent URLs only after confirmed delivery/publishing
    sent_timestamp = now_utc.isoformat()
    for article in all_articles:
        sent_articles[article.url] = sent_timestamp

    save_sent_articles(
        SENT_ARTICLES_PATH,
        sent_articles,
        retention_days=settings.retention_days,
        now_utc=now_utc,
    )
    logger.info(
        "Đã cập nhật %d URL mới vào %s (tổng lưu trữ 7 ngày: %d URL).",
        len(all_articles),
        SENT_ARTICLES_PATH,
        len(sent_articles),
    )
    return 0


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    _configure_logging(verbose=args.verbose)
    try:
        return run_pipeline(args)
    except Exception as exc:
        logger.exception("Pipeline gặp lỗi nghiêm trọng: %s", exc)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
