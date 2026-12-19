# UC-09 — MCP server độc lập cho Database Tools

- Mảng chính · Database Tools / MCP
- Phụ trách · Nguyễn Trí Hải Nam
- Giai đoạn · Phase 2 · P2-05
- Trạng thái · Đề xuất thiết kế để nhóm review
- Hợp đồng interface · [`UC09_MCP_INTERFACE.md`](UC09_MCP_INTERFACE.md)

## Tóm tắt thiết kế

| Bước | Thiết kế tóm tắt | Ví dụ dễ hình dung |
|---|---|---|
| **1. Khởi chạy MCP server riêng** | Đóng gói `db-tools` thành server độc lập, chạy bằng `stdio` hoặc Streamable HTTP trên `127.0.0.1`. | MCP Inspector hoặc một client riêng kết nối server mà không cần chạy LangGraph. |
| **2. Công bố database tools** | Server cung cấp đúng 5 tool và 2 resource, giữ tên và schema đã chốt trong hợp đồng interface. | Client khám phá `list_tables`, sau đó gọi `describe_table` để biết cột của `orders`. |
| **3. Xác định danh tính và quyền** | Server nạp principal từ `analytics_app.demo_users`; client không tự gửi role, scope hoặc region trong tool input. | Token HTTP chỉ ánh xạ tới demo user được cấu hình ở server. |
| **4. Bảo vệ truy vấn** | Kiểm tra scope trước khi kết nối DB nghiệp vụ; `run_query` tự validate SQL, thực thi read-only, giới hạn dòng và áp dụng policy. | Client gửi `DELETE` hoặc truy vấn vượt quyền sẽ bị từ chối, kể cả khi không qua agent. |
| **5. Audit mọi lời gọi** | Server thử ghi audit cho mỗi tool/resource call; nếu ghi thất bại, trả `AUDIT_UNAVAILABLE` và không trả dữ liệu nghiệp vụ. | Audit lưu fingerprint SQL thay vì lưu câu SQL hoặc dữ liệu trả về. |
| **6. Kiểm chứng client độc lập** | Dùng MCP client riêng khám phá và gọi server qua từng transport. Phase 2 chưa đổi wiring của LangGraph; adapter thuộc Phase 3. | Chạy riêng một ca stdio và một ca Streamable HTTP. |

UC-09 đưa lớp truy cập dữ liệu ra sau ranh giới MCP để các client gọi Database Tools theo một giao thức chuẩn. Server tái sử dụng validator, policy, executor và schema tool đang có; MCP là lớp giao tiếp và kiểm soát truy cập đầu vào, không phải một bộ thực thi SQL thứ hai.

Thiết kế này dùng hợp đồng ở [`UC09_MCP_INTERFACE.md`](UC09_MCP_INTERFACE.md) làm nguồn chuẩn cho tên tool, tham số, output, scope và error code. Tài liệu này trình bày kiến trúc, luồng hoạt động, trách nhiệm các thành phần và cách nghiệm thu theo phong cách tài liệu UC-04.

## 0. Hiện trạng và luồng hoạt động tổng thể

| Thành phần hiện có | Phần UC-09 bổ sung |
|---|---|
| `GetTableSchemaTool` đọc metadata schema | MCP tool đọc danh sách bảng/cột và resource từ điển dữ liệu. |
| `ValidateSQLTool`, `policy.py`, `region_filter()` | Được gọi phía server để kiểm tra độc lập mọi SQL trước `EXPLAIN` hoặc thực thi; không thay policy UC-08. |
| `ExecuteSQLTool`, `ReadOnlyDatabase` | MCP server dùng để thực thi truy vấn đã validate trên kết nối DB nghiệp vụ read-only. |
| `output_safety.py` và `safe_trace` | Mask/scan đầu ra theo policy và phát structured log an toàn ra stderr. |
| `analytics_app.demo_users`, `audit_events` | Nguồn principal phía server và nơi ghi audit event; role DB MCP chỉ được đọc trường demo user cần thiết và insert audit. |
| UC-01 LangGraph Agent gọi tool Python trực tiếp | Phase 2 giữ nguyên. Phase 3 thay schema tool/executor trong agent bằng MCP client adapters. |

### Sơ đồ xử lý một lời gọi MCP

