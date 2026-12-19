# Analytics Agent - PostgreSQL database design

Gói gồm 3 file SQL tạo cấu trúc trong database đã có sẵn và 3 tài liệu thiết kế Markdown.

## Chạy bằng pgAdmin
Các file bàn giao vẫn có `CREATE DATABASE`, trong khi Docker đã tạo database.
Bộ ingestion đọc/nhận diện SQL và bỏ qua câu này trong bộ nhớ; không sửa file
gốc. Không chạy nguyên file trong Query Tool rồi bỏ qua lỗi để tiếp tục.

Xem [hướng dẫn ingestion](../docs/guide/Ingestion_data.md) để cài thư viện,
thử mẫu, nạp đầy đủ Việt Kết, tiếp tục sau lỗi và seed user demo. RAG chưa nạp.

## Lưu ý cần xác nhận
- Đối chiếu tên cột chính xác của CSV trước khi nạp, nhất là các tên cột danh mục và tập trạng thái `orders`.
- `analytics_rag.embeddings.embedding` hiện là JSONB tạm thời do chưa chốt model/dimension. Chuyển sang pgvector sau khi thống nhất.
- SQL được thiết kế theo tài liệu đã cung cấp; cần chạy thử trên PostgreSQL phiên bản mục tiêu trước khi nạp dữ liệu thật.
