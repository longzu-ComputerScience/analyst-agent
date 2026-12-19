# Thiết kế database `analytics_app`

- **Schema:** `public`
- **Mục đích:** dữ liệu ứng dụng cho người dùng demo, hội thoại, run, hàng đợi worker, duyệt truy vấn, kết quả, bộ nhớ và audit.
- **ID:** UUID; thời gian ứng dụng dùng `TIMESTAMPTZ`.
- **Xóa/sửa:** FK mặc định `RESTRICT`; một số tham chiếu tùy chọn dùng `SET NULL`. Không tạo bảng checkpoint nội bộ LangGraph; để thư viện setup.

## Bảng và ý nghĩa một dòng

| Bảng | Một dòng đại diện | PK/FK và ràng buộc |
|---|---|---|
| `demo_users` | Một tài khoản demo | PK `id`; CHECK role, region, scopes |
| `sessions` | Một phiên hội thoại | PK `id`; FK `user_id` → demo_users |
| `runs` | Một lần xử lý câu hỏi | PK `id`; FK session, user, parent run, result; CHECK mode/status |
| `messages` | Một tin nhắn | PK `id`; FK session và run tùy chọn; role allowlist |
| `run_jobs` | Một job start/resume/cancel | PK `id`; FK run; CHECK operation/state/attempts |
| `run_events` | Một sự kiện trong run | PK ghép `(run_id,event_id)`; FK run |
| `approvals` | Một yêu cầu duyệt SQL | PK `id`; FK run, người hỏi, người duyệt; trạng thái/chi phí/rows |
| `query_executions` | Một bước chuẩn bị/thực thi SQL | PK `id`; FK run/result; UNIQUE `(run_id,step_key)` |
| `results` | Một kết quả đã lọc quyền | PK `id`; FK run và owner; JSON array được kiểm tra |
| `user_memories` | Một mục sở thích | PK `id`; FK user; UNIQUE `(user_id,key)` |
| `audit_events` | Một sự kiện audit | PK identity; FK actor và run tùy chọn |
| `idempotency_records` | Một yêu cầu chống lặp | PK `id`; FK actor; UNIQUE `(actor_id,route,key)` |
| `demo_user_credentials` | Thông tin đăng nhập của một user demo | PK/FK `user_id` → demo_users; UNIQUE username; hash Argon2id |

`demo_user_credentials` là migration bổ sung tại
`data/ingestion/migrations/001_demo_credentials.sql`; 12 bảng SQL bàn giao ban
đầu được giữ nguyên. Ingestion tự áp dụng migration cho DB mới hoặc DB đã có
đủ 12 bảng gốc, tổng cộng 13 bảng sau migration.

| Cột bổ sung trong demo_user_credentials | Kiểu | NULL/DEFAULT | Ý nghĩa |
|---|---|---|---|
| `user_id` | UUID | NOT NULL, PK/FK | Tham chiếu demo_users; RESTRICT khi sửa/xóa |
| `username` | VARCHAR(320) | NOT NULL, UNIQUE | Tên đăng nhập chữ thường; CHECK bằng lower(username) |
| `password_hash` | TEXT | NOT NULL | Hash Argon2id; không lưu/trả mật khẩu nguyên văn |
| `password_updated_at` | TIMESTAMPTZ | NOT NULL, now() | Thời điểm tạo hoặc reset mật khẩu |

Seed sáu user: marketing, quản lý Bắc/Trung/Nam, admin và nhân sự. Mật khẩu
đọc từ ALL_PASSWORD hoặc biến riêng trong `.env`; ALL_PASSWORD chỉ ghi đè mật
khẩu user ứng dụng, không ảnh hưởng PostgreSQL. Seed lại giữ hash; chỉ đổi hash
khi chạy `seed-app --reset-password`. Backend phải kiểm tra hash và áp quyền.

## Index

- `sessions(user_id, updated_at DESC)` cho danh sách phiên.
- `messages(session_id, created_at)` và `messages(run_id)` cho lịch sử.
- `runs(session_id, created_at DESC)`, `runs(requested_by)`, `runs(status)` cho tra cứu run.
- Unique partial index trên `runs(session_id)` khi trạng thái là `queued`, `running`, `waiting_approval`, `waiting_input` để ngăn nhiều run hoạt động trong một phiên.
- `run_jobs(state, available_at)` và partial index `lease_until` cho worker claim.
- `run_events(run_id, created_at)` cho SSE; PK `(run_id,event_id)` đảm bảo event ID không trùng trong run.
- `approvals(status, created_at)`, `approvals(requested_by)` cho hàng đợi duyệt.
- `query_executions(run_id, created_at)`, `results(owner_id, expires_at)`, `user_memories(expires_at)`, `audit_events(run_id, created_at)`, `idempotency_records(expires_at)` cho truy vấn theo nghiệp vụ.

## Ghi chú tích hợp

- `runs.result_id` và `query_executions.result_id` là FK tới `results.id`, được thêm sau khi tạo cả hai bảng để giải quyết phụ thuộc vòng.
- Ứng dụng phải đảm bảo `sessions.user_id` khớp chủ sở hữu `runs.requested_by`; FK đơn lẻ chưa thể bảo đảm quy tắc liên bảng này.
- `approvals` chỉ cho phép trạng thái `pending` khi `decided_at` NULL; các trạng thái đã quyết định cần `decided_at`.
- `updated_at` là timestamp mặc định lúc tạo; cập nhật giá trị khi update phải do backend thực hiện vì phạm vi này không dùng trigger.
- `gen_random_uuid()` cần PostgreSQL có hàm này (thường có sẵn ở phiên bản hiện đại). Không có seed data trong file.