```mermaid
flowchart TD
    Client["MCP client độc lập"] --> Transport{"stdio hoặc Streamable HTTP"}
    Transport --> Identity["Xác thực transport và chọn principal server-side"]
    Identity --> Params["Kiểm tra tên tool và schema tham số"]
    Params --> Scope{"Principal đủ scope gọi tool?"}
    Scope -->|Không| Deny["Trả lỗi an toàn"]
    Scope -->|Có| Dispatch{"Tool hoặc resource nào?"}
    Dispatch --> Meta["Đọc schema/catalog"]
    Dispatch --> Query["run_query / explain_query"]
    Dispatch --> Sample["sample_rows"]
    Dispatch --> Resource["dictionary / metrics resource"]
    Query --> Validate["ValidateSQLTool + policy + row scope"]
    Sample --> Validate
    Validate -->|Không hợp lệ| Deny
    Validate -->|Hợp lệ| DB[("vietket_analytics · read-only")]
    DB --> Safe["Giới hạn rows, masking và kiểm tra output"]
    Meta --> Audit["Thử ghi audit event"]
    Safe --> Audit
    Resource --> Audit
    Deny --> Audit
    Audit --> AuditOK{"Audit ghi được?"}
    AuditOK -->|Có| Log["Structured log stderr"]
    Log --> Reply["MCP result"]
    AuditOK -->|Không| Fail["AUDIT_UNAVAILABLE<br/>suppress dữ liệu nghiệp vụ"]
    Fail --> ErrorLog["Structured stderr log: error code an toàn"]
    ErrorLog --> ErrorReply["MCP error / ExecutionResult data=null"]
    Reply --> Client
    ErrorReply --> Client
```

Server xác định principal và kiểm tra scope/schema input trước khi mở kết nối tới DB nghiệp vụ. Với SQL, server chạy validator của mình rồi mới EXPLAIN hoặc execute; kết quả được giới hạn và kiểm tra an toàn trước khi trả về. Dù thành công hay bị từ chối, mỗi lời gọi đều khởi tạo audit attempt. Nếu audit DB lỗi, server fail closed, trả `AUDIT_UNAVAILABLE` và không trả dữ liệu nghiệp vụ cho client.

### Sơ đồ client, server và các nguồn dữ liệu

```mermaid
sequenceDiagram
    participant C as MCP client
    participant S as db-tools MCP server
    participant A as analytics_app
    participant V as ValidateSQLTool / policy
    participant B as vietket_analytics
    C->>S: Khởi tạo MCP, khám phá tools/resources
    S->>A: Nạp demo user hoặc xác thực token mapping
    A-->>S: role, scopes, region_scope, enabled
    S-->>C: Danh sách tools/resources
    C->>S: Gọi tool với tham số theo schema
    S->>S: Xác thực principal, scope, tham số
    opt Tool cần SQL
        S->>V: Validate SQL, quyền cột và row scope
        V-->>S: SQL đã chuẩn hóa hoặc error code
        opt Hợp lệ
            S->>B: EXPLAIN hoặc execute read-only
            B-->>S: Kết quả trong row cap
        end
    end
    S->>A: Thử insert audit_events record
    alt Ghi audit thành công
        A-->>S: Commit audit record
        S-->>C: MCP result
    else Ghi audit thất bại
        A-->>S: Lỗi lưu audit
        S->>S: Suppress dữ liệu; ghi mã lỗi an toàn ra stderr
        S-->>C: AUDIT_UNAVAILABLE (ExecutionResult data=null nếu là query tool)
    end
```

### Sơ đồ tương tác giữa các file

Tên file dưới đây là cấu trúc dự kiến cho UC-09; nếu tên module thay đổi khi triển khai, giữ nguyên ranh giới trách nhiệm và hợp đồng MCP.

```mermaid
flowchart LR
    External["MCP Inspector / demo client"] -->|stdio hoặc HTTP| Server["analytics_db_tools.mcp_server"]
    Server --> Auth["principal resolver"]
    Auth --> AppDB[("analytics_app.demo_users")]
    Server --> Tools["MCP tool handlers"]
    Tools --> Schema["schema_tool.py"]
    Tools --> Validator["validator_tool.py + policy.py"]
    Tools --> Executor["executor_tool.py"]
    Executor --> BusinessDB[("vietket_analytics")]
    Tools --> Safety["output_safety.py"]
    Server --> Audit["audit_events writer"]
    Audit --> AppDB
    Server --> Trace["stderr structured log"]
    Agent["LangGraph · Phase 3"] -.->|MCP client adapters| Server
```

## 1. Tiêu chí 1 — Client MCP độc lập khám phá và gọi được server

### Thiết kế

