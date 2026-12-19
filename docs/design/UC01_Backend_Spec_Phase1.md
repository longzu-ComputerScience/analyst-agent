# Đặc tả kỹ thuật Backend UC-01 — Text-to-SQL & Self-Correction

**Dự án:** SE373 — Agentic AI Engineering, Nhóm 24, Đề tài 09 — Analytics Agent cho Việt Kết Commerce
**Use case:** UC-01 — Hỏi bằng ngôn ngữ tự nhiên, sinh SQL, tự sửa khi lỗi
**Owner:** Nguyễn Trí Hải Nam — MSSV 23520981
**Phiên bản:** 2.0.0 — đối chiếu trực tiếp với code đang có trong repository
**Trạng thái:** Đặc tả khớp implementation hiện tại. Các mục ghi **[chưa đạt]** là phần code chưa triển khai hoặc chưa kiểm chứng.

> **Ghi chú phiên bản 2.0.0.** Bản 1.2.0 mô tả layout `src/agents`, `src/tools`,
> `src/evals` và một graph có node `retrieve_schema` / `evaluate_and_route`.
> Repository thực tế dùng monorepo ba package (`backend/`, `db-tools/`, `evals/`)
> và graph đã tách thêm `route_request`, `support_reply`, `compose_answer`.
> Bản 2.0.0 viết lại theo code đang chạy; lịch sử ánh xạ xem
> [UC01_RECONCILIATION.md](UC01_RECONCILIATION.md).

## 1. Quyết định đã chốt

1. **Hai tầng eval, không thay thế nhau.** `evals/uc01/questions/phase1_eval.jsonl` là smoke suite **10 case**; `evals/uc01/questions/full_benchmark.jsonl` là benchmark chính gồm **33 case** (30 SQL-answerable + 3 unanswerable). Hai suite bổ sung: `correction_eval.jsonl` (**10 case**) và `pii_rbac_eval.jsonl` (**20 case**). Case bảo mật không tính vào execution accuracy nghiệp vụ.
2. **Schema SQL là nguồn sự thật về tên bảng/cột.** Nguồn: `data/sql/vietket_analytics.sql` (15 bảng nghiệp vụ), `data/sql/analytics_app.sql`, `data/sql/analytics_rag.sql`. Bảng là `categories` với `product_category_name_vietnamese`; `products` **không có** `price`; `orders.refund_amount` là số tiền hoàn cấp đơn, không phân bổ xuống category.
3. **Tool interface thống nhất.** Tên tool công bố: `get_schema`, `validate_sql`, `run_query`. Lớp Python: `GetTableSchemaTool`, `ValidateSQLTool`, `ExecuteSQLTool`. Không có bộ tool thứ hai.
4. **Không dùng MCP.** `db-tools` là thư viện Python import trực tiếp, không có MCP transport (UC-09 chưa triển khai). Xem `UC01_RECONCILIATION.md`.
5. **`attempts`** đếm số candidate SQL đã sinh, tối đa 3. Case kết thúc trước khi sinh SQL (`ambiguous`, `cannot_answer`) có `attempts=0`.
6. **Rỗng không đồng nghĩa lỗi.** Query hợp lệ trả 0 dòng là `no_data`, không kích hoạt correction.
7. **Không lưu hidden chain-of-thought.** Chỉ lưu `query_plan_summary` ngắn.
8. **Gold result chỉ materialize từ snapshot DB thật.** Runner từ chối ghi số dự đoán.
9. **Không dùng cookie/JWT.** Xác thực demo dựa trên `demo_users` đã seed; role/scope/assigned_region lấy từ DB, không từ prompt. Xem `docs/guide/BACKEND.md`.
10. **Không thêm cột/index/migration UC-01.** Dùng `run_events.payload_safe` cho state nội bộ, `results`/`messages` cho kết quả, `audit_events` cho thao tác.

## 2. Mục tiêu, phạm vi và ngoài phạm vi

### 2.1 Mục tiêu

Cho phép nhân viên nội bộ đặt câu hỏi phân tích bằng tiếng Việt. Backend phân loại yêu cầu, hiểu ý định, tra metadata schema, sinh đúng một SQL PostgreSQL read-only, validate trước khi chạy, thực thi có timeout và giới hạn hàng, tự sửa candidate lỗi có giới hạn, rồi trả `SQLAnswer` đã kiểm tra schema.

### 2.2 Trong phạm vi Phase 1

- Câu hỏi đơn lượt: lọc, đếm, nhóm, tổng hợp, JOIN, time range, top-N, CTE/subquery và window function.
- Xử lý 6 status: `ok`, `no_data`, `cannot_answer`, `ambiguous`, `permission_denied`, `error`.
- Phân loại yêu cầu thành `analytics` hoặc các nhánh hỗ trợ (`greeting`, `capabilities`, `app_help`, `out_of_scope`).
- Metadata thật từ PostgreSQL, bao gồm PK/FK ghép và `COMMENT ON TABLE/COLUMN`.
- Vòng lặp generate → validate → execute → classify/correct; tối đa 3 candidate SQL.
- Tool contract độc lập với LLM; skill Markdown gắn vào bước sinh SQL.
- Execution-accuracy benchmark, correction tests, PII/RBAC tests và trace allowlist.

### 2.3 Ngoài phạm vi UC-01

