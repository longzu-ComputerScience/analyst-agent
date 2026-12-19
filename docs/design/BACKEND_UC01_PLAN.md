# Backend UC01 Implementation Plan

> For agentic workers: use superpowers:executing-plans to implement task by task.

Goal: backend nền và UC1 chạy trên PostgreSQL hiện có, tích hợp frontend.
Architecture: FastAPI -> run_jobs -> worker -> LangGraph -> db-tools Python.
Tech Stack: Python 3.12, FastAPI, LangGraph, LangChain OpenAI, psycopg, SQLAlchemy, SQLGlot.
Spec: BACKEND_UC01.md (người dùng đã duyệt ngày 2026-10-25).

## Global constraints

Không MCP; demo identity; UC1 canonical SQLAnswer; 3 candidates; 2 output repairs;
timeout 30 giây; execution 1.000 rows; preview 50. Không thay/reset dữ liệu hoặc schema DB gốc.
Triển khai trực tiếp trên nhánh backend hiện có; không đổi checkout hoặc commit
thay người dùng. Quyền code đã được xác nhận, không yêu cầu duyệt từng bước.

## Review focus

- SQL lineage/CTE/UNION không vượt quyền cột hoặc miền (task 1).
- Worker mất lease không ghi đè kết quả mới; hủy và resume đúng (task 3).
- Idempotency race và truy cập chéo user (task 3).
- Provider trả output sai không vượt budget và không log payload (task 2).
- Frontend mock và real cùng SQLAnswer, không mất tính năng demo (task 4).

## Task 1 — Contracts, cấu hình, tools an toàn

Files: db-tools/pyproject.toml, src/analytics_db_tools/{contracts,schema_tool,
validator_tool,executor_tool,policy,output_safety}.py, database/connection.py;
backend/pyproject.toml; backend/src/analytics_backend/config.py; policies/rbac.yaml.
Produces: GetTableSchemaTool.run -> SchemaInfo; ValidateSQLTool.run -> ValidationResult;
ExecuteSQLTool.run(ValidatedQuery, request_id) -> ExecutionResult.

- [ ] Viết tests denied SQL, alias/CTE/UNION/PII/miền, cap, provenance; chạy thấy fail.
- [ ] Implement tools/config, đọc policy bản cung cấp; dùng SQLGlot scope resolution.
- [ ] Chạy tests, xác nhận pass; ghi bằng chứng vào progress.

## Task 2 — LangGraph UC1

Files: backend/src/analytics_backend/schemas/uc01.py;
agents/text_to_sql/{state,graph,nodes,prompts}.py; skills/text-to-sql/SKILL.md.
Consumes: tools task 1. Produces: UC01Agent.run(question, principal, request_id,
initial_state, checkpoint) -> SQLAnswer + safe execution result.

- [ ] Tests injected model/tool: correctable SQL, denied hard stop, no_data,
  ambiguous, unavailable source, malformed structured output, 3 candidates maximum.
- [ ] Chạy tests fail; implement LangChain provider và LangGraph conditional routing.
- [ ] Chạy tests pass, kiểm tra không đưa gold hoặc raw rows vào model.

## Task 3 — API, state trên schema gốc, worker

Files: backend/src/analytics_backend/{main,worker}.py;
database/{connection,repositories,run_state}.py; api/routes/; services/.
Consumes: SQLAnswer và agent task 2. Produces: /api/v1 API theo frontend;
run snapshot/event persisted, worker claim/heartbeat/fencing.

- [ ] Tests API schema/error/ownership và PostgreSQL integration cho concurrency,
  lease, cursor, cancel/resume và kiểm tra schema gốc không đổi. Chạy fail trước code.
- [ ] Implement transaction boundaries và safe serializers, Argon2 demo login,
  cursor pagination, persisted queue, SSE, result TTL, cancellation.
- [ ] Chạy tests pass; integration skip tường minh nếu DB không sẵn có.

## Task 4 — Frontend canonical SQLAnswer

Files: frontend/src/api/contracts.ts; components/analysis.tsx;
mocks/server.ts; features/root-cause/RootCausePage.tsx; liên quan tests/docs.
Consumes: SQLAnswer task 2 và Run envelope task 3.

- [ ] Viết test renderer/contract 6 status + preview list, chạy fail.
- [ ] Đổi answer -> answer_text, preview -> list; giữ metadata full result.
- [ ] Chạy npm run typecheck, npm test, npm run build.

## Task 5 — Eval, Docker, guide và verification

Files: evals/uc01/, tests/, docker/backend/Dockerfile, compose.yaml,
.env.example, docs/guide/BACKEND.md, docs/design/TRACE_SCHEMA.md,
docs/design/UC01_RECONCILIATION.md, README.md.

- [ ] Tests comparator: NULL/0, numeric tolerance, row order, duplicate rows.
- [ ] Copy 10/33/20 suites không đưa gold vào model; correction suite >=10 cases.
- [ ] Runner materialize gold từ DB và ghi snapshot/model/policy metadata.
- [ ] Docker API/worker profile và hướng dẫn PowerShell/local/Compose.
- [ ] Toàn bộ tests, compile/build, compose config; review độc lập cuối phiên.
- [ ] Ghi kết quả thật và giới hạn DB/model chưa chạy; không tuyên bố EX đạt nếu chưa eval.

## Progress / rulings

- Design approved; execution authorized. Chưa có implementation lúc bắt đầu.
- Không tạo worktree vì đang ở nhánh backend riêng, user yêu cầu làm repo hiện có;
  tránh thay checkout và làm mất tài liệu thiết kế chưa commit.
- Task 1: complete — contracts/config/schema/validator/executor/policy; unit và PostgreSQL tests pass.
- Task 2: complete — LangGraph/LangChain; correction/output repair/budget và HTTP provider stub pass.
- Task 3: complete — API/state/queue/SSE/cancel/clarification/lease trên schema gốc; integration tests pass.
- Task 4: complete — frontend contract/mock/render; 147 tests, typecheck và build pass.
- Task 5: complete — runner/suites, profile Docker, env và guide; Compose config pass.
  Live model/data benchmark và Docker runtime chưa chạy; giới hạn được ghi trong BACKEND_VERIFICATION.md.
- Verification cuối: 81 Python tests pass, 147 frontend tests pass. Review độc lập đã sửa
  identifier aggregate leakage, canonical function names và accumulated clarifications.
- Ruling: PostgreSQL fixture dùng bản native 18 vì Docker daemon không chạy. Không sửa
  image17 của repo và không coi kết quả này là Docker17 runtime verification.
- Ruling: trao quyền model chỉ được từ chối thêm qua permission_denied_reason trong
  SQLGenerationOutput nội bộ; không được cấp quyền hoặc bỏ qua validator. SQLAnswer công khai giữ contract UC1.
- Ruling theo yêu cầu mới của người dùng: xóa migration UC1 và CLI/service migrate;
  khôi phục ingestion về bản gốc. State UC1 dùng run_events.payload_safe (type nội bộ
  không phát SSE), output dùng results/messages, ghim phiên dùng audit_events.
  Test xác nhận cột/index không đổi sau thao tác backend và worker recovery vẫn pass.
