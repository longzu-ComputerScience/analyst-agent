# Trace UC1

Trace ứng dụng dùng logger `analytics.trace`, serializer `safe_trace` với allowlist.
Trường: request_id/run_id, stage, duration_ms, attempts, error_code, row_count,
sql_fingerprint, role, policy_decision/reason_code, execution_started,
masked_columns, tables, output_repairs, tokens, model.

Không chấp nhận raw SQL, rows, password, DSN, bind parameters, free-text exception
hoặc response provider. Column/table names là metadata; không log giá trị cột.
Sink scan được test trên log thật bằng synthetic canary; không chỉ test API payload.
Remote LangSmith tracing bị tắt khi gọi model để tránh gửi prompt/rows ra sink khác.

Các event công khai trong run_events là feed SSE an toàn: event_id tăng theo từng run dưới row lock,
type, timestamp, node/message_safe/payload_safe. Không chứa SQL hoặc result rows.
Worker emit node.started/completed, run.status, input.required, result.ready,
run.failed. Heartbeat SSE là comment, không tạo event nghiệp vụ.

Bản ghi `uc01.state` dùng payload_safe hiện có làm snapshot nội bộ để không đổi
schema. SSE loại bỏ hoàn toàn type này. Snapshot giữ metadata/trạng thái, không
chứa result rows hoặc answer_text; chúng nằm ở results/messages. TTL replay chỉ
áp cho public feed; khi thêm cleanup job sau này phải giữ snapshot cuối cần khôi phục.

Trạng thái attempt được persist trước khi gọi model. Candidate chỉ được execute
sau validator và request-bound signature. Trace/log không chứa hidden chain-of-thought.

## JSONL theo run (runtime)

Sau mỗi worker job, kể cả pause/resume, hệ thống đọc timeline an toàn từ PostgreSQL rồi tự xuất `_local/artifacts/traces/<run_id>.jsonl` (đổi `OBS_TRACE_JSONL_DIR`, tắt bằng `OBS_TRACE_JSONL_ENABLED=false`). Dòng đầu là header run, các dòng sau là event. File tạm cùng thư mục và atomic replace; DB là nguồn chính. Export lỗi chỉ log `TRACE_EXPORT_FAILED`, không đổi trạng thái nghiệp vụ.

Header gồm ID nội bộ, role xác thực, trạng thái, thời gian, usage và cờ truncation. Timeline giữ stage/tool/skill, mã lỗi, policy, SHA-256 candidate SQL kể cả bản lỗi, validated fingerprint, row count, EXPLAIN cost, quyết định và tham chiếu approval. Candidate hash không nhất thiết bằng fingerprint query đã chuẩn hóa/ký. Giới hạn 2.000 sự kiện, có cờ truncated. Không lưu raw SQL, bind values, prompt, rows, tên người dùng hay session title. MCP server audit riêng không có run ID ở một số transport; client span là liên kết theo run. Đây không phải khả năng replay toàn bộ SQL theo §4.4.