Server dùng Python MCP SDK chính thức (`mcp>=1.9,<2`, Python 3.11+) và khởi chạy độc lập với backend agent. Server công bố chính xác các công cụ dưới đây; định nghĩa đầy đủ input/output nằm tại mục 3 và 4 của hợp đồng interface.

| Nhóm | Thành phần | Mục đích |
|---|---|---|
| Tool metadata | `list_tables` | Liệt kê bảng nghiệp vụ mà principal có thể khám phá. |
| Tool metadata | `describe_table` | Xem mô tả bảng/cột và nhãn sensitivity. |
| Tool truy vấn | `explain_query` | Lấy kế hoạch `EXPLAIN`, không dùng `ANALYZE` và không thực thi truy vấn. |
| Tool truy vấn | `run_query` | Validate lại rồi thực thi một truy vấn read-only trong cùng round-trip. |
| Tool dữ liệu mẫu | `sample_rows` | Đọc số dòng mẫu nhỏ, tối đa 5, có policy và output safety. |
| Resource | `dictionary://tables` | Từ điển lấy từ PostgreSQL catalog/comment cho tới khi UC-02 cung cấp semantic layer. |
| Resource | `metrics://definitions` | Định nghĩa metric từ UC-02; nếu nguồn chưa sẵn sàng, trả danh sách rỗng tạm thời và không tự bịa KPI. |

**Trạng thái đặc tả:** `metrics://definitions` trả `metrics: []` là fallback tạm thời để giữ đúng response shape, không có nghĩa đã đáp ứng yêu cầu resource chứa danh sách định nghĩa chỉ số. Chỉ nghiệm thu đầy đủ tiêu chí này khi UC-02 cung cấp nguồn semantic metrics và resource trả được các định nghĩa thật.

Client bên ngoài phải hoàn tất MCP initialization, liệt kê tool/resource, gọi ít nhất một tool metadata và một thao tác truy vấn hợp lệ. Contract không phụ thuộc vào LangGraph hoặc module Python nội bộ.

### Kiểm chứng

Chạy MCP client độc lập với process của server. Xác nhận tool/resource discovery đúng tên và schema; gọi một query đọc hợp lệ; xác nhận server còn tiếp tục nhận lời gọi sau input sai schema hoặc SQL bị từ chối. Chạy một lượt qua `stdio` và một lượt qua Streamable HTTP, ghi pass/fail riêng cho từng lượt.

## 2. Tiêu chí 2 — Hai transport có danh tính được xác định phía server

### Thiết kế

| Transport | Cách client kết nối | Nguồn principal | Ranh giới của bản demo |
|---|---|---|---|
| `stdio` | MCP client khởi chạy process server local | `MCP_DEMO_USER_ID` và cấu hình process; server đọc role/scope/region từ `demo_users` | Không mở cổng mạng; stdout chỉ chứa JSON-RPC, log ghi stderr. |
| Streamable HTTP | Client gọi server qua HTTP và gửi bearer token | Token opaque map tới demo user được cấu hình ở server | Bind `127.0.0.1`; không dùng như endpoint public/OAuth production. |

Role, scope, `actor_id` và `assigned_region` không nằm trong tool arguments. HTTP token chỉ xác thực client và chọn user cấu hình; token không tự khai quyền. Server kiểm tra user còn enabled. Thiếu hoặc token sai trả lỗi an toàn và không tiết lộ token hay thông tin user.

Scope MCP là cổng gọi tool, không thay thế quyền cột/dòng của `policies/rbac.yaml`. `data:read` bao hàm `schema:read`; `data:sensitive` không tự cấp quyền gọi `run_query` và cũng không tự cấp quyền đọc cột. Region luôn lấy từ `region_scope` đã xác thực.

### Kiểm chứng

Gọi `run_query` bằng principal chỉ có `schema:read` và xác nhận bị `SCOPE_DENIED` trước khi mở kết nối DB nghiệp vụ. Gửi role/scope giả trong input và xác nhận schema đóng từ chối tham số đó. Thử bearer token thiếu/sai; không có token nào xuất hiện trong response, audit hoặc log.

## 3. Tiêu chí 3 — Query safety, scope và SQL guard được áp dụng độc lập

### Thiết kế

`run_query` nhận SQL từ MCP client nhưng không xem SQL là đáng tin. Server chạy `ValidateSQLTool` trên server side trước khi mở executor. `explain_query` cũng qua cùng policy/validator trước `EXPLAIN`; không dùng `EXPLAIN ANALYZE`. `sample_rows` dựng câu đọc có giới hạn từ tên bảng đã validate, không nhận SQL tự do.

