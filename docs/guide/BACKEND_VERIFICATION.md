# Kết quả kiểm chứng backend UC1 — 2026-10-25

## Đã chạy

- Python 3.12.15: `pytest backend/tests db-tools/tests tests data/ingestion/test_ingestion.py -q`:
  **81 passed**, gồm unit, 10 case correction deterministic, API/worker, LangChain
  HTTP wire, SQL tools, scanner/PII unit và regression ingestion.
- Frontend: `npm run typecheck`, `npm test`: **147 passed**, `npm run build`: pass.
- `docker compose --profile backend config --quiet`: pass.
- `git diff --check`, compileall Python: pass.
- Cài editable backend/db-tools theo guide, import API/policy và kiểm tra đủ
  ba tên biến AGENT_* trong `.env`: pass; không in hoặc commit giá trị bí mật.

PostgreSQL tests dùng cluster tạm riêng **PostgreSQL 18** trên máy, không dùng
hoặc sửa dataset/database người dùng. Fixture tạo database ngẫu nhiên và role
read-only, kiểm tra metadata 15 bảng, PK/FK, transaction read-only, timeout 30s,
row cap/truncated/top-N, AST region rewrite, owner isolation, idempotency race,
SSE, hủy, lease fencing, clarification nhiều bước, scope thay đổi và giữ nguyên schema.
Cluster tạm được dừng sau kiểm chứng. Docker image của repo vẫn là PostgreSQL 17.

Sau yêu cầu giữ DB gốc: đã xóa migration UC1, CLI/service migrate và hoàn nguyên
ingestion. Fixture chỉ nạp SQL gốc + migration 001 demo credentials đã có trước.
81 tests Python pass trên cấu trúc này; test riêng đối chiếu cột/index trước/sau
tạo phiên, ghim và xử lý run, kiểm tra ghim qua phân trang, khôi phục budget sau
đổi worker và không phát snapshot nội bộ qua SSE. Không chạy thay đổi schema trên DB người dùng.

Provider HTTP giả lập trả function-call theo giao thức Chat Completions; test
thực sự gọi ChatOpenAI, parse structured output, chạy LangGraph và SQL thật trên
fixture. Đây là kiểm thử wiring, không đo chất lượng sinh SQL của model thật.

## Chưa chạy và giới hạn

- Docker Desktop Linux engine không hoạt động trong phiên: chưa build image hoặc
  chạy API/worker/PostgreSQL 17 bằng Compose. Config pass không thay Docker runtime test.
- AGENT_API_KEY/MODEL/ENDPOINT để trống cho người dùng điền; chưa gọi provider thật.
- Chưa chạy 33-case business benchmark trên snapshot dữ liệu local, chưa materialize
  gold thật, chưa đo EX/easy EX, latency/cost provider hay regression hai phiên bản model.
- 8/20 PII suite là unit/controlled tests đã chạy; 12 agent E2E cases và injection
  fixture thực tế còn cần model/snapshot. Không công bố acceptance PII E2E 100%.
- Validator default deny bảo thủ; một số CTE dùng projection identifier trung gian
  có thể bị từ chối dù đầu ra cuối chỉ aggregate. Không nới quyền để làm benchmark đẹp hơn.
- Demo identity không phải xác thực production; các UC ngoài nền chung và UC1 chưa triển khai.

Review độc lập đã xác nhận và sửa ba lỗi: aggregate tiết lộ identifier, tên hàm
SQLGlot canonical bị chặn nhầm và mất câu làm rõ trước đó. Regression tương ứng pass.
