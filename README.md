# Daily News Agent — Bản Tin Sáng & Tối Tự Động (AI, Kinh Tế, Chính Trị)

Hệ thống tự động thu thập, trích xuất toàn văn, tổng hợp và tóm tắt tin tức quan trọng **2 lần mỗi ngày** (**07:00 Sáng** & **19:30 Tối** giờ Việt Nam GMT+7) từ **25 nguồn báo chí chính thống và uy tín hàng đầu** trong nước & quốc tế bằng **Google Gemini (`google-genai`)**, đảm bảo **trích dẫn nguồn gốc chính xác tuyệt đối (Strict Citation)**, xuất bản lên **GitHub Pages (tối ưu điện thoại + tab Sáng/Tối)** và tùy chọn gửi về **Telegram**.

---

## Tính năng nổi bật

- **Thu thập tin tức 24 giờ chuẩn UTC (`src/fetcher.py`)**: Đọc song song 12 nguồn RSS thuộc 3 nhóm (**AI & Công nghệ**, **Kinh tế & Tài chính**, **Chính trị & Thế giới**), tự động chuẩn hóa múi giờ UTC, loại bỏ tham số tracking (`utm_*`, `fbclid`...), chống trùng lặp với lịch sử đã gửi (`data/sent_articles.json`) và tự động dọn dẹp dữ liệu cũ hơn 7 ngày.
- **Trích xuất toàn văn thông minh (`src/extractor.py`)**: Ưu tiên lấy nội dung sạch qua **Jina Reader** (`https://r.jina.ai/<url>`), tự động fallback sang **`trafilatura`** nếu Jina gặp lỗi/timeout/rate-limit, và cuối cùng fallback sang tóm tắt RSS để không bao giờ làm gián đoạn luồng.
- **Tóm tắt bằng Gemini & chống bịa link (`src/summarizer.py`)**: Sử dụng SDK chính thức `google-genai` (mặc định `gemini-2.5-flash`, tự động fallback sang `gemini-3.5-flash-lite` / `gemini-3.5-flash` nếu API key mới không còn quyền gọi `gemini-2.5-flash`). Đóng gói metadata cố định (`source_name`, `title`, `url`, `published_at`, `full_text` ≤ 4.000 ký tự/bài), kết hợp bộ kiểm tra hậu xử lý (whitelist) đối chiếu từng thẻ `<a href="...">` với danh sách URL đầu vào — loại bỏ hoàn toàn nguy cơ bịa link.
- **Trang đọc báo di động GitHub Pages (`src/publisher.py`)**: Tự động xuất trang web tối ưu cho điện thoại (`docs/index.html`) kèm chế độ Sáng/Tối, thanh nhảy nhanh giữa 3 chuyên mục, lưu trữ các số cũ theo ngày (`docs/archive/YYYY-MM-DD.html`, giữ tối đa 60 ngày) và hỗ trợ PWA để ghim ra màn hình chính iPhone/Android như một ứng dụng riêng.
- **Gửi Telegram an toàn (`src/notifier.py`, tùy chọn)**: Dùng `HTML` parse mode, tự động escape ký tự đặc biệt, chuẩn hóa thẻ HTML tương thích Telegram và tự động chia nhỏ thành nhiều tin nhắn cân bằng thẻ nếu nội dung vượt quá giới hạn **4.096 ký tự**. Nếu chỉ dùng GitHub Pages, bạn có thể bỏ trống cấu hình Telegram.
- **Chế độ chạy thử (`--dry-run`)**: Xuất bản nháp đẹp mắt ra file `preview.html` để xem trước trên trình duyệt mà không gửi Telegram hay thay đổi lịch sử `sent_articles.json`.
- **Chống sập hệ thống**: Mọi nguồn RSS và bài báo đều được bọc `try/except` độc lập — một báo lỗi mạng sẽ không ảnh hưởng các báo còn lại.

---

## Cấu trúc thư mục

```text
daily-news-agent/
├── .github/
│   └── workflows/
│       └── daily_news.yml      # Tự động chạy 00:00 UTC (07:00 GMT+7) + commit sent_articles.json
├── data/
│   └── sent_articles.json      # Lịch sử URL đã gửi (tự động xóa link cũ hơn 7 ngày)
├── docs/                       # Trang web GitHub Pages (tự động cập nhật hằng ngày)
│   ├── index.html              # Bản tin mới nhất (tối ưu di động + Dark Mode)
│   ├── manifest.json           # Cấu hình PWA để ghim ra màn hình chính điện thoại
│   ├── icon.svg                # Biểu tượng ứng dụng
│   └── archive/                # Lưu trữ các số báo cũ theo ngày (YYYY-MM-DD.html)
├── src/
│   ├── __init__.py
│   ├── config.py               # Danh sách 12 nguồn RSS & cấu hình biến môi trường
│   ├── fetcher.py              # Đọc RSS, lọc 24h UTC, chống trùng lặp
│   ├── extractor.py            # Jina Reader + fallback Trafilatura
│   ├── summarizer.py           # Tóm tắt bằng google-genai + Strict Citation Guard
│   ├── publisher.py            # Xuất bản GitHub Pages (mobile-first + PWA + archive)
│   ├── notifier.py             # Telegram HTML sender + auto-split 4096 ký tự + preview.html
│   └── main.py                 # Điểm chạy chính, hỗ trợ --dry-run và --publish-pages
├── .env.example                # Mẫu biến môi trường
├── .gitignore
├── requirements.txt
└── README.md
```

