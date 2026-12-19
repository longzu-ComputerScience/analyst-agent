# Gói embedding seed

Đặt hai gói vector trong thư mục này để dùng khi dựng kho tri thức từ dữ liệu mẫu. Gói chỉ lưu hash nội dung, vector và thông tin tương thích. Dùng cùng endpoint, model và số chiều cho máy tạo và máy nạp gói.

## Tạo hoặc cập nhật gói

Chạy từ thư mục gốc trên PowerShell với cấu hình embedding và API key đã có trong `.env`. Hai lệnh tạo gói đọc dữ liệu mẫu trong repo trực tiếp. Một người trong nhóm có thể tạo gói và commit các file JSON để những người khác dùng chung.

```powershell
$env:PYTHONPATH = 'backend/src;db-tools/src;.'
.\_local\venv\Scripts\python.exe -m analytics_backend.retrieval.knowledge_index data/semantic/knowledge.jsonl --seed-only --write-embedding-bundle data/kb_embedding/knowledge.json
.\_local\venv\Scripts\python.exe -m evals.uc11.index_events --seed-csv data/uc11_event/vietket_business_events.csv --write-embedding-bundle data/kb_embedding/events.json
```

## Nạp vào PostgreSQL

Sau khi khởi tạo database, áp dụng các migration RAG và nạp bảng nghiệp vụ, chạy từ thư mục gốc:

```powershell
$env:PYTHONPATH = 'backend/src;db-tools/src;.'
.\_local\venv\Scripts\python.exe -m analytics_backend.retrieval.knowledge_index data/semantic/knowledge.jsonl --include-db-schema
.\_local\venv\Scripts\python.exe -m evals.uc11.index_events
```

Hai lệnh tự đọc `knowledge.json` và `events.json` nếu có. Dùng `--embedding-bundle` để chỉ định file khác. Nội dung không đổi đã có chỉ mục được giữ lại. Nội dung mới như schema của DB hoặc sự kiện đã chỉnh sửa có thể cần gọi provider. Ứng dụng vẫn dùng cấu hình embedding lúc chạy để truy xuất theo câu hỏi.
