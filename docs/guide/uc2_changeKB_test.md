# Demo UC-02 — Sửa tài liệu và kiểm tra kết quả truy vấn

Kịch bản dùng định nghĩa **Khách hàng hoạt động** (`METRIC_ACTIVE_CUSTOMER`). Trong cơ sở dữ liệu demo, đổi cửa sổ từ **90 ngày** thành **60 ngày** rồi hỏi lại cùng một câu để kiểm tra release tri thức đang được dùng.

## Chuẩn bị

- Dùng cơ sở dữ liệu demo đã khởi tạo PostgreSQL/pgvector, chạy migration RAG và seed dữ liệu theo [README](../../README.md). Các lệnh bên dưới chạy từ thư mục gốc dự án.
- Trong `.env`, đặt `UC02_ENABLED=true` và `UC02_INDEXER_ENABLED=true`. Cấu hình embedding phải khớp hai gói trong `data/kb_embedding` với `EMBEDDING_MODEL=gemini-embedding-2`, `EMBEDDING_DIMENSIONS=768` và `EMBEDDING_ENDPOINT=https://generativelanguage.googleapis.com/v1beta/openai/`. Cần API key hợp lệ cho truy vấn vector và để worker tạo embedding khi sửa tài liệu.
- Dùng tài khoản có vai trò `data_admin` hoặc quyền `knowledge:write` để sửa tài liệu. Dùng chế độ frontend kết nối backend thật.

## Nạp dữ liệu mẫu

Hai gói seed gồm [knowledge.json](../../data/kb_embedding/knowledge.json) cho 6 tài liệu và [events.json](../../data/kb_embedding/events.json) cho 3 sự kiện. Xem [hướng dẫn tạo lại gói](../../data/kb_embedding/README.md) khi nguồn seed hoặc cấu hình embedding thay đổi.

```powershell
$env:PYTHONPATH = 'backend/src;db-tools/src;.'
.\_local\venv\Scripts\python.exe -m analytics_backend.retrieval.knowledge_index data/semantic/knowledge.jsonl --seed-only
.\_local\venv\Scripts\python.exe -m evals.uc11.index_events
```

Chạy lại cả hai lệnh trước khi chỉnh sửa để kiểm tra `indexed: 0` cho mỗi nguồn. Lệnh sự kiện đọc bảng `business_events`. Nếu bảng có dữ liệu khác CSV mẫu, những sự kiện chưa có vector tương thích có thể cần Gemini ở lần nạp đầu.

## Demo trên giao diện

1. Mở hai terminal. Chạy `.\_local\venv\Scripts\python.exe -m analytics_backend.dev` trong terminal thứ nhất và `npm.cmd --prefix frontend run dev` trong terminal thứ hai.
2. Mở `http://localhost:5173`, đăng nhập và hỏi **Khách hàng hoạt động được định nghĩa thế nào theo quy định của công ty?** Mở nguồn trích dẫn và kiểm tra `METRIC_ACTIVE_CUSTOMER` ghi **90 ngày**.
3. Vào **Tri thức**, tìm `METRIC_ACTIVE_CUSTOMER` và chọn **Xem / Sửa**. Trong nội dung, đổi `90 ngày` thành `60 ngày`. Chọn **Xem lại thay đổi** rồi **Lưu và lập chỉ mục**.
4. Nếu kịp hỏi lại khi tài liệu còn hiện **Đang chờ lập chỉ mục**, nguồn đã công bố vẫn ghi **90 ngày**. Khi thấy **Đã đồng bộ**, mở cuộc hội thoại mới và hỏi nguyên câu ở bước 2. Mở nguồn trích dẫn để kiểm tra cùng mã `METRIC_ACTIVE_CUSTOMER` nay ghi **60 ngày**.
5. Nếu hiện **Lập chỉ mục lỗi**, kiểm tra worker và kết nối Gemini, rồi bấm **Thử lại lập chỉ mục**. Để hoàn tác demo, sửa tài liệu về `90 ngày` và chờ phiên bản tiếp theo đồng bộ.

Nếu bạn sửa file seed trên đĩa thay vì sửa qua giao diện, chạy lại lệnh `knowledge_index` để xuất bản nội dung đó. Nạp lại seed gốc sau khi chỉnh sửa trực tiếp trên giao diện có thể đưa định nghĩa về giá trị trong seed.

## Kết quả kiểm thử ngày 03/12/2026

Kiểm thử dùng PostgreSQL/pgvector tạm, Gemini thật và API sửa tài liệu của backend. Lần nạp đầu dùng vector từ hai gói, với `indexed: 6` cho tri thức và `indexed: 3` cho sự kiện. Lần nạp lặp, cả hai trả `indexed: 0` và giữ lần lượt `unchanged: 6` và `unchanged: 3` ngay cả khi bỏ đường dẫn gói và chặn mọi lệnh gọi embedding mới.

| Thời điểm chạy cùng câu hỏi | Khớp tên metric | Tìm bằng vector |
| --- | --- | --- |
| Trước khi sửa | Phiên bản 1, 90 ngày | Phiên bản 1, 90 ngày |
| Sau khi API nhận bản sửa, khi job còn `queued` | Phiên bản 1, 90 ngày | Phiên bản 1, 90 ngày |
| Sau khi worker báo `succeeded` và công bố release mới | Phiên bản 2, 60 ngày | Phiên bản 2, 60 ngày |

Cả hai cách truy xuất đều trả nguồn `METRIC_ACTIVE_CUSTOMER`. Phạm vi kiểm thử là API chỉnh sửa, worker và kết quả truy xuất. Phần giao diện ở trên dùng để trình diễn câu trả lời chat. Cơ sở dữ liệu tạm đã được dọn sau kiểm thử.