---

## Danh sách 25 nguồn RSS chính thống & uy tín

| Nhóm | Nguồn báo | Phân loại | Đường dẫn RSS |
| :--- | :--- | :--- | :--- |
| **I. AI & Công nghệ** | Báo Chính phủ (KH&CN) | Chính phủ VN | `https://baochinhphu.vn/khoa-hoc-cong-nghe.rss` |
| | VietnamPlus (TTXVN) | Thông tấn xã VN | `https://www.vietnamplus.vn/rss/cong-nghe-318.rss` |
| | VnExpress Khoa học & Công nghệ | Báo uy tín VN | `https://vnexpress.net/rss/khoa-hoc-cong-nghe.rss` |
| | MIT Technology Review | Quốc tế (MIT) | `https://www.technologyreview.com/feed/` |
| | The Verge (AI) | Quốc tế | `https://www.theverge.com/rss/ai-artificial-intelligence/index.xml` |
| | TechCrunch AI | Quốc tế | `https://techcrunch.com/category/artificial-intelligence/feed/` |
| | Ars Technica | Quốc tế | `https://feeds.arstechnica.com/arstechnica/index` |
| | OpenAI News | Chính thức (AI) | `https://openai.com/news/rss.xml` |
| **II. Kinh tế & Tài chính** | Báo Chính phủ (Kinh tế) | Chính phủ VN | `https://baochinhphu.vn/kinh-te.rss` |
| | VietnamPlus (TTXVN) | Thông tấn xã VN | `https://www.vietnamplus.vn/rss/kinh-te-311.rss` |
| | VnExpress Kinh doanh | Báo uy tín VN | `https://vnexpress.net/rss/kinh-doanh.rss` |
| | VnEconomy | Kinh tế VN | `https://vneconomy.vn/tin-moi.rss` |
| | BBC Business | Quốc tế (Anh) | `https://feeds.bbci.co.uk/news/business/rss.xml` |
| | CNBC Economy | Quốc tế (Mỹ) | `https://search.cnbc.com/rs/search/combinedcms/view.xml?partnerId=wrss01&id=20910258` |
| | Financial Times | Quốc tế (Tài chính) | `https://www.ft.com/rss/home` |
| | The Economist | Quốc tế (Kinh tế) | `https://www.economist.com/finance-and-economics/rss.xml` |
| **III. Chính trị & Thế giới** | Báo Chính phủ | Chính phủ VN | `https://baochinhphu.vn/chinh-tri.rss` |
| | Báo Nhân Dân | Cơ quan TW Đảng | `https://nhandan.vn/rss/chinhtri-1171.rss` |
| | VietnamPlus (TTXVN) | Thông tấn xã VN | `https://www.vietnamplus.vn/rss/chinh-tri-209.rss` |
| | VnExpress Thời sự | Báo uy tín VN | `https://vnexpress.net/rss/thoi-su.rss` |
| | VnExpress Thế giới | Báo uy tín VN | `https://vnexpress.net/rss/the-gioi.rss` |
| | BBC World | Quốc tế (Anh) | `https://feeds.bbci.co.uk/news/world/rss.xml` |
| | Al Jazeera | Quốc tế | `https://www.aljazeera.com/xml/rss/all.xml` |
| | UN News | Liên Hợp Quốc | `https://news.un.org/feed/subscribe/en/news/all/rss.xml` |
| | France 24 | Đài quốc gia Pháp | `https://www.france24.com/en/rss` |

---

## Hướng dẫn lấy API Key & cấu hình