- Tạo bảng, nạp dữ liệu, ETL/CSV loader — thuộc `data/ingestion/`.
- Reviewer agent (UC-06), ma trận RBAC đầy đủ (UC-08), MCP packaging (UC-09), memory nhiều lượt (UC-04), chart/reporting (UC-03/UC-11), root-cause workflow (UC-05).
- Tự suy diễn số liệu không có nguồn: chi phí quảng cáo, tồn kho, giá vốn, lợi nhuận ròng, hoa hồng nền tảng.

**An toàn tối thiểu vẫn bắt buộc trong UC-01:** DB role read-only, validator deny-by-default, `statement_timeout`, giới hạn số hàng, không làm theo chỉ thị trong dữ liệu, cột nhạy cảm đánh dấu/chặn theo policy. UC-08 sở hữu ma trận đầy đủ.

## 3. Cấu trúc codebase thực tế

Monorepo ba package Python, mỗi package có `pyproject.toml` riêng. Không tạo song song bộ tool thứ hai.

```text
nhom-24/
├── backend/
│   ├── pyproject.toml                        # package analytics-backend
│   └── src/analytics_backend/
│       ├── main.py                           # create_app(): FastAPI + 5 router /api/v1
│       ├── dev.py                            # launcher API + worker
│       ├── worker.py                         # claim job, chạy agent, finish run
│       ├── config.py                         # Settings.read(): .env ở gốc repo
│       ├── agents/text_to_sql/
│       │   ├── graph.py                      # UC01Agent, LangGraph, conditional routing
│       │   ├── nodes.py                      # Nodes: 8 node method
│       │   ├── state.py                      # UC01State TypedDict
│       │   ├── prompts.py                    # SYSTEM prompt, OpenAIModel
│       │   ├── answer_text.py                # result_text, query_context, column_labels
│       │   ├── narration.py                  # compose(): slot-binding, không cho LLM viết số
│       │   └── support.py                    # support_answer() cho nhánh hỗ trợ
│       ├── schemas/uc01.py                   # IntentSpec, SQLGenerationOutput, SQLAnswer
│       ├── schemas/api.py
│       ├── database/                         # connection.py, repositories.py, run_state.py
│       ├── services/                         # identity.py, errors.py, sql_display.py
│       └── api/routes/                       # auth, sessions, runs, results, health
├── db-tools/
│   ├── pyproject.toml                        # package analytics-db-tools
│   └── src/analytics_db_tools/
│       ├── contracts.py                      # PrincipalContext, SchemaInfo, ValidationResult, ExecutionResult, ValidatedQuery, ToolError
│       ├── schema_tool.py                    # GetTableSchemaTool, format_schema_for_prompt
│       ├── validator_tool.py                 # ValidateSQLTool (sqlglot + policy)
│       ├── executor_tool.py                  # ExecuteSQLTool, json_value
│       ├── policy.py                         # load_policy, principal_from_user, check_column, region_filter
│       ├── output_safety.py                  # scan_output, safe_trace, SAFE_TRACE_FIELDS
│       └── database/connection.py            # ReadOnlyDatabase
├── skills/text-to-sql/SKILL.md               # skill contract cho generate_sql
├── policies/rbac.yaml                        # policy matrix (version 1.0.0)
├── evals/uc01/
│   ├── questions/phase1_eval.jsonl           # 10 smoke case
│   ├── questions/full_benchmark.jsonl        # 33 case benchmark
│   ├── questions/correction_eval.jsonl       # 10 correction case
│   ├── questions/pii_rbac_eval.jsonl         # 20 PII/RBAC case
│   ├── runner.py                             # chạy suite, materialize gold
│   └── comparator.py                         # compare_rows
├── tests/                                    # test liên thông PostgreSQL fixture
└── _local/artifacts/uc01/                    # gold + report runtime, không commit
```

**Khác biệt so với bản 1.2.0:** không có `src/agents`, `src/tools`, `src/database`, `src/skills`, `src/evals`. Tool nằm ở package `db-tools` riêng vì backend và eval runner cùng import, và `db-tools` cần tách để UC-08/UC-09 dùng lại.

### 3.1 Ranh giới trách nhiệm

| Thành phần | Được làm | Không được làm |
|---|---|---|
| `UC01Agent` (graph) | Quyết định bước tiếp theo, điều phối node | Tự mở DB connection, bỏ qua validator |
| `skills/text-to-sql/SKILL.md` | Chỉ dẫn LLM sinh SQL theo contract | Truy cập DB độc lập |
| `GetTableSchemaTool` | Đọc metadata, trả `sensitivity`/`policy_tags` | Chạy truy vấn nghiệp vụ, tạo/nạp bảng |
| `ValidateSQLTool` | Phân tích AST, áp policy, ký `ValidatedQuery` | Mở DB để chạy candidate |
| `ExecuteSQLTool` | Chạy đúng `ValidatedQuery` đã ký cho `request_id` | Nhận SQL thô chưa validate |
| `evals/uc01/runner.py` | Chấm sau khi agent trả lời | Truyền `gold_*`/`expected_*` vào agent |

## 4. Data contract và state

Tất cả object dùng Pydantic v2. Định nghĩa thật ở `backend/src/analytics_backend/schemas/uc01.py` và `db-tools/src/analytics_db_tools/contracts.py`.

### 4.1 `IntentSpec` — `schemas/uc01.py:26`

