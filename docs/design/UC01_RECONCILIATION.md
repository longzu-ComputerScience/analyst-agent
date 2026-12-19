# Ánh xạ đặc tả UC1 vào repo

- Đường dẫn src/ trong tài liệu UC1 được ánh xạ vào backend/src và db-tools/src
  theo README gốc. Không tạo hai bộ implementation tool.
- skills/text-to-sql/SKILL.md giữ skill owner; eval JSONL nằm evals/uc01/questions;
  artifact/gold runtime ở _local/artifacts để tránh commit dữ liệu và lộ gold cho agent.
- Không MCP theo quyết định người dùng; db-tools là thư viện Python với ba tool.
- Dùng demo user đã seed, không cookie/JWT. Mapping scope legacy ghi ở guide;
  user prompt không thay role/scope/assigned_region.
- UC1 SQLAnswer chuẩn thay answer -> answer_text và preview object -> list rows
  trong frontend/mock. Thêm ambiguous/permission_denied; status Run giữ nguyên.
- Ambiguous dùng interaction clarification, chỉ resume trong cùng run. Không mở
  rộng thành memory UC04/checkpointer nhiều lượt. Clarifications tích lũy có giới hạn.
- Executor probe tối đa 1.001 rows để biết truncated, chỉ xuất tối đa 1.000;
  preview 50. Không sửa top-N user nhỏ hơn server cap.
- Output dùng formatter từ rows, không thêm LLM tự sáng tác insight. API output
  scan phòng thủ cuối, không thay quyền theo lineage/schema.
- Policy giữ default deny; identifiers chỉ COUNT/join, không mọi aggregate.
  Có thể false-deny projection identifier trung gian; cần eval để đo, không nới quyền ngầm.
- SQLGlot canonical function names được ánh xạ whitelist cho DATE_TRUNC, TO_CHAR,
  STRING_AGG, GENERATE_SERIES. Function namespaces tùy ý bị chặn.
- Theo yêu cầu người dùng: bỏ migration UC1 và bước chạy migration backend;
  giữ nguyên schema/SQL/ingestion gốc. Dùng run_events.payload_safe cho state nội bộ,
  results/messages cho kết quả và audit_events cho thao tác ghim. Không thêm cột/index.
- TRACE_SCHEMA.md và tài liệu này là tài liệu bổ sung vì bản owner dẫn đến file
  chưa được cung cấp. Không coi chúng là nội dung đã có trong đặc tả gốc.
- Deterministic test pass và PostgreSQL fixture pass không thay live benchmark;
  chưa có API key/model/endpoint và dataset snapshot thì không công bố EX/PII E2E đạt chuẩn.