### Bước 1: Lấy `GEMINI_API_KEY` (Google AI Studio)
1. Truy cập [Google AI Studio — API Keys](https://aistudio.google.com/apikey) và đăng nhập bằng tài khoản Google.
2. Nhấn **Create API key**, chọn project (hoặc tạo project mới) và sao chép chuỗi key.

### Bước 2: Tạo Telegram Bot & lấy `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID`
1. Mở Telegram, tìm bot **`@BotFather`** và gửi lệnh `/newbot`.
2. Đặt tên hiển thị và username kết thúc bằng `bot` (ví dụ: `my_daily_news_vn_bot`).
3. Sao chép **HTTP API Token** mà `@BotFather` cấp -> đây là `TELEGRAM_BOT_TOKEN`.
4. **Nhấn vào link bot mới tạo và gửi `/start`** (bắt buộc để bot được phép nhắn tin cho bạn).
5. Lấy `TELEGRAM_CHAT_ID`:
   - Cách nhanh: Nhắn tin cho **`@userinfobot`** (hoặc `@getmyid_bot`) để lấy `Id` cá nhân của bạn.
   - Nếu gửi vào Group/Channel: Thêm bot vào nhóm/kênh (cấp quyền gửi tin nhắn), sau đó mở trình duyệt truy cập `https://api.telegram.org/bot<TELEGRAM_BOT_TOKEN>/getUpdates` để xem trường `"chat": {"id": -100...}`.

---

## Cài đặt & chạy thử trên máy cá nhân

### 1. Tạo môi trường ảo và cài thư viện
```bash
python -m venv .venv

# Windows (PowerShell)
.\.venv\Scripts\Activate.ps1

# macOS / Linux
source .venv/bin/activate

pip install -r requirements.txt
```

### 2. Tạo file `.env`
Sao chép từ `.env.example` thành `.env` và điền thông tin thật của bạn:
```env
GEMINI_API_KEY=AIzaSy...
GEMINI_MODEL=gemini-2.5-flash
TELEGRAM_BOT_TOKEN=123456789:ABCdef...
TELEGRAM_CHAT_ID=987654321
```

### 3. Chạy kiểm thử (`--dry-run`)
```bash
python -m src.main --dry-run
```
- Lệnh này sẽ thu thập tin thật từ RSS, trích xuất toàn văn, tóm tắt bằng Gemini và xuất ra file `preview.html` (mở trực tiếp bằng trình duyệt để xem bố cục) mà **không** gửi Telegram và **không** ghi đè `data/sent_articles.json`.
- Bạn có thể truyền thêm `--limit-per-category 4` để test nhanh hơn.

### 4. Chạy thật (gửi Telegram & lưu lịch sử)
```bash
python -m src.main
```

---

## Triển khai tự động mỗi sáng trên GitHub Actions

### Bước 1: Đẩy mã nguồn lên GitHub
```bash
git init
git add .
git commit -m "feat: initialize daily-news-agent"
git branch -M main
git remote add origin https://github.com/<username>/<ten-repo>.git
git push -u origin main
```

### Bước 2: Thêm GitHub Secrets
1. Vào repository trên GitHub → **Settings** → **Secrets and variables** → **Actions**.
2. Nhấn **New repository secret** và thêm:
   - **Bắt buộc:** `GEMINI_API_KEY`
   - **Tùy chọn (nếu muốn nhận song song qua Telegram):** `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID`
   - **Tùy chọn khác:** `GEMINI_MODEL` (mặc định `gemini-2.5-flash`), `JINA_API_KEY`

### Bước 3: Bật GitHub Pages để đọc trên điện thoại
1. Vào **Settings** → **Pages** (thanh bên trái).
2. Tại mục **Build and deployment → Source**, chọn **Deploy from a branch**.
3. Chọn Branch **`main`**, thư mục **`/docs`**, sau đó nhấn **Save**.
4. Đợi khoảng 30–60 giây, GitHub sẽ hiển thị link trang báo cá nhân của bạn dạng:
   `https://<username>.github.io/<ten-repo>/`
5. **Ghim ra màn hình chính điện thoại (dùng như app riêng):**
   - **iPhone (Safari):** Mở link trên → nhấn nút **Chia sẻ (Share)** → chọn **Thêm vào MH chính (Add to Home Screen)**.
   - **Android (Chrome):** Mở link trên → nhấn menu **⋮** → chọn **Thêm vào màn hình chính (Add to Home screen / Install app)**.

### Bước 4: Kiểm tra quyền commit cho Actions & chạy thử
1. Vào **Settings** → **Actions** → **General** → mục **Workflow permissions**, đảm bảo chọn **Read and write permissions** (workflow cũng đã khai báo `permissions: contents: write`).
2. Vào tab **Actions** → chọn workflow **Daily News Digest** → nhấn **Run workflow** để chạy ngay lập tức.
3. Từ hôm sau trở đi, hệ thống sẽ tự động chạy **2 lần/ngày** vào lúc **07:00 Sáng (00:00 UTC)** và **19:30 Tối (12:30 UTC)** theo giờ Việt Nam, cập nhật tab **Sáng / Tối** trên `docs/index.html` (và gửi Telegram nếu bạn đã điền Secret Telegram).

---

## Xử lý sự cố thường gặp

- **Telegram báo lỗi `chat not found`**: Đảm bảo bạn đã mở cuộc trò chuyện với bot và nhấn `/start` (hoặc đã thêm bot làm Admin nếu gửi vào Channel).
- **Jina Reader bị chậm hoặc giới hạn tốc độ (HTTP 429)**: Hệ thống tự động chuyển sang `trafilatura` để trích xuất trực tiếp từ trang báo. Nếu muốn Jina chạy nhanh hơn, bạn có thể tạo key miễn phí tại [jina.ai/reader](https://jina.ai/reader) và thêm vào `JINA_API_KEY`.
- **GitHub Actions không chạy đúng từng phút lúc 07:00**: GitHub Actions `schedule` cron có thể trễ tự nhiên 5–15 phút vào khung giờ cao điểm đầu giờ (`00:00 UTC`). Đây là cơ chế hàng đợi mặc định của GitHub.