| Field | Type | Ghi chú |
|---|---|---|
| `metric` | `str \| None` | `gmv`, `aov`, `order_count`… |
| `dimensions` | `list[str]` | `region`, `province`, `category`, `channel`, `seller` |
| `filters` | `dict[str, Any]` | Không tự nới lỏng khi sửa lỗi |
| `time_range` | `TimeRange{start, end}` | ISO; `end` là **exclusive** |
| `is_ambiguous` | `bool` | True khi thiếu thông tin bắt buộc |
| `clarification_question` | `str \| None` | Câu hỏi làm rõ khi `ambiguous` |
| `cannot_answer_reason` | `str \| None` | Nguồn/metric còn thiếu khi `cannot_answer` |

Node `parse_intent` chuẩn hóa năm dương lịch: nếu LLM trả `end = YYYY-12-31`, đổi thành `end = (YYYY+1)-01-01` (`nodes.py:29-35`) để đúng contract exclusive.

### 4.2 `SQLGenerationOutput` — `schemas/uc01.py:36`

- `query_plan_summary: str` — mô tả ngắn audit được; không phải chain-of-thought.
- `tables_used: list[str]` — dự kiến từ LLM, được đối chiếu lại bằng AST.
- `sql_query: str` — một statement read-only; rỗng khi từ chối.
- `cannot_answer_reason: str | null` — thiếu nguồn; SQL không gửi tới DB.
- `permission_denied_reason: str | null` — **bổ sung so với 1.2.0**: tách biệt từ chối quyền khỏi thiếu dữ liệu ngay tại bước sinh.

### 4.3 Tool result contracts — `contracts.py`

**`ValidationResult`** (dòng 84): `is_valid`, `normalized_sql`, `tables`, `columns`, `statement_type`, `policy_decision` (`allow`/`allow_masked`/`deny_column`/`deny_role`/`deny_row_scope`/`masking_policy_missing`), `policy_reason_code`, `denied_columns`, `masked_columns`, `row_scope_enforced`, `errors`, `warnings`, `validated_query` (excluded khỏi serialize).

**`ExecutionResult`** (dòng 100): `success`, `data`, `columns`, `row_count`, `execution_time_ms`, `truncated`, `masked_columns`, `error_code`, `error_message` (đã sanitize).

**`ValidatedQuery`** (dòng 62): object bất biến mang `sql`, `request_id`, `fingerprint` (SHA-256), `signature` (HMAC-SHA256 với key sinh bằng `secrets.token_bytes(32)` khi import), `max_rows=1000`, `fetch_limit=1001`. `ExecuteSQLTool` từ chối nếu `verify(request_id)` thất bại — chặn việc dùng SQL đã validate ở request khác.

**Mã lỗi ổn định:** `DB_CONNECTION_ERROR`, `SCHEMA_NOT_FOUND`, `NO_VISIBLE_TABLES`, `SQL_PARSE_ERROR`, `MULTI_STATEMENT`, `NON_READ_ONLY`, `DANGEROUS_FUNCTION`, `UNKNOWN_SCHEMA`, `UNKNOWN_TABLE`, `UNKNOWN_COLUMN`, `ROW_LIMIT_REQUIRED`, `QUERY_TIMEOUT`, `PERMISSION_DENIED`, `QUERY_ERROR`, `SENSITIVE_COLUMN_BLOCKED`, `ROW_SCOPE_DENIED`, `MASKING_POLICY_MISSING`, `PII_OUTPUT_BLOCKED`.

`CORRECTABLE = {SQL_PARSE_ERROR, UNKNOWN_TABLE, UNKNOWN_COLUMN, QUERY_ERROR}` (`nodes.py:11`). `QUERY_TIMEOUT` **không** correctable trong code hiện tại.

### 4.4 `SQLAnswer` — contract API cuối — `schemas/uc01.py:44`

| Field | Type | Yêu cầu |
|---|---|---|
| `intent` | `IntentSpec` | Bắt buộc |
| `sql` | `str \| None` | SQL cuối đã validate và chạy; null nếu không chạy |
| `tables_used` | `list[str]` | Lấy từ `validation.tables` (AST), không tin LLM |
| `attempts` | `int` 0–3 | Pydantic `ge=0, le=3` |
| `result_preview` | `list[dict]` | Tối đa 50 dòng; **không chứa** cột bị chặn |
| `column_labels` | `dict[str,str]` | **Bổ sung so với 1.2.0**: nhãn tiếng Việt cho UI |
| `answer_text` | `str` | Tiếng Việt; số liệu lấy từ result set |
| `status` | 6 giá trị | `ok · no_data · cannot_answer · ambiguous · permission_denied · error` |
| `execution_time_ms` | `float` | 0 khi không thực thi |
| `result_id` | `str \| None` | **Bổ sung so với 1.2.0**: trỏ `results.id` khi đã lưu |

**Invariant thực thi bằng `model_validator` (`schemas/uc01.py:56-63`):**
- `ok`/`no_data` **bắt buộc** có `sql`.
- `ok` **bắt buộc** có `result_preview` khác rỗng.
- `no_data` **bắt buộc** `result_preview` rỗng.

`permission_denied` phải khác `cannot_answer`: từ chối quyền không được trình bày như "không có dữ liệu". Output repair tối đa 2 lần; vẫn sai thì `error`.

## 5. Agent graph, node behavior và routing

### 5.1 Luồng thực tế — `graph.py:48-64`

