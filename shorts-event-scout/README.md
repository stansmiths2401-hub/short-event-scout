# Shorts Event Scout (v3)

YouTube Shorts Top Views Radar & Gaming Event Extractor — tối giản hoàn toàn theo **Views**, bảng sắp xếp chuẩn mọi cột và trích xuất sự kiện tự chia batch trên **Gemini API Free Tier**.

## Điểm mới ở bản v3
- **Bỏ hoàn toàn công thức Outlier / Điểm ưu tiên phức tạp:** Lọc và xếp thẳng theo **Views từ cao xuống thấp**.
- **Sắp xếp chuẩn mọi cột trong bảng:** Cột `Views` giữ dạng số nguyên kết hợp hiển thị rút gọn (`18M`, `9.9M`, `768K`) qua `NumberColumn(format="compact")` nên bấm tiêu đề cột sort chính xác tuyệt đối; cột `Ngày đăng` dùng `DateColumn` và `Tuổi (ngày)` dùng số nguyên chuẩn.
- **Tự động chia batch 25 video/lượt:** Có thể chạy 50–80 video trong 1 lần bấm mà không sợ model bỏ sót dòng cuối.