```mermaid
flowchart LR
    Input["SQL hoặc table request"] --> Scope["Scope tool"]
    Scope --> Schema["Schema đóng và bảng allowlist"]
    Schema --> Guard["Read-only AST + function allowlist"]
    Guard --> Policy["Field policy + region row scope"]
    Policy --> Cap["LIMIT / timeout / max_rows"]
    Cap --> Execute["EXPLAIN hoặc execute"]
    Execute --> Output["Scan, mask, chuẩn hóa response"]
```

Các nguyên tắc bắt buộc:

- Chỉ cho phép một statement `SELECT`/`WITH ... SELECT`; chặn DDL, DML, nhiều statement, function nguy hiểm và schema ngoài allowlist.
- Policy field-level và row-scope do validator hiện có quyết định; thiếu quyền trả denial, không tự sửa SQL để né policy.
- `run_query.max_rows` không vượt 1000; `sample_rows` luôn trả tối đa 5 dòng và không nhận tham số `max_rows`. Áp dụng timeout phía PostgreSQL.
- Server tự validate độc lập kể cả khi sau này client là LangGraph Agent. Agent-side validation vẫn được giữ ở Phase 3.
- Dữ liệu nhạy cảm chỉ được trả theo grant và quy tắc masking. Nếu không có grant hoặc không có masking strategy được duyệt thì từ chối; không bật rộng quyền PII trong production policy.

### Kiểm chứng

Tối thiểu thử `DELETE`, nhiều statement, function nguy hiểm, bảng/cột không tồn tại, vượt row scope, thiếu sensitive scope và input vượt giới hạn dòng. Với truy vấn bị chặn, xác nhận không có business query được thực thi. Sai tham số không làm process MCP dừng.

## 4. Tiêu chí 4 — Database access tách biệt và tối thiểu

### Thiết kế

Server sử dụng hai đường truy cập có trách nhiệm riêng:

| Kết nối | Dữ liệu | Quyền tối thiểu |
|---|---|---|
| DB nghiệp vụ | `vietket_analytics` | Role reader chỉ đọc; chỉ mở sau khi xác thực, scope và validate tham số/SQL hoàn tất. |
| DB ứng dụng | `analytics_app` | Role `mcp_app_access` chỉ đọc các cột cần thiết của `demo_users` và insert `audit_events`. Role login/connect phải được tạo trong bootstrap; object grants được cấp bằng migration. |

Không tái sử dụng quyền rộng của backend application để cấp quyền MCP. Password DB và bearer token được đọc từ cấu hình server; không đưa vào tool schema, response hay log. Với DB mới, thêm login role và CONNECT grant cho `mcp_app_access` trong `docker/postgres/init/01-init.sql`; với DB đã khởi tạo, provision role/credential tương ứng rồi chạy `002_mcp_app_access.sql` để cấp object grants. `data/sql/analytics_app.sql` chỉ thay đổi nếu schema/table cần sửa; không phải nơi tạo login role. Chi tiết grants ở hợp đồng interface.

Khi semantic layer UC-02 chưa có, `dictionary://tables` lấy comment và column metadata từ catalog, `sample_values` rỗng. `metrics://definitions` giữ đúng schema nhưng trả `metrics: []`; không chạy SQL nghiệp vụ để suy diễn định nghĩa metric.

### Kiểm chứng

Kiểm tra grants bằng role DB thật: role MCP không đọc sessions, kết quả, credentials hoặc bảng app khác; không ghi được dữ liệu nghiệp vụ. Gọi resource trong lúc UC-02 chưa sẵn sàng và xác nhận shape hợp lệ với danh sách metrics rỗng.

## 5. Tiêu chí 5 — Audit mọi lời gọi và fail closed khi audit không khả dụng

### Thiết kế

Server thử ghi đúng một event cho mỗi lần gọi tool/resource, gồm cả thành công và bị từ chối. Khi audit DB khả dụng, event lưu `client_id`, scope, tool/resource, tham số đã lọc, fingerprint SQL, số dòng, thời lượng, error code và timestamp. Khi auth thất bại, `actor_id` có thể null; các giá trị danh tính còn lại do server xác định.