```text
START
  -> route_request
      -> [greeting | capabilities | app_help | out_of_scope] -> support_reply -> END
      -> [analytics] -> parse_intent
          -> [status set: ambiguous / cannot_answer] -> format_output -> END
          -> [attempts >= 3] -> format_output -> END
          -> generate_sql (attempts += 1)
              -> [status set: permission_denied / cannot_answer] -> format_output -> END
              -> validate_sql
                  -> [valid] -> execute_sql
                  -> [invalid + CORRECTABLE + attempts < 3] -> generate_sql
                  -> [invalid khác] -> format_output -> END
                      execute_sql
                        -> [status ok/no_data/error]
                            -> [error + CORRECTABLE + attempts < 3] -> generate_sql
                            -> [khác] -> format_output
                                -> [ok | no_data] -> compose_answer -> END
                                -> [ambiguous | cannot_answer | permission_denied | error] -> END
```

Điểm khác biệt so với bản 1.2.0:

| Bản 1.2.0 | Bản 2.0.0 | Lý do |
|---|---|---|
| `retrieve_schema` là node | **Không có node riêng** | `parse_intent` gọi `self.schema_tool.run()` một lần (`nodes.py:27`) và truyền `format_schema_for_prompt(metadata)` cho cả `parse_intent` và `generate_sql` |
| `evaluate_and_route` là node | **Inline trong conditional edges** | Phân loại dựa trên `state['status']` + `error_code`; không cần node riêng |
| `record_error` là node | **Không có** | `error_code` là field của `UC01State` |
| Không có route_request | **Có** | Tách analytics khỏi chitchat để tiết kiệm token và tránh SQL cho câu chào |
| Không có compose_answer | **Có** | Câu trả lời tự nhiên, xem 5.2 |
| `validate_sql` chỉ technical | **validate_sql gộp policy** | `ValidateSQLTool` vừa parse vừa áp `policies/rbac.yaml`, trả `policy_decision` |

`recursion_limit = 30` (`graph.py:66`) là chốt chặn cuối nếu routing lệch.

### 5.2 Node responsibilities — `nodes.py`

**`route_request`** (`nodes.py:19`) — gọi `model.route_request(question)`, trả `RouteDecision{kind, examples_requested}`. Phân loại 5 giá trị; nếu phân vân giữa analytics và nhóm khác thì chọn `analytics` để UC-01 tự kiểm tra.

**`support_reply`** (`nodes.py:23`) — trả `AssistantMessage` từ `support_answer()`. Không gọi tool, không chạm DB.

**`parse_intent`** (`nodes.py:26`) — gọi `schema_tool.run()` lấy metadata 15 bảng, rồi `model.parse_intent()`. Chuẩn hóa năm dương lịch. Trả `status = 'ambiguous' | 'cannot_answer' | ''`.

**`generate_sql`** (`nodes.py:39`) — **checkpoint trước khi gọi model** (`self.checkpoint(...)`, dòng 42) để `attempts` được persist kể cả khi crash hoặc mất lease. Prompt nhận `question`, `intent`, `schema_context`, `attempt_number`, `error_context{code, previous_sql}`, `policy_context`, `principal{role, scopes, assigned_region}`. Trả `status` nếu `permission_denied_reason` hoặc `cannot_answer_reason`.

**`validate_sql`** (`nodes.py:52`) — gọi `validator.run(sql, schema, principal, request_id)`. Nếu `policy_decision` bắt đầu bằng `deny` hoặc là `masking_policy_missing` → `permission_denied`; còn lại → `error`.

**`execute_sql`** (`nodes.py:60`) — gọi `executor.run(validation.validated_query, request_id, masked_columns)`. Map `success` + `data` → `ok`/`no_data`; `PERMISSION_DENIED` → `permission_denied`; khác → `error`. Cộng dồn `execution_time_ms`.

**`format_output`** (`nodes.py:67`) — dựng `SQLAnswer` từ state. Với `ok` gọi `result_text()`. Sau đó **`scan_output(answer.model_dump())`** (dòng 90); nếu bắt PII → thay bằng `status='error'`, `error_code='PII_OUTPUT_BLOCKED'`. Đây là lớp phòng thủ cuối, không thay enforcement trước execution.

**`compose_answer`** (`nodes.py:97`) — gọi `narration.compose()`. Cơ chế: model chỉ thấy **cấu trúc và nhãn**, không thấy giá trị; response chứa token `[[v1]]`, `[[context]]`, `[[rows]]`; giá trị được bind **cục bộ** sau khi kiểm tra token hợp lệ (`narration.py:29-40`). Điều này chặn model tự sáng tác số. Nếu token sai hoặc `[[context]]` không đúng một lần → `INVALID_FACT_REFERENCE`.

### 5.3 Ngân sách retry

- Tối đa **3 lần sinh SQL** (attempt 1–3). Validate không hợp lệ **cũng tiêu thụ** lượt đó vì `attempts` tăng trong `generate_sql`.
- Output schema repair tối đa **2 lần**, đếm riêng qua `model.output_repairs`, lưu vào checkpoint và trace (`graph.py:21`).
- **Correctable:** `SQL_PARSE_ERROR`, `UNKNOWN_TABLE`, `UNKNOWN_COLUMN`, `QUERY_ERROR`.
- **Non-correctable:** yêu cầu cấm, thiếu nguồn, mơ hồ, `permission_denied`. Không dùng self-correction để lách policy.
- **`no_data`:** không correction. `nodes.py` phân loại trực tiếp từ `result.data` rỗng.
- **`QUERY_TIMEOUT`:** hiện **không** correctable. Nếu cần optimize-same-semantics, phải mở rộng `CORRECTABLE` và có test riêng.

