# Thiết kế backend nền và UC-01

Ngày: 2026-10-25. Trạng thái: người dùng đã duyệt; xem guide và báo cáo kiểm chứng để biết trạng thái triển khai.

## 1. Yêu cầu đã chốt

- Xây nền backend dùng chung và triển khai UC-01, không triển khai nghiệp vụ toàn bộ 10 UC.
- FastAPI cho HTTP API; LangGraph điều khiển workflow; LangChain gọi model tương thích OpenAI.
- Dùng demo user theo cách frontend hiện tại. Không thêm cookie/token authentication.
- Contract UC-01 là chuẩn khi khác frontend. Giữ cấu trúc repository theo README gốc.
- Kết nối PostgreSQL do Compose hiện có quản lý. Không triển khai MCP server/client/transport trong đợt này.
- API key, model, endpoint nằm trong `.env` gốc; mẫu để trong `.env.example`.
- Có tài liệu sử dụng backend trong `docs/guide/BACKEND.md`.
- Điều chỉnh theo yêu cầu sau triển khai: giữ nguyên schema DB gốc, bỏ migration UC1;
  tận dụng các bảng và cột JSON hiện có, không thêm bảng/cột/index.

Nguồn: README gốc, `frontend/docs/`, `frontend/src/api/contracts.ts`, SQL trong
`data/sql/`, và bộ đặc tả `../ĐẶC TẢ UC/Đặc tả UC1/` phiên bản 1.2.0.
Schema SQL thực tế là nguồn sự thật cho bảng/cột; không dùng tên bảng giả từ ví dụ.

## 2. Cách triển khai và lựa chọn

Chọn một backend FastAPI và một worker Python dùng các bảng hàng đợi PostgreSQL
đã có. Worker gọi LangGraph và thư viện Python `db-tools` trực tiếp. Không cần
Redis/Celery để phục vụ phạm vi này.

Đã cân nhắc chạy graph ngay trong HTTP request: ít tiến trình hơn nhưng không
phù hợp hợp đồng POST run trả 202, SSE, hủy và trạng thái lâu dài. Không chọn.
Kiến trúc qua MCP phù hợp mục tiêu toàn đồ án nhưng được người dùng hoãn sang UC-09.

Luồng: frontend -> API -> analytics_app.run_jobs -> worker -> graph -> db-tools
-> vietket_analytics. API/worker ghi trạng thái và sự kiện vào analytics_app.

Backend chạy local kết nối `127.0.0.1:POSTGRES_PORT`; khi chạy trong Compose dùng
hostname `postgres:5432`. Mở rộng Compose hiện có bằng API/worker, không tạo infra mới.
Chỉ truy cập analytics_rag khi có nghiệp vụ tương ứng trong đợt khác.

## 3. Cấu trúc và trách nhiệm

```text
backend/
  pyproject.toml
  src/analytics_backend/
    main.py
    config.py
    api/dependencies.py
    api/routes/{auth,sessions,runs,results,health}.py
    schemas/{api,uc01}.py
    database/{connection,repositories}.py
    services/{identity,runs,events}.py
    worker.py
    agents/text_to_sql/{state,graph,nodes,prompts}.py
  tests/
db-tools/
  pyproject.toml
  src/analytics_db_tools/
    contracts.py
    database/{config,connection}.py
    schema_tool.py
    validator_tool.py
    executor_tool.py
    policy.py
    output_safety.py
  tests/
policies/rbac.yaml
skills/text-to-sql/SKILL.md
evals/uc01/{questions,runner.py,comparator.py}
tests/                       # Kiểm thử xuyên thành phần
docs/design/BACKEND_UC01.md
docs/design/TRACE_SCHEMA.md
docs/design/UC01_RECONCILIATION.md
docs/guide/BACKEND.md
```

Thư viện `db-tools` không có HTTP/MCP server. Các contract tool chỉ định nghĩa
một lần tại đây để backend import. Contract SQLAnswer thuộc backend. Chưa cần
packages/ hoặc contracts/ ở gốc. Chỉ tạo file/thư mục có chức năng thực tế.

Tài liệu skill nghiệp vụ được chuyển từ bản cung cấp vào `skills/text-to-sql/`.
Chỉ sửa đường dẫn khi ánh xạ; ghi khác biệt có ý nghĩa trong UC01_RECONCILIATION.
Eval/gold không được đọc vào context model. Artifact phát sinh ở `_local/artifacts/`.

## 4. API và demo identity