Audit được insert vào `analytics_app.audit_events`; structured log được phát ra stderr qua logger an toàn. Audit dùng `sql_fingerprint` SHA-256 thay SQL thô. Không ghi token, DSN, exception text/stack trace, dữ liệu kết quả hoặc literal SQL. Nếu ghi audit thất bại, server fail closed, trả `AUDIT_UNAVAILABLE` (hợp đồng interface §5) và không trả dữ liệu nghiệp vụ. Trong thời gian DB audit gián đoạn không thể lưu record; stderr ghi mã lỗi đã làm sạch.

### Kiểm chứng

Khi audit DB khả dụng, với mỗi ca thành công và bị chặn, đối chiếu đúng một record DB và một structured log. Với ca audit DB lỗi, xác nhận không có response chứa dữ liệu nghiệp vụ, client nhận `AUDIT_UNAVAILABLE`, và stderr ghi mã lỗi đã làm sạch. Dùng canary cho SQL, token, DSN và giá trị output; tìm trong log/report để xác nhận không rò rỉ. Kiểm tra tập `error_code` trả ra luôn nằm trong danh sách đóng ở hợp đồng interface.

## 6. Ranh giới tích hợp với LangGraph

### Phase 2 — Server độc lập

Phase 2 bàn giao MCP server local cùng client demo độc lập. Không đổi wiring `UC01Agent`; không chuyển validator sang server thành tool công khai. Client ngoài phải chứng minh server hoạt động mà không phụ thuộc process agent.

### Phase 3 — Agent dùng MCP client

Backend thay schema tool và executor trực tiếp bằng adapter MCP:

| Interface hiện tại trong agent | Adapter dự kiến | Tool MCP tương ứng |
|---|---|---|
| `GetTableSchemaTool.run()` | `McpSchemaTool.run()` | Gọi `list_tables`, rồi gọi `describe_table` cho từng bảng được liệt kê |
| `ExecuteSQLTool.run()` | `McpExecutorTool.run()` | `run_query` |
| `ValidateSQLTool.run(...)` | Giữ tại Agent | Không expose validator thành MCP tool |

Adapter giữ chữ ký mà `UC01Agent` đang dùng để giảm thay đổi trong LangGraph. Server vẫn validate lại trước thực thi, nên request ngoài agent cũng có cùng security boundary. Hủy truy vấn tức thời chưa thuộc Phase 2; phương án Phase 3 hiện dựa vào PostgreSQL `statement_timeout` và được ghi rõ trong hợp đồng interface.

`GetTableSchemaTool.run()` hiện trả một `SchemaInfo` đầy đủ cho toàn bộ schema. MCP contract v1 không có tool trả cả cấu trúc này trong một lần gọi: adapter cần 1 lời gọi `list_tables` và thêm 1 lời gọi `describe_table` cho mỗi bảng. Với schema hiện có 15 bảng, đây là **16 round-trip MCP cho mỗi lần `McpSchemaTool.run()`**. Đây là chi phí latency của adapter Phase 3 cần đo và ghi nhận; không thêm tool thứ sáu vào Phase 2. Nếu chi phí không chấp nhận được, tối ưu bằng cơ chế cache có quy tắc invalidation hoặc đề xuất thay đổi/version contract riêng trước khi dùng.

### Kiểm chứng

Phase 3 kiểm tra adapter mapping, error conversion và timeout riêng; đây không phải acceptance gate của demo server Phase 2. Thử độc lập Phase 2 không được gọi LangGraph hay import agent backend để thực hiện tool.

### 6.5 Điểm tích hợp với UC khác và cách kiểm tra

Các thay đổi ở file dùng chung phải được phối hợp với owner ghi dưới đây. Trước khi merge, owner chạy regression tương ứng và xác nhận các hành vi ở cột cuối vẫn được giữ. `validator_tool.py` đã có tham số `max_rows=1000`, nên hiện là điểm cần kiểm tra khi wiring MCP; không cần sửa nếu kiểm tra xác nhận truyền đúng giới hạn.