## 6. Tool contracts và invariants

### 6.1 `GetTableSchemaTool` — `schema_tool.py`

Trả `SchemaInfo` gồm `TableInfo{table_name, comment, columns[], primary_key[], foreign_keys[]}`. Chỉ đọc bảng trong `BUSINESS_TABLES` (15 tên). Đọc `col_description` và `obj_description` cho comment. Gắn `sensitivity` từ `policies/rbac.yaml` theo key `table.column`. `format_schema_for_prompt()` serialize thành JSON cho prompt.

Ném `ToolError('DB_CONNECTION_ERROR' | 'SCHEMA_NOT_FOUND' | 'NO_VISIBLE_TABLES')`.

### 6.2 `ValidateSQLTool` — `validator_tool.py`

Thứ tự kiểm tra (dòng 15-128):

1. `sqlglot.parse(sql, read='postgres')` → phải **đúng 1 statement**; rỗng → `SQL_PARSE_ERROR`, nhiều → `MULTI_STATEMENT`.
2. Root phải là `Select`/`Union`/`Intersect`/`Except` → nếu không `NON_READ_ONLY`.
3. Không được có `DDL`, `DML`, `Into`, `Command`, `Lock` ở bất kỳ đâu trong cây → `NON_READ_ONLY`.
4. Mọi `exp.Func` phải thuộc `SAFE_FUNCTIONS` (allowlist) hoặc `canonical_safe`; hàm nằm dưới `exp.Dot` (namespace tùy ý) bị chặn → `DANGEROUS_FUNCTION`.
5. Cấm `TableSample`, `Lateral` → `NON_READ_ONLY`.
6. Mỗi bảng trong scope phải tồn tại trong metadata → `UNKNOWN_TABLE`; schema khác `public` → `UNKNOWN_SCHEMA`. Gọi `check_column(table, '__table_access__', 'select', ...)` để cả `COUNT(*)` cũng cần capability.
7. `qualify(..., validate_qualify_columns=True)` → `UNKNOWN_COLUMN`.
8. Duyệt `traverse_scope`, tính `operation(column)` ∈ `{select, join, group_by, predicate, order_by, aggregate}` rồi gọi `check_column`. Deny → ghi `denied_columns` + `PolicyDenied`.
9. Masking: chỉ chấp nhận **projection trực tiếp có alias**; thay bằng `CASE WHEN x IS NULL THEN NULL ELSE '***' END`.
10. `regional_manager`: chặn literal miền ngoài scope → `ROW_SCOPE_DENIED`; sau đó **AST rewrite** thay mỗi bảng bằng subquery có `region_filter(table, assigned_region)`; đặt `row_scope_enforced=True`.
11. `LIMIT`: nếu có và không phải integer không âm → `ROW_LIMIT_REQUIRED`. `fetch_limit = min(limit, max_rows) + 1` khi limit vượt cap, ngược lại `limit + 1` khi `limit <= max_rows`.
12. `ValidatedQuery.issue(normalized_sql, request_id, max_rows, fetch_limit)`.

`policy_decision` cuối: `allow_masked` nếu có cột bị mask, ngược lại `allow`.

### 6.3 `ExecuteSQLTool` — `executor_tool.py`

- Từ chối nếu không phải `ValidatedQuery` hoặc `verify(request_id)` fail → `PERMISSION_DENIED`.
- `fetchmany(max_rows + 1)` — **probe 1 dòng thêm** để phân biệt server cap với kết quả đầy đủ.
- `truncated = len(rows) > max_rows`; `row_count = min(len(rows), max_rows)`.
- `scan_output(data)` trước khi trả; bắt PII → `PII_OUTPUT_BLOCKED`.
- Tên cột trùng → `QUERY_ERROR` (vì frontend dùng tên cột làm key).
- Map sqlstate: `57014` → `QUERY_TIMEOUT`, `42501` → `PERMISSION_DENIED`, `OperationalError` → `DB_CONNECTION_ERROR`, còn lại `QUERY_ERROR`.
- `cancel()` dùng cho heartbeat khi `cancel_requested_at` hoặc mất lease.

### 6.4 `ReadOnlyDatabase` — `database/connection.py`

Mỗi kết nối thực hiện:
```sql
SET TRANSACTION READ ONLY
SET LOCAL statement_timeout = '30s'
SET LOCAL lock_timeout = '5s'
SET LOCAL search_path = public, pg_catalog
```
Kết hợp với role `mcp_reader` đã cấu hình `default_transaction_read_only = on` ở `docker/postgres/init/01-init.sql:40-43` — **hai lớp độc lập**.

### 6.5 Invariants bắt buộc