Giữ prefix `/api/v1`, error envelope `{request_id,error:{code,message,retryable}}`.
Triển khai các endpoint auth/login, demo-users, sessions CRUD, tạo/đọc run,
run events, inputs, cancel, đọc results, health/live và health/ready theo frontend.
Các endpoint UC khác không tạo response giả để biểu diễn là đã hoàn thành.
Mode khác `chat` bị từ chối bằng lỗi MODE_NOT_IMPLEMENTED.

`GET /demo-users` trả UUID user đã seed và metadata được phép công khai.
`POST /auth/login` xác minh Argon2id theo bảng demo_user_credentials hiện có,
trả request_id/user theo frontend; không phát hành token hoặc cookie.
Các request tiếp theo dùng X-Demo-User-Id. Backend tra DB để lấy enabled,
role, region_scope và scopes, không tin role/scope do request hoặc LLM tự khai.
Header demo cho phép chọn danh tính demo, không phải chứng minh đã đăng nhập;
hạn chế này phải được ghi rõ trong hướng dẫn. Dịch vụ mặc định bind loopback.

Chỉ chủ sở hữu được truy cập session/run/result và SSE. Không tồn tại hoặc khác
chủ trả 404. Thiếu/sai/disabled demo identity trả 401 cho API cần danh tính.
Login không trả hash, không ghi password vào log; response sai thông tin dùng
thông báo chung. Có giới hạn số lần login thử để tránh gọi liên tục.

Session: title 1–120 ký tự sau trim, hỗ trợ pinned, phân trang ghim trước rồi
updated_at/id. Ẩn session chưa có câu hỏi được nhận. Xóa mềm session để giữ FK
và audit; session đã xóa không truy cập được tài nguyên con. Có run đang hoạt
động thì trả 409 SESSION_BUSY; không tự coi yêu cầu hủy là hủy xong.

Tạo run: question tối đa 8.000 ký tự; transaction tạo run/job/message cùng
idempotency record. Key gắn actor/route/payload hash: cùng key/payload trả kết
quả đã ghi; cùng key khác payload trả 409. Partial unique index hiện có bảo vệ
một active run/session; xử lý đúng khi request đồng thời.

## 5. SQLAnswer chuẩn và frontend

SQLAnswer giữ đủ trường `intent`, `sql`, `tables_used`, `attempts`,
`result_preview` (list các object, tối đa 50 dòng), `answer_text`, `status`,
`execution_time_ms`. Status: ok, no_data, cannot_answer, ambiguous,
permission_denied, error. Không đổi permission_denied thành cannot_answer.

API GET run vẫn dùng envelope Run, đặt SQLAnswer tại result.sql_answer.
Metadata bảng đầy đủ và tối đa 1.000 dòng lưu ở results, đọc bằng GET results.
Thêm result_id làm trường liên kết tùy chọn ngoài các trường bắt buộc UC1.
Frontend cập nhật type/render và mock/test liên quan để sử dụng answer_text,
preview list, đủ sáu status. Không duy trì hai contract SQLAnswer trái nhau.
DataTable lấy danh sách cột từ preview khi có dữ liệu; FullResult vẫn dùng
QueryResult với metadata cột do executor trả. Không tạo chart/reviewer giả.

Business outcome ok/no_data/cannot_answer/permission_denied kết thúc run ở
succeeded; lỗi kỹ thuật ở failed. Status ambiguous chuyển run sang waiting_input
với interaction.kind=clarification. POST inputs chỉ chấp nhận interaction đang
chờ của chủ sở hữu, đóng interaction và enqueue resume trong một transaction.
Chỉ tiếp tục làm rõ câu hỏi hiện tại, không triển khai memory hội thoại UC-04.
Ngân sách 3 candidate áp trên cùng run, kể cả khi resume; không reset để vượt hạn.

## 6. Workflow và tools

Graph: parse_intent -> retrieve_schema -> generate_sql -> validate_sql ->
execute_sql -> format_output. Các nhánh thiếu nguồn/mơ hồ kết thúc trước khi
sinh/chạy SQL; policy denial dừng trước execution và không correction để lách quyền.

Mỗi yêu cầu sinh candidate tăng attempts, tối đa 3. Syntax/identifier/type error
có thể correction với lỗi đã sanitize. Timeout chỉ sửa nếu tối ưu vẫn giữ nghĩa;
không lặp query cũ. Query rỗng hợp lệ trả no_data; không đổi filter để ép có dữ liệu.
Output repair tối đa 2 lần, tính riêng; hết hạn trả SQLAnswer error hợp schema.

LangChain ChatOpenAI nhận API key/model/base URL từ env. Dùng structured output
theo JSON schema qua tool/function calling (không bắt buộc native json_schema
API của OpenAI), validate lại bằng Pydantic. Endpoint phải là base URL của API,
thường kết thúc /v1, không phải đường dẫn đầy đủ /chat/completions. Nếu provider
không hỗ trợ function calling, báo lỗi cấu hình rõ ràng; không tự chuyển giao thức.