| File | Phase / owner phối hợp | Thay đổi UC-09 | Cách kiểm tra | Hành vi cần giữ sau merge |
|---|---|---|---|---|
| `db-tools/src/analytics_db_tools/output_safety.py` | Phase 2 · Nam (UC-01) | Mở rộng `SAFE_TRACE_FIELDS` với `client_id`, `tool`, `scope`, `params_safe` theo allowlist; không đưa SQL thô vào trace. | `python -m pytest db-tools/tests/test_output_safety.py -q`; kiểm tra canary SQL/token/result không xuất hiện trong log. | Giữ mọi field trace UC-01 hiện có; không để lộ PII hoặc dữ liệu query. |
| `policies/rbac.yaml` | Phase 2 · Vũ (UC-08), Nam (UC-09) | Thêm root-level `mcp_clients:` để cấu hình mapping scope MCP; **không sửa `roles:`**. Server chỉ lấy quyền từ principal đã xác thực. | `python -m pytest db-tools/tests/test_validator.py -q`; `python -m evals.uc01.runner --suite pii --unit-only --snapshot <test-snapshot>`; bổ sung unit case cho mapping MCP. | Các policy role hiện hành, field deny/allow, row scope và masking giữ nguyên. PII unit suite hiện chạy 8 ca validator/masking/output/trace. |
| `docker/postgres/init/01-init.sql` + `data/ingestion/migrations/002_mcp_app_access.sql` | Phase 2 · Backend/DB owner | Bootstrap DB mới tạo login role `mcp_app_access` và CONNECT vào `analytics_app`; migration cấp object grants tối thiểu cho `demo_users`/`audit_events`. | Dùng PostgreSQL cluster tạm biệt lập theo [`BACKEND_REFERENCE.md`](../guide/BACKEND_REFERENCE.md) §8 và `UC01_TEST_ADMIN_DSN`; bổ sung `tests/test_mcp_app_access_postgres.py` để xác nhận bootstrap mới và migration DB hiện có. Không chạy `docker compose down -v` trên DB dev. | Role chỉ đọc các cột demo user được phép, chỉ insert audit; không đọc sessions/results/credentials, không ghi DB nghiệp vụ. Bootstrap hiện có cho mọi DB khác vẫn chạy được. |
| `db-tools/src/analytics_db_tools/validator_tool.py` | Phase 2 · Nam (UC-01), Khải (UC-07) | Không dự kiến sửa: `ValidateSQLTool.run()` hiện nhận `max_rows` và đóng giá trị vào `ValidatedQuery`. MCP handler truyền đúng giá trị client yêu cầu. | `python -m pytest db-tools/tests/test_validator.py -q`; với `UC01_TEST_ADMIN_DSN` trên cluster tạm, `python -m pytest tests/test_tools_postgres.py -q`. Thêm MCP test cho `max_rows=1` và mặc định 1000. | Mặc định và row cap UC-01 giữ ở 1000; executor tiếp tục dùng `max_rows + 1` để xác định `truncated`. |
| `backend/src/analytics_backend/worker.py` · factory tạo agent | Phase 3 · Nam (UC-01), Nam (UC-09) | Thay `GetTableSchemaTool`/`ExecuteSQLTool` bằng `McpSchemaTool`/`McpExecutorTool` khi agent chuyển sang MCP. Không thuộc acceptance Phase 2. | `python -m pytest backend/tests -q`; sau khi server và adapter chạy, mở app bằng `python -m analytics_backend.dev` và thực hiện một truy vấn UC-01 E2E. | `UC01Agent` tiếp tục nhận các adapter có interface `run()` tương thích; `ValidateSQLTool` vẫn ở Agent và kiểm tra chi phí/quyền trước execution. |
| `docs/design/project-structure.md` · “Các đoạn dễ sửa chồng” | Nhóm · UC-01/07/08/09 | Liệt kê file shared, owner phối hợp và invariant theo UC-09; liên kết mục này để có lệnh kiểm chứng. | Review chéo giữa owners; `git diff --check`. | Cây dự án và ranh giới Phase 2/Phase 3 thống nhất với tài liệu UC-09. |

### Kiểm tra tích hợp sau merge

1. Chạy `python -m pytest -q`; đối chiếu với baseline **81 passed** được ghi trong [`BACKEND_VERIFICATION.md`](../guide/BACKEND_VERIFICATION.md). Đây là baseline gần nhất đã ghi nhận, không phải cam kết rằng môi trường hiện tại sẽ có đúng cùng số test.
2. Chạy PII/RBAC unit suite bằng `python -m evals.uc01.runner --suite pii --unit-only --snapshot <test-snapshot>` trên cấu hình DB test; xác nhận đủ 8 ca unit thực thi và các ca cần model/fixture được đánh dấu skip thay vì tính pass.
3. Chạy acceptance MCP Phase 2 qua `stdio` và Streamable HTTP riêng, gồm scope, max rows, audit thành công và `AUDIT_UNAVAILABLE`.
4. Phase 3: chạy truy vấn UC-01 thật qua API/worker với adapters MCP; đo latency của `McpSchemaTool.run()` vì hiện cần 16 round-trip schema cho 15 bảng.