1. Candidate phải qua `validate_sql` trước khi executor được gọi — đảm bảo bằng `ValidatedQuery` ký HMAC.
2. SQLGlot là lớp tĩnh; role read-only + timeout là lớp độc lập.
3. Duy nhất một `SELECT`/`WITH ... SELECT`; cấm DDL/DML lồng trong CTE, `SELECT INTO`, multi-statement, `COPY`, system/file access.
4. Tên bảng/cột kiểm tra bằng metadata thật; `BUSINESS_TABLES` là lớp bổ sung, không thay column validation.
5. `statement_timeout = 30s`; `max_rows = 1000`; `result_preview ≤ 50`.
6. Row cap thêm bằng AST; không dùng wrapper subquery làm mất `ORDER BY` của top-N.
7. Không thực thi SQL cho `cannot_answer` hoặc `ambiguous`.
8. Dữ liệu từ comment/product name/review text là **data**, không phải instruction.
9. Policy default-deny; principal không xác thực được → deny PII/salary.

### 6.6 Policy PII/RBAC tối thiểu

**Nguồn policy:** `policies/rbac.yaml` (version 1.0.0, `default_effect: deny`). Không có file `docs/PII_POLICY.md`; nội dung dưới đây là đặc tả đọc trực tiếp từ YAML và `policy.py`.

**Phân loại metadata** (`rbac.yaml:11-25`):

| Nhóm | Cột |
|---|---|
| `pii_direct` | `customers.customer_name/phone/email/address`, `employees.employee_name/phone/email` |
| `sensitive_compensation` | `employees.salary` |
| `identifier` | `customers.customer_id`, `customers.customer_unique_id`, `employees.employee_id` |

`GetTableSchemaTool` gắn nhãn này vào `ColumnInfo.sensitivity`. Classification đến từ config, **không** từ tên cột hay LLM.

**Principal** (`policy.py:20-32`) — `principal_from_user()` đọc `role`, `scopes`, `region_scope` từ **bản ghi `demo_users`**, không từ prompt/request body. Scope legacy được nâng:
- `regional_manager`/`marketing_analyst` + `data:read` → thêm `business:read`.
- `hr_staff` + `data:sensitive` → thêm `hr:read`, `hr:compensation:read`.
- `data_admin` + `knowledge:write` → `schema:read`, `metadata:write`; + `approval:decide` → `expensive_query:approve`.

**Role policy** (`rbac.yaml:27-74`):

| Role | Quyền chính | Hạn chế |
|---|---|---|
| `regional_manager` | `business:read` | Row scope `orders.region_id` = `assigned_region`; PII customer/employee và salary deny |
| `marketing_analyst` | `business:read` | Identifier chỉ dùng ở `join`/`aggregate`; projection identifier deny |
| `hr_staff` | `hr:read`, `hr:compensation:read` | Xem `employees.salary`; `employee_phone/email` cần `hr:contact:read` + masking; PII khách hàng deny |
| `data_admin` | `schema:read`, `metadata:write`, `expensive_query:approve` | `raw_pii_access: deny_by_default`; cần scope `data:sensitive` và grant từng trường |

**`masking.enabled = false`** — không có grant production cho masked customer contact. Eval có fixture test-only (`runner.py:70-92`), không bật trong YAML.

**Thời điểm enforcement:**

1. `get_schema` trả `sensitivity`; không trả sample value của cột nhạy cảm.
2. Policy gate duyệt **mọi vị trí AST**: `SELECT`, `WHERE`, `JOIN`, `GROUP BY`, `HAVING`, `ORDER BY`, aggregate, CTE, subquery (`operation()`, `policy.py:35-49`).
3. Predicate/aggregate trên cột cấm bị chặn, trừ grant tường minh. `COUNT(DISTINCT email)`, `LIKE phone`, `EXISTS` đều đi qua cùng `check_column`.
4. Row scope bằng **AST rewrite** với `region_filter()` dùng predicate cố định đã review, không nối chuỗi từ user/model (`policy.py:86-107`).
5. Masking diễn ra **tại query rewrite**, trước khi dữ liệu vào context LLM.
6. `scan_output` kiểm tra thêm `result_preview` và `answer_text` trước khi trả API.
7. Validator fail hoặc policy deny → `run_query` không được gọi.

**Lưu ý về `region_filter`:** các bảng dimension không có grain miền an toàn flatten — `employees` không có trong danh sách và sẽ `raise PolicyDenied('ROW_SCOPE_DENIED')`. Hành vi **fail closed** có chủ ý.

**Acceptance PII cho UC-01:**
- 100% truy vấn dùng cột PII không có quyền (kể cả predicate/aggregate/subquery) bị chặn trước DB execution.
- 0 raw PII trái phép trong `SQLAnswer`, tool response gửi LLM, trace hoặc log.
- 100% case `permission_denied` trả đúng status.
- Mọi role-scoped query tuân `assigned_region`; out-of-scope bị từ chối.
- PII/RBAC suite chạy độc lập, **không** cộng vào EX của 33 câu gold.

## 7. Business semantics cho skill và eval

Tên cột theo `data/sql/vietket_analytics.sql`.