get_schema đọc catalog thật, comments, PK/FK ghép theo ordinality của 15 bảng.
Metadata/comment là dữ liệu không đáng tin, không nâng thành system instruction.
Không đọc sample PII. Phase 1 có thể gửi metadata gọn của toàn bộ bảng được phép.

Validator SQLGlot: một SELECT/WITH SELECT, cấm DML trong CTE, SELECT INTO,
multi-statement, system/external/file access và hàm có side effect. Resolve
alias/CTE/subquery/column bằng scope và metadata thật; không xác định được thì
fail closed. Sửa LIMIT trên AST final query, giữ ORDER BY và giới hạn top-N nhỏ hơn.
Không cho model tự cấp cờ validated. ValidatedQuery gắn request/candidate và
fingerprint, executor chỉ chấp nhận candidate đã xác nhận trong cùng lượt.

Executor dùng mcp_reader dù chưa có MCP transport, transaction read-only,
statement_timeout=30.000 ms tại PostgreSQL, tối đa 1.000 dòng, truncate minh bạch.
Đọc kiểm tra thêm một dòng khi cần xác định truncated, không thay đổi top-N user.
Không tạo bảng/ETL trong agent. Model không có quyền truy cập migration account.

Trả lời tiếng Việt dựa trên kết quả thật; không tính tổng KPI từ preview bị cắt.
Ưu tiên formatter xác định cho bảng/kết quả tổng hợp thay vì thêm bước LLM tự suy số.
Giữ metric rules trong skill, đặc biệt GMV/net GMV/AOV, grain, refund và date range.

## 7. Policy baseline và scopes hiện có

Dùng rbac.yaml được cung cấp làm baseline, kiểm tra sensitive columns ở mọi vị
trí AST, không chỉ SELECT. Marketing không có PII/salary; HR chỉ có trường được
cấp; admin không tự có raw PII. Identifier dùng join/aggregate khác với projection.
Masking chỉ khi policy cấp rõ và được áp trước khi raw value rời executor;
thiếu masking strategy thì fail closed. Output và log có scanner phòng thủ cuối.

Quyết định đề xuất để tương thích user đã seed: dịch capability tại backend theo
role và legacy scopes, không sửa mật khẩu/UUID user. `data:read` của marketing/
regional -> business:read; `knowledge:write`/`approval:decide` của admin chỉ ánh xạ
quyền metadata/duyệt tương ứng, không cấp business/PII; `data:sensitive` của
hr_staff -> hr:read và hr:compensation:read, không cấp customer PII hoặc hr:contact:read.
Không ánh xạ data:sensitive của role khác thành quyền raw PII chung.
Policy/test phải thể hiện rõ mapping này; không có scope hợp lệ thì từ chối.

BAC/TRUNG/NAM trong DB là assigned_region chuẩn. Regional manager broad query
được scope bằng AST ở nguồn orders và các nguồn liên quan theo FK; yêu cầu rõ
ngoài miền bị từ chối. Không áp filter đơn giản ở outer SELECT rồi coi là đủ.
Truy vấn không chứng minh được row scope an toàn phải bị chặn, có test cho CTE,
EXISTS, UNION, correlated subquery và aggregate. Áp tương tự khi đọc result đã lưu.

## 8. Persistence, worker và sự kiện

Giữ nguyên các file SQL, schema DB và ingestion trước khi triển khai backend.
Trạng thái UC1 có version được lưu bằng bản ghi nội bộ `uc01.state` trong cột
run_events.payload_safe hiện có. Worker/API đọc snapshot mới nhất theo event_id.
Đáp án metadata nằm trong snapshot; text ở messages, rows ở results, không đưa
rows/answer_text vào event nội bộ hoặc SSE. SSE loại type `uc01.state`.
Ghim/bỏ ghim ghi audit_events action `session.pin`, target_ref=session UUID;
đọc thao tác mới nhất để sắp xếp/phân trang. ID sự kiện dùng MAX(event_id)+1
trong transaction đã khóa runs row, không cần cột counter bổ sung.
Không triển khai LangGraph checkpointer/memory UC-04 trong đợt này; trạng thái
UC1 serialize bằng schema có version, resume lại graph tại nhánh được cho phép.