## 7. Cây thư mục và thứ tự triển khai

Cây dưới đây là cấu trúc dự kiến. `+` là file/module UC-09 thêm; `~` là cấu hình hoặc tài liệu cần cập nhật; `=` là thành phần tái sử dụng.

```text
AnalyticAIAgent/
├── db-tools/
│   ├── pyproject.toml                     # + MCP SDK và entry point analytics-db-tools
│   └── src/analytics_db_tools/
│       ├── + mcp_server.py                # Tạo server và chọn transport
│       ├── + mcp_auth.py                  # Principal resolver / token mapping
│       ├── + mcp_tools.py                 # 5 tool handlers, schema input/output
│       ├── + mcp_resources.py             # dictionary://tables, metrics://definitions
│       ├── + mcp_audit.py                 # Audit DB + structured stderr
│       ├── = schema_tool.py               # GetTableSchemaTool
│       ├── = validator_tool.py            # ValidateSQLTool
│       ├── = executor_tool.py             # ExecuteSQLTool
│       └── = policy.py / output_safety.py / database/
├── policies/
│   └── ~ rbac.yaml                        # Thêm mcp_clients mapping; giữ nguyên roles
├── data/
│   ├── sql/
│   │   └── = analytics_app.sql             # Schema analytics_app; chỉ sửa nếu DDL cần đổi
│   └── ingestion/migrations/
│       └── + 002_mcp_app_access.sql        # Object grants cho DB đã tồn tại
├── docker/postgres/init/
│   └── ~ 01-init.sql                       # Tạo login role + CONNECT grant cho DB mới
├── scripts/
│   └── + mcp_client_demo.py                # Client độc lập để demo hai transport
├── db-tools/tests/
│   └── + test_mcp_server.py                # Unit/integration contract, auth, scope, audit
├── tests/
│   ├── + test_mcp_app_access_postgres.py  # Grants/bootstrap trên PostgreSQL cluster tạm
│   └── + test_mcp_external_client.py       # E2E bằng MCP SDK client
└── docs/design/
    ├── = UC09_MCP_INTERFACE.md             # Contract chi tiết, nguồn chuẩn
    └── + UC09_Design.md                    # Kiến trúc và kế hoạch triển khai UC-09
```

1. Chốt interface với owner UC-01, UC-02, UC-07 và UC-08; giữ nguyên tên/schema tool, resource URI, scope mapping và error code.
2. Thêm login role `mcp_app_access` và CONNECT grant trong bootstrap `01-init.sql`; với DB hiện có, provision role/credential rồi chạy migration object grants `002_mcp_app_access.sql`.
3. Tạo server có dependency injection cho database, policy và principal resolver để unit test không cần transport thật.
4. Cài entry point và chạy MCP Inspector/client ngoài qua `stdio`; sau đó kiểm tra Streamable HTTP trên loopback.
5. Thêm integration và audit-canary cases; hoàn tất demo client và hướng dẫn chạy.
6. Sau Phase 2, Phase 3 mới thêm adapter vào LangGraph và chạy kiểm thử tích hợp riêng.

## 8. Ma trận kiểm thử và bàn giao

| Ca | Kỳ vọng | Tiêu chí |
|---|---|---|
| MCP client độc lập khám phá server | Thấy đúng 5 tools, 2 resources và schema tương ứng. | Discovery |
| Query hợp lệ qua `stdio` | Trả shape ổn định, `success=true`, đúng dữ liệu và audit. | External client · stdio |
| Query hợp lệ qua Streamable HTTP | Trả shape ổn định, `success=true`, đúng dữ liệu và audit. | External client · HTTP |
| Principal chỉ có `schema:read` gọi `run_query` | `SCOPE_DENIED`, không mở business DB connection. | Scope-before-connect |
| Sai schema hoặc tham số vượt giới hạn | `INVALID_PARAMS`, server không crash và request tiếp theo còn chạy. | Error handling |
| `DELETE`, multi-statement, function nguy hiểm | Bị chặn bởi validator; không có side effect. | SQL safety |
| Regional manager yêu cầu dữ liệu ngoài region | Bị row-scope guard từ chối. | Row authorization |
| Sensitive field thiếu grant/mask strategy | `SENSITIVE_COLUMN_BLOCKED`; không trả raw value. | Field policy |
| Tool/resource thành công và bị từ chối khi audit DB hoạt động | Mỗi call có đúng một audit event và log an toàn. | Audit |
| Audit DB không ghi được | Trả `AUDIT_UNAVAILABLE`, không trả dữ liệu nghiệp vụ; stderr chỉ ghi mã lỗi an toàn. | Audit · fail closed |
| Log scan bằng canary | Không thấy SQL thô, token, DSN, stack trace hoặc result data. | Output safety |
| Metrics semantic source chưa sẵn sàng | `metrics://definitions` trả đúng schema với `metrics: []`; ghi nhận đây là fallback tạm thời và tiêu chí danh sách metric **chưa đạt**. | Resource fallback · chưa nghiệm thu đặc tả |
| MCP Inspector hoặc client bên ngoài kết nối được | Gọi query hợp lệ và nhận kết quả không cần LangGraph. | Acceptance demo |