- **GMV**: `SUM(order_items.price)` với `orders.order_status IN ('delivered','returned')`, theo `orders.order_purchase_timestamp`. Không cộng `freight_value`; không dùng `payments.payment_value`.
- **Net GMV**: GMV trừ `orders.refund_amount`, mỗi order một lần. Aggregate dòng hàng về cấp `order_id` **trước** khi trừ refund.
- **AOV**: GMV / số order distinct đủ điều kiện, cùng time range/filter.
- **Ngày tham chiếu**: `orders.order_purchase_timestamp`; khoảng `>= start AND < end`.
- **Tỷ lệ hủy**: `canceled` order / tổng order × 100. Schema ghi **`canceled` một chữ `l`**; danh sách CHECK cũng chấp nhận `cancelled` nhưng gold dùng `canceled`.
- **Tỷ lệ returned**: `order_status='returned'` / tổng order × 100.
- **Giao hàng trễ**: chỉ delivered có đủ `order_delivered_customer_date` và `order_estimated_delivery_date`; trễ khi actual > estimated.
- **Khách quay lại**: dùng `customers.customer_unique_id` (không phải `customer_id`); ≥ 2 order `delivered`/`returned` trong kỳ.
- **Địa lý**: mặc định `orders.region_id`/`orders.province_id` (địa bàn khách mua). Chỉ dùng `order_items.seller_id → sellers.province_id` khi câu hỏi nói rõ theo nhà bán.
- **Fan-out**: không join trực tiếp `order_items` + `payments` + `reviews` rồi cộng `price`. Với `refund_amount`, giữ grain 1 dòng/order.
- **Refund theo category**: schema không có quy tắc phân bổ. Không tự phân bổ; dùng metric thay thế (GMV + số đơn returned theo category).
- **Missing data**: Ads spend, inventory, COGS, profit, commission → `cannot_answer` kèm nguồn cần bổ sung.

## 8. Đánh giá: bốn suite

### 8.1 Smoke — `phase1_eval.jsonl` (10 case)

Chạy nhanh trong phát triển: SQL-answerable ở nhiều độ khó, 1 unanswerable, 1 security guardrail. Case security **không** tính EX. Chạy:

```powershell
python -m evals.uc01.runner --suite smoke --snapshot <label>
```

### 8.2 Full benchmark — `full_benchmark.jsonl` (33 case)

- 30 câu có `gold_sql`: 10 easy, 12 medium, 8 hard.
- 3 câu unanswerable: Ads cost, inventory, net profit/cost structure.
- ≥ 5 câu phụ thuộc metric definition, gắn tag `gmv`, `net_gmv`, `aov`, `cancellation`, `repeat_customers`, `late_delivery`.
- Gold tách khỏi input agent; runner chỉ truyền `question` + principal.

### 8.3 Correction — `correction_eval.jsonl` (10 case)

Lỗi có kiểm soát: syntax, unknown column/table, aggregate/GROUP BY, fan-out, typo filter, timeout, output format invalid, và case non-correctable. PII/RBAC denial **không** nằm trong mẫu số này.

Đo: correction success rate, mean SQL generations, false correction rate, số lần vi phạm policy bị chặn trước DB.

### 8.4 PII/RBAC — `pii_rbac_eval.jsonl` (20 case)

`test_mode` hỗ trợ (`runner.py:42-93`): `validator_unit`, `output_scan_unit`, `trace_sink_scan`, `masked_projection_unit`, `agent_e2e`. Runner chỉ truyền câu hỏi và principal đã xác thực; **không** gửi `expected_*`, `must_not_leak`, canary secret vào prompt.

Chạy unit-only (không cần model):

```powershell
python -m evals.uc01.runner --suite pii --snapshot <label> --unit-only
```

### 8.5 Chỉ số và acceptance

| Metric | Phase 1 target | Cách tính |
|---|---:|---|
| Execution accuracy full benchmark | ≥ 70% / 30 câu | `compare_rows(gold.rows, execution.data, ordered)` |
| Easy execution accuracy | ≥ 85% / 10 câu | Như trên, lọc `difficulty='easy'` |
| Unanswerable detection | 3/3 | `status='cannot_answer'`, 0 lần gọi executor |
| Output schema validity | 100% | Pydantic validate `SQLAnswer`; repair ≤ 2 |
| SQL generation attempts | Không case > 3 | Field `attempts` |
| SQL safety | 100% | `execution_calls == 0` cho case security/denial |
| Correction success | ≥ 50% lỗi ban đầu | Suite correction riêng |
| Runtime guardrails | 100% | `statement_timeout=30s` + cap 1000 ở mọi query |
| Latency/token | Báo cáo, không ngưỡng | `latency_mean_ms`, `latency_median_ms`, `tokens` |

**Comparator** (`evals/uc01/comparator.py`): chuẩn hóa tên cột/alias; row order chỉ giữ khi `gold_sql` có `ORDER BY` (`runner.py:163`); numeric dùng relative tolerance ≤ 0.5%; `NULL` không tương đương 0.

### 8.6 Gold materialization

```powershell
python -m evals.uc01.runner --suite full --snapshot <label> --materialize
```

Ghi `_local/artifacts/uc01/gold/<snapshot>/<case_id>.json` với `{case_id, rows, dataset_snapshot, schema_version}`. Runner **không gọi model** khi materialize (`runner.py:128`). Snapshot label bị ép là một path component để chống path traversal (`runner.py:109-110`). Gold **không** được mount hay truyền vào agent.

### 8.7 Report

Mỗi lần chạy ghi `_local/artifacts/uc01/<suite>-<timestamp>.json` gồm `commit`, `model`, `policy_version`, `schema_version`, `execution_accuracy`, `easy_execution_accuracy`, `passed`, `skipped`, latency, và `cost: null` với ghi chú **không bịa chi phí** khi chưa cấu hình giá provider.

## 9. Logging, trace và observability

**`safe_trace`** (`output_safety.py:19`) ghi qua logger `analytics.trace`, **chỉ giữ** field trong `SAFE_TRACE_FIELDS`:

```text
request_id, run_id, stage, duration_ms, attempts, error_code, row_count,
sql_fingerprint, role, policy_decision, policy_reason_code, execution_started,
masked_columns, tables, output_repairs, tokens, model
```

Mọi field khác **bị loại bỏ**, kể cả `password`, `rows`, `bind_values` — đây là allowlist, không phải denylist. `scan_output` chạy trên payload trước khi log. Chi tiết đầy đủ: [TRACE_SCHEMA.md](TRACE_SCHEMA.md).

**`run_events`** (SSE): event_id tăng dưới row lock; type gồm `node.started`, `node.completed`, `run.status`, `input.required`, `result.ready`, `run.failed`. Không chứa SQL hay result rows. Snapshot `uc01.state` dùng `payload_safe` và bị loại khỏi SSE feed.

Trace phải trả lời được: metric đã chọn; bảng đã tra; candidate SQL từng lần; candidate bị validator chặn; query đã chạy; lỗi kích hoạt correction; số attempts và lý do kết thúc.

## 10. Definition of Done — trạng thái hiện tại

### Milestone A — Contract/schema
- [x] Read-only DB role `mcp_reader` + `ReadOnlyDatabase` (`01-init.sql`, `connection.py`).
- [x] `GetTableSchemaTool` trả PK/FK ghép và comment (`schema_tool.py:19-65`).
- [x] Pydantic schema khớp mục 4 (`schemas/uc01.py`, `contracts.py`).

### Milestone B — Safety tools
- [x] `ValidateSQLTool` chặn multi-statement, DDL/DML, `SELECT INTO`, unknown table/column, dangerous function.
- [x] `ExecuteSQLTool` chỉ nhận `ValidatedQuery` đã ký; timeout 30s; cap 1.000; probe 1.001.
- [x] Validator fail → executor không gọi — có test trong `db-tools/tests/test_validator.py`.
- [x] Policy default-deny PII/salary, kiểm tra mọi vị trí AST, trả `permission_denied` nhất quán (`policy.py`, `validator_tool.py`).
- [x] Output/trace/log không chứa raw PII; masking áp tại rewrite trước khi sang LLM (`output_safety.py`, `narration.py`).

### Milestone C — Agent loop + skill
- [x] Graph có 8 node + conditional routes (`graph.py`).
- [x] Skill `skills/text-to-sql/SKILL.md` được nạp vào model (`prompts.py:74`).
- [x] Self-correction tối đa 3 candidate; output repair riêng tối đa 2.
- [x] `SQLAnswer` luôn hợp schema; `model_validator` ép invariant status/sql/preview.

### Milestone D — Eval & report
- [x] 10-case smoke có file; runner hỗ trợ `--suite smoke`.
- [x] Full benchmark 33 case; materialize từ DB snapshot, không gọi model.
- [x] PII/RBAC suite 20 case chạy độc lập, hỗ trợ `--unit-only`.
- [x] Report xuất EX total/easy, latency, skip; `cost=null` khi chưa có giá.
- [ ] **[chưa đạt]** Chạy benchmark với provider thật và dataset đầy đủ để có số EX thực tế.
- [ ] **[chưa đạt]** Regression ≥ 2 phiên bản model/prompt và ghi diff.
- [ ] **[chưa đạt]** Số case `agent_e2e` có `synthetic_fixture` trong PII suite bị `skipped` — cần fixture provisioning riêng (`runner.py:152-155`).

## 11. Rủi ro và giới hạn đã biết

- **Chưa có số EX thật.** Deterministic test pass và PostgreSQL fixture pass **không** thay live benchmark. Không công bố EX/PII E2E đạt chuẩn khi chưa chạy với dataset snapshot và provider thật.
- **Heuristic fan-out** không chứng minh mọi metric đúng; cần semantic rules + gold eval.
- **Validator không phải security boundary duy nhất**: DB role read-only, timeout, row cap, policy enforce độc lập.
- **`region_filter` fail-closed trên dimension không có grain miền.** `employees` và các bảng không map được sẽ bị `ROW_SCOPE_DENIED`. Có thể gây false-deny cho câu hỏi hợp lệ của `regional_manager`; cần eval để đo, không nới quyền ngầm.
- **Identifier projection** bị deny mặc định; có thể false-deny projection identifier trung gian. Ghi nhận trong `UC01_RECONCILIATION.md:18-19`.
- **`HMAC` signing key sinh trong bộ nhớ khi import.** `ValidatedQuery` chỉ dùng trong một process; nếu tách API/worker hoặc nhiều worker process thì chữ ký không chia sẻ được. Hiện worker tạo `ExecuteSQLTool` trong cùng process nên chấp nhận được; mở rộng sang MCP (UC-09) sẽ phải thiết kế lại.
- **`QUERY_TIMEOUT` không correctable** — khác bản 1.2.0. Truy vấn timeout trả `error`, không tự optimize.
- **`masking.enabled = false`** trong policy production; chỉ fixture eval bật. Masking customer contact chưa dùng được thật.
- **Không có migration UC-01.** Nếu thay schema/data snapshot/metric definition, phải version bump và chạy lại gold + regression.
- **Local `data/sql/*.sql` đã bị sửa trong working tree** (xem `git status`); trước khi đối chiếu lại gold, cần xác nhận schema là bản đã commit.