Worker claim job bằng transaction/row lock SKIP LOCKED, có lease, heartbeat và
claim_version chống worker cũ ghi đè worker mới. Kiểm tra cancel giữa các node
và hủy query DB đang chạy khi có thể. Chỉ worker xác nhận cancelled. Run bị mất
worker có thể nhận lại, nhưng không tuyên bố exactly-once đối với LLM/SELECT:
phục hồi có thể lặp candidate sau crash. Không vượt attempt budget đã persist.
Worker cũ không được persist kết quả khi mất lease hoặc khi run đã kết thúc.

SSE đọc run_events, replay theo Last-Event-ID, heartbeat và dừng khi run terminal.
Event ID tăng riêng theo run và được cấp phát an toàn trong transaction.
Cursor hết hạn trả 409 EVENT_CURSOR_EXPIRED để frontend tải snapshot. Giữ event
24 giờ theo cấu hình; snapshot run và quyền sở hữu là nguồn trạng thái chuẩn.
Không gửi raw rows, sensitive literal hoặc lỗi driver trong event/log.
Kết quả có TTL cấu hình (mặc định 24 giờ); hết hạn trả 410 RESULT_EXPIRED.

## 9. Cấu hình và vận hành

Mở rộng `.env.example`: AGENT_API_KEY, AGENT_MODEL, AGENT_ENDPOINT,
POSTGRES_HOST, API_HOST/API_PORT, CORS_ORIGINS và thời hạn result/event.
Không đặt model/provider/key thật mặc định; báo cấu hình thiếu khi chạy worker.
Tái sử dụng POSTGRES_PORT, APP_RUNTIME_PASSWORD, MCP_READER_PASSWORD hiện có.
Không log DSN/credential và không đưa secret vào VITE_*.

API dùng app_runtime để đọc/ghi analytics_app; tools dùng mcp_reader để đọc
vietket_analytics. Backend không có migration và không dùng app_migrator. API readiness kiểm tra
app DB/schema; worker có kiểm tra cấu hình LLM và analytics DB khi khởi động.
Health không gọi model có tính phí cho mỗi lần poll.

Guide gồm PowerShell chạy venv, cài dependencies, dùng schema DB gốc,
Docker PostgreSQL, API/worker local và Compose, frontend thật, curl/Invoke-RestMethod,
SSE, demo identity, sáu status, cancel/clarify, test/eval và lỗi thường gặp.
README cập nhật đúng trạng thái thực sau kiểm chứng, không tuyên bố UC khác xong.

## 10. Kiểm chứng và tiêu chí hoàn thành

- Unit: schema PK/FK; validator an toàn, column lineage/row-scope/masking;
  candidate provenance; attempts/output repair; status/no_data; config và redaction.
- API/worker integration: owner isolation, disabled user, idempotency đồng thời,
  busy session, pin/delete, job lease, cancel, replay SSE và clarification resume.
- Frontend: typecheck, test và build sau đổi SQLAnswer, gồm mock và renderer.
- PostgreSQL thật: read-only/timeout/row cap, schema giữ nguyên trước/sau hoạt động backend, metadata
  đủ 15 bảng và query theo demo role. Chỉ chạy trên môi trường có đủ cấu hình.
- Giữ smoke 10 case, full 33 case và PII/RBAC 20 case riêng; bổ sung correction
  suite ít nhất 10 case. Gold chỉ materialize từ snapshot DB thật, không bịa số.
- Báo EX toàn bộ >=70%, easy >=85%, unanswerable 3/3; SQL safety 100%,
  attempts <=3, output hợp schema 100%; correction >=50% trên lỗi sửa được.
- PII/policy: chặn trước execution 100%, không raw PII trái phép ở model/API/log,
  positive controls HR/marketing hợp lệ không bị chặn nhầm. Eval bảo mật không
  cộng vào EX nghiệp vụ. Ghi latency/token/cost và regression hai cấu hình khi có thể.
- Nếu thiếu Docker/data/API key/provider support, báo phần chưa chạy và lý do;
  không dùng test giả để khẳng định end-to-end hoặc chất lượng model.

## 11. Ngoài phạm vi và lựa chọn của người triển khai

Không làm MCP, semantic RAG pipeline, chart/insight UC-03, memory UC-04,
root-cause, reviewer, expensive-query approval hoặc report. An toàn tối thiểu
UC1 vẫn bắt buộc và không được hoãn vì UC-08 chưa hoàn thiện.

Người triển khai quyết định chi tiết ORM/repository nhỏ,
toolchain Python phù hợp 3.11/3.12, dependency versions sau kiểm tra tài liệu
chính thức và định dạng output bảng. Không thay framework/phạm vi/contract.
Tài liệu TRACE_SCHEMA và UC01_RECONCILIATION là phần bổ sung do bộ đặc tả được
cung cấp dẫn tới tài liệu chưa tồn tại; không xem như nội dung owner đã bàn giao.