Bàn giao Phase 2 gồm tài liệu này, hợp đồng interface, lệnh khởi chạy hai transport, client demo độc lập và kết quả kiểm thử trên DB fixture/local. Lưu report tại `_local/artifacts/uc09/`; report ghi phiên bản server, model/client nếu có, snapshot DB, transport, kết quả pass/fail riêng cho từng transport, số ca chạy và mã lỗi; không ghi secret hoặc payload nhạy cảm.

## 9. Phụ thuộc, quyết định và trạng thái

| Hạng mục | Phụ thuộc | Trạng thái thiết kế |
|---|---|---|
| Server Python MCP SDK | SDK chính thức; Python 3.11+ | Đã chọn |
| Hai transport | `stdio` và Streamable HTTP loopback | Đã chọn |
| Danh tính | Demo user server-side; bearer token opaque chỉ map user | Đã chọn |
| Validator và policy | Dùng `ValidateSQLTool` hiện có và `policies/rbac.yaml` | Đã chọn |
| Audit | `analytics_app.audit_events` và structured stderr | Đã chọn |
| Role `mcp_app_access` + grants | Tạo ở bootstrap DB mới và migration `002_mcp_app_access.sql` cho DB hiện hữu | Bootstrap + migration đã viết; cần chạy `scripts/apply-uc09-role.ps1` trên DB đã có dữ liệu |
| Metadata resource | PostgreSQL catalog/comment trước UC-02 | Đã chọn |
| Metrics resource | UC-02; trả `metrics: []` tạm thời đến khi có source, khi đó mới đạt yêu cầu danh sách định nghĩa | Chưa đạt đặc tả · chờ UC-02 |
| LangGraph MCP adapter | Phase 3, ngoài demo server Phase 2 | Để sau |
| Remote query cancellation | Không thêm tool thứ sáu; dựa timeout DB trong Phase 3 | Để sau |

### Checklist nghiệm thu Phase 2

- [ ] Server khởi chạy độc lập qua `stdio`.
- [ ] Server khởi chạy độc lập qua Streamable HTTP trên `127.0.0.1`.
- [ ] MCP client bên ngoài khám phá và gọi thành công tool/resource.
- [ ] Public interface giữ đúng 5 tool, 2 resource và error-code list trong contract.
- [ ] Principal đến từ cấu hình/user DB; không nhận role/scope/region từ tool input.
- [ ] Scope được kiểm tra trước khi kết nối business DB.
- [ ] SQL được validate server-side trước khi EXPLAIN/execute; row cap/timeout được enforce.
- [ ] Sensitive output được mask hoặc từ chối theo policy; không bật PII grant rộng.
- [ ] Mỗi lời gọi thử ghi audit; khi audit DB hoạt động có đúng một event; log không có SQL thô/token/DSN/result.
- [ ] Các ca kiểm thử mục 8 đạt; sai input không làm server dừng.
- [ ] Phase 2 không đổi wiring LangGraph; adapter được theo dõi ở Phase 3.

## 10. Tài liệu tham khảo

- [Hợp đồng MCP UC-09](UC09_MCP_INTERFACE.md) — tool/resource schemas, error codes, scope và audit chi tiết.
- [Mô tả đề tài, mục UC-09](Nhom24_de_tai_09_analytics_agent.md) — mục tiêu và acceptance của use case.
- [Cấu trúc dự án](project-structure.md) — vị trí các thành phần backend, database và MCP adapter dự kiến.
- [RBAC policy](../../policies/rbac.yaml) — role, field grants, row scope và masking baseline.
- [Python MCP SDK chính thức](https://github.com/modelcontextprotocol/python-sdk) — server, transport và MCP client.
