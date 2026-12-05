# Shorts Event Scout

YouTube Shorts Outlier Radar & Gaming Event Extractor — tối ưu riêng cho **Gemini API Free Tier** và triển khai trên **Streamlit Community Cloud**.

## Cấu trúc dự án

```text
shorts-event-scout/
├── .streamlit/config.toml   # SaaS Dark Theme chuẩn hóa
├── src/
│   ├── config.py            # Mốc thời gian P1 (60-180d), P2 (180-540d) & danh sách Gemini Free
│   ├── storage.py           # SQLite tự khôi phục khi F5 + Cache sự kiện riêng từng video_id
│   ├── scraper.py           # yt-dlp quét phẳng /shorts + 4 luồng lấy ngày đăng & 250 ký tự thoại
│   ├── outlier.py           # Rolling Median (cụm 41 Shorts) + trọng số P1 (x1.5)
│   ├── ai_extractor.py      # Nén payload TSV + chỉ gửi video CHƯA có trong cache
│   └── ui/
│       ├── styles.py        # Design tokens CSS & tabular-nums
│       └── components.py    # Header, KPI Strip, Sidebar & Backup/Restore Cache
├── app.py                   # Entrypoint chính
├── requirements.txt
└── .gitignore
```

## Triển khai trên Streamlit Cloud (GitHub)

1. Giải nén file `.zip` và đẩy toàn bộ các file/thư mục bên trong `shorts-event-scout/` lên thư mục gốc của repo GitHub.
2. Trên **Streamlit Community Cloud**, chọn **Main file path** là `app.py`.
3. Vào **Settings -> Secrets** của app và dán:
   ```toml
   GEMINI_API_KEY = "AIzaSy..."
   ```
