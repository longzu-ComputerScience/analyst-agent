# Thiết kế UC-09 — MCP server `db-tools` và hợp đồng interface

**Dự án:** SE373 — Agentic AI Engineering, Nhóm 24, Đề tài 09 — Analytics Agent cho Việt Kết Commerce
**Use case:** UC-09 — Đóng gói kết nối CSDL thành MCP server
**Owner:** Nguyễn Trí Hải Nam — MSSV 23520981
**Phiên bản:** 1.2.1 — làm rõ sensitivity tag, HR scope, row cap, kết nối DB và lỗi audit
**Trạng thái:** **Hợp đồng**. Phần code chưa làm được đánh dấu **[chưa triển khai]**.

> Tài liệu này là **hợp đồng giữa MCP server và mọi client**: agent backend, client
> ngoài (MCP Inspector, Claude Desktop, CLI), và người review. Chỉ những gì client
> phụ thuộc vào mới nằm ở đây. Chi tiết triển khai bên trong server (thư viện, port,
> pooling) được đổi tự do.
>
> Mọi thay đổi tên tool, tên tham số, URI resource, danh sách error code hoặc bảng
> scope là **breaking change**: phải tăng phiên bản tài liệu này và báo cho các bên
> dùng (UC-01, UC-07, UC-08).

---

## 1. Bối cảnh và phạm vi

### 1.1 Mục tiêu

Đóng gói các tool truy cập CSDL của thư viện `db-tools` thành một MCP server tên
`db-tools`, để agent và client bên ngoài dùng tool qua giao thức MCP thay vì gọi hàm
Python trực tiếp.

### 1.2 Điều UC-09 **không** làm

- **Không viết lại validator, policy hay executor.** Server bọc `ValidateSQLTool`,
  `ExecuteSQLTool`, `GetTableSchemaTool`, `policy.py`, `output_safety.py`,
  `database/connection.py`. Nếu thiếu kiểm tra ở đây thì đó là lỗi của lớp cũ, sửa
  ở lớp cũ, không nhân bản logic.
- Không thay đổi `policies/rbac.yaml` mục `roles:` (thuộc UC-08). MCP scope được
  suy ra từ principal đã xác thực và chỉ là cổng gọi tool; quyền cột/dòng tiếp tục
  do `roles:` quyết định (§6).
- Không thay đổi contract `SQLAnswer` (UC-01). Chỉ thêm grants PostgreSQL hẹp cho
  danh tính và audit trong `analytics_app`; không thêm bảng/cột nghiệp vụ.

### 1.3 Ranh giới agent ↔ server (phương án A)

Đã chốt **phương án A**: đưa `schema_tool` và `executor` qua MCP, **giữ validator
trong agent**.

| Thành phần | Chạy ở đâu | Vì sao |
|---|---|---|
| Sinh SQL, hiểu câu hỏi, viết câu trả lời | Agent (worker) | Không phải việc database |
| `GetTableSchemaTool` | **MCP server** | Là tool đọc metadata |
| `ValidateSQLTool` | **Agent** (giữ nguyên) | Xuất phát chữ ký; xem mục 1.4 |
| `ExecuteSQLTool` | **MCP server** | Là tool chạy SQL |

Agent vẫn là **nơi quyết định** SQL có được chạy không: nó gọi validator của mình
như hiện tại, và chỉ khi `is_valid` mới phát lời gọi `run_query` sang server. Server
**kiểm tra lại độc lập** trước khi thực thi (§1.4) để client ngoài cũng được bảo vệ.

Trong Phase 2, backend worker chưa đổi; MCP server được chạy và kiểm tra bằng client
độc lập. Sang Phase 3, backend thay schema tool và executor bằng `McpSchemaTool` và
`McpExecutorTool`; validator vẫn chạy trong Agent. Các adapter phải giữ interface
`run()` mà `UC01Agent` đang dùng.

### 1.4 Lý do không đưa validator qua MCP

`ValidatedQuery` mang chữ ký HMAC tạo bằng `_SIGNING_KEY = secrets.token_bytes(32)`
(`contracts.py:7`), **sinh mới mỗi process**. Đồng thời trường `validated_query` có
`exclude=True` (`contracts.py:97`), nên nó không đi qua JSON của MCP.

Nếu tách `validate_sql` và `execute_sql` thành hai tool ở hai bên không cùng
process, chữ ký do bên validate tạo ra không kiểm tra được ở bên execute. Các cách
né (cache token tra cứu, dùng chung khóa ký, gộp `run_query` trọn gói) đều là cơ
chế mới phải thiết kế riêng, và đụng vào `contracts.py`/`nodes.py` đang chạy với
UC-01.

Do vậy: validate ở agent, execute ở server, và **server tự validate lại** trước khi
chạy. Hệ quả ghi nhận: SQL bị validator kiểm tra hai lần (agent một lần, server một
lần). Cả hai lần dùng cùng một `ValidateSQLTool` và cùng `policies/rbac.yaml`, nên
không phát sinh ngữ nghĩa quyền thứ hai.

### 1.5 Thiết kế đã chốt

1. **`run_query` là một round-trip trọn gói** trên tường MCP: client gửi SQL thô,
   server tự validate, tự ký bằng khóa của chính nó, rồi execute — tất cả trong
   **một** lời gọi. Không expose `validate_sql` hay `execute` riêng ra ngoài.
2. **Scope kiểm tra trước khi truy cập database nghiệp vụ.** Client thiếu scope bị
   chặn trước khi kết nối `vietket_analytics`; audit của lời gọi bị chặn vẫn được
   ghi vào `analytics_app`.
3. **Danh tính lấy từ demo user cấu hình ở server, không từ tham số tool.** Với
   HTTP, bearer token xác thực client rồi ánh xạ tới demo user đã cấu hình; với
   stdio, process nhận demo user qua môi trường. Không tool nào có tham số `role`,
   `scopes`, `actor_id`, `region` hay `client_id`.
4. **Server tự kiểm tra SQL độc lập với agent.** Client ngoài gửi DDL/DML vẫn bị
   chặn, kể cả khi không đi qua agent.
5. **Giao thức:** MCP SDK Python (`mcp>=1.9,<2`), hai transport — stdio và
   Streamable HTTP. HTTP chỉ bind loopback trong bản demo.
6. **Masking:** field-level policy vẫn là nguồn quyết định. Khi role được phép
   chiếu một field và có cấu hình mask, request thiếu `data:sensitive` nhận giá
   trị đã che. Có `data:sensitive` chỉ cho phép raw value nếu policy cấp grant raw;
   scope này không tự cấp quyền đọc field. Field không có grant hoặc không có
   strategy mask bị từ chối. Masking dùng fixture test-only; cấu hình production
   mặc định vẫn deny.

### Kiến trúc Phase 2 / Phase 3

```mermaid
flowchart LR
    External["MCP client độc lập"] -->|"stdio hoặc HTTP loopback"| Server["db-tools MCP server"]
    Agent["LangGraph Agent · Phase 3"] --> ClientAdapter["MCP client adapters"]
    ClientAdapter --> Server
    Server --> Principal["analytics_app\n demo_users: SELECT"]
    Server --> Guard["ValidateSQLTool\npolicy + row scope"]
    Guard --> Business["vietket_analytics\nmcp_reader: read-only"]
    Server --> Audit["analytics_app\naudit_events: INSERT"]
    Server --> Trace["stderr / analytics.trace"]
```

Principal được nạp và xác thực từ `demo_users` lúc server khởi động. Với mỗi lời
gọi, server kiểm tra transport identity, scope và tham số trong bộ nhớ trước khi
đọc schema hoặc dữ liệu nghiệp vụ. SQL query đi qua validator trước EXPLAIN/execute;
request audit được ghi độc lập sau khi xử lý.

---

## 2. Transport và cách chạy

| Transport | Dùng cho | Danh tính | Bảo vệ |
|---|---|---|---|
| **stdio** | Client MCP khởi chạy server local (một client, một process) | Demo user được chọn bằng cấu hình process | Không mở cổng mạng; stdout chỉ dành cho protocol |
| **streamable HTTP** | MCP client độc lập kết nối tới server local | Bearer token ở header `Authorization`; token hợp lệ ánh xạ tới demo user server-side | Token bắt buộc; chỉ bind `127.0.0.1` |

- Entry point: `analytics-db-tools` → `analytics_db_tools.mcp_server:main`.
- HTTP luôn bind `127.0.0.1` trong UC-09, kể cả khi có bearer token. **Không bind
  `0.0.0.0`**; triển khai qua mạng nằm ngoài phạm vi demo local này.
- Transport được chọn bằng biến môi trường, không bằng tham số tool.
- Biến cấu hình: `MCP_TRANSPORT`, `MCP_DEMO_USER_ID`, `MCP_CLIENT_ID`,
  `MCP_BEARER_TOKEN`, `MCP_HTTP_HOST`, `MCP_HTTP_PORT`, `POSTGRES_HOST`,
  `POSTGRES_PORT`, `MCP_READER_PASSWORD`, `MCP_APP_ACCESS_PASSWORD`.
- Server mở **hai kết nối DB riêng**: `mcp_reader` tới `vietket_analytics` để đọc
  schema/dữ liệu nghiệp vụ; `mcp_app_access` tới `analytics_app` để nạp demo user
  và ghi audit. Hai mật khẩu cấu hình ở trên ứng với hai role/kết nối tương ứng;
  không dùng chung connection hoặc credential.
- `MCP_DEMO_USER_ID` phải trỏ tới user đang enabled trong `analytics_app`. Server
  nạp role, scopes và region từ `demo_users`, không tin claims do client gửi. Bản
  demo có một principal cho mỗi process; muốn thử role khác thì chạy process với
  user ID/token tương ứng.
- Mặc định `MCP_TRANSPORT=stdio`; `MCP_HTTP_HOST=127.0.0.1` và
  `MCP_HTTP_PORT=8001`. `MCP_CLIENT_ID` mặc định `local-demo`; user ID, token HTTP
  và các mật khẩu DB không có giá trị mặc định.
- Bearer token là secret opaque local-demo, so sánh constant-time và không ghi log.
  Nếu thiếu/sai, trả `SCOPE_DENIED`. Đây không phải OAuth deployment; chỉ loopback
  được hỗ trợ trong UC-09.
- Với stdio, stdout dành riêng cho JSON-RPC; mọi log phải đi stderr.

---

## 3. Năm tool công bố

Tên tool công bố: `list_tables`, `describe_table`, `explain_query`, `run_query`,
`sample_rows`. Đúng năm tên này — không thêm biến thể, không đổi tên.

Quy ước chung:

- Mọi output của tool là **một object JSON**.
- Trường không áp dụng **luôn có mặt** với giá trị `null` hoặc `[]`, không bị lược
  bỏ. Client không phải kiểm tra `"field" in obj`.
- Không tool nào nhận `role`, `scopes`, `actor_id`, `region` từ client.
- Lỗi **không** ném exception thô qua MCP. Xem §5.

### 3.1 `list_tables`

Liệt kê các bảng nghiệp vụ client được thấy.

| | |
|---|---|
| Scope tối thiểu | `schema:read` |
| Input | `{}` — không tham số |
| Wrapper | `GetTableSchemaTool.run()` |

**Output**

```json
{
  "tables": [
    {
      "table_name": "orders",
      "comment": "Một đơn hàng",
      "column_count": 11,
      "sensitivity_tags": []
    },
    {
      "table_name": "customers",
      "comment": "Một bản ghi khách hàng",
      "column_count": 7,
      "sensitivity_tags": ["identifier", "pii_direct"]
    }
  ]
}
```

| Trường | Kiểu | Ghi chú |
|---|---|---|
| `table_name` | string | Chỉ các bảng trong `BUSINESS_TABLES` (`schema_tool.py:6`) |
| `comment` | string \| null | `obj_description` của bảng |
| `column_count` | integer | Số cột client được thấy |
| `sensitivity_tags` | string[] | Nhãn `classification` trong `policies/rbac.yaml` có xuất hiện trên bảng, sắp xếp tăng dần. **Chỉ tính `classification`**; khóa nhạy cảm khai báo riêng trong `roles.*.identifier_operations` (như `orders.customer_id`) không tạo nhãn, nên `orders` là `[]` |

Bảng hệ thống (`pg_*`, `information_schema`) và bảng ngoài danh sách nghiệp vụ không
bao giờ xuất hiện.

**Ví dụ**

```json
{"name": "list_tables", "arguments": {}}
```

### 3.2 `describe_table`

Mô tả một bảng.

| | |
|---|---|
| Scope tối thiểu | `schema:read` |
| Input | `{ "table_name": string }` — bắt buộc |
| Wrapper | `GetTableSchemaTool.run(table_names=[table_name])` |

**Input schema**

```json
{
  "type": "object",
  "properties": {
    "table_name": { "type": "string", "minLength": 1, "maxLength": 63 }
  },
  "required": ["table_name"],
  "additionalProperties": false
}
```

**Output** — theo `TableInfo` (`contracts.py:37`)

```json
{
  "table_name": "orders",
  "comment": "Một đơn hàng",
  "columns": [
    {
      "name": "order_id",
      "data_type": "text",
      "postgres_type": "text",
      "nullable": false,
      "default": null,
      "ordinal_position": 1,
      "comment": "Khóa chính",
      "sensitivity": null,
      "policy_tags": []
    }
  ],
  "primary_key": ["order_id"],
  "foreign_keys": [
    {
      "constraint_name": "fk_orders_customer",
      "columns": ["customer_id"],
      "references_schema": "public",
      "references_table": "customers",
      "references_columns": ["customer_id"]
    }
  ],
  "value_catalog": [],
  "value_catalog_complete": false
}
```

Trường `sensitivity` chứa nhãn phân loại (`pii_direct`, `sensitive_compensation`,
`identifier`) hoặc `null`. Việc đánh dấu **không** đồng nghĩa client được `SELECT`
cột đó; quyền đọc do `run_query` quyết định.

**`value_catalog`** chứa giá trị của các cột dimension công khai để agent biết
tên miền/kênh hợp lệ, đúng thứ `GetTableSchemaTool.run()` cung cấp cho prompt.
Nó chỉ được trả khi **cả ba** điều kiện đúng:

1. Bảng nằm trong danh sách cố định `channels`, `regions` (`schema_tool.py:67`)
2. Bảng có đủ cột tương ứng (`channel_id`+`channel_name`, `region_id`+`region_name`)
3. **Không** cột nào trong hai cột đó mang `sensitivity` khác `null`

Mọi bảng khác trả `[]`, kể cả `orders`, `customers`, `employees`. `value_catalog_complete`
là `false` khi có hơn 100 giá trị và danh sách đã bị cắt.

Đây **không** phải nới quyền: cùng dữ liệu này đã đi vào prompt của agent trước khi
có MCP, dưới cùng scope `schema:read`. Bốn bảng fact và bảng có cột nhạy cảm không bao
giờ có catalog, nên `schema:read` không đọc được thêm dòng dữ liệu nào so với trước.

**Audit:** khi `value_catalog` không rỗng, `row_count` của lời gọi ghi số phần tử đã
trả, để kiểm được "đã trả bao nhiêu giá trị" từ audit.

**Lỗi**

| Điều kiện | Code |
|---|---|
| `table_name` không có trong danh sách nghiệp vụ | `UNKNOWN_TABLE` |
| `table_name` sai kiểu / thiếu | `INVALID_PARAMS` |

### 3.3 `explain_query`

Ước tính chi phí của một câu SQL mà **không** thực thi.

| | |
|---|---|
| Scope tối thiểu | `data:read` |
| Input | `{ "sql": string }` — bắt buộc |
| Phụ thuộc | `ExplainQueryTool` dùng chung với UC-07 |

**Input schema**

```json
{
  "type": "object",
  "properties": {
    "sql": { "type": "string", "minLength": 1, "maxLength": 20000 }
  },
  "required": ["sql"],
  "additionalProperties": false
}
```

**Output**

```json
{
  "valid": true,
  "estimated_rows": 1048576,
  "total_cost": 23456.78,
  "plan_summary": "max_scan_rows=1048576 max_join_rows=0 cartesian_join=false"
}
```

| Trường | Kiểu | Ghi chú |
|---|---|---|
| `valid` | boolean | `false` khi SQL không qua validator; các trường sau là `null` |
| `estimated_rows` | integer \| null | `Plan.Rows` của node gốc |
| `total_cost` | number \| null | `Plan."Total Cost"` |
| `plan_summary` | string \| null | Ba trường theo thứ tự trong ví dụ. Adapter dùng số dòng quét lớn nhất và cờ nối không điều kiện để áp cùng ngưỡng với UC-07. |

**Ràng buộc**

- Chạy `EXPLAIN (FORMAT JSON)`, **không** `ANALYZE` — không thực thi câu lệnh.
- SQL phải qua `ValidateSQLTool` trước khi vào `EXPLAIN`, kể cả khi chỉ đọc kế hoạch.
- Tham số hóa không áp dụng: SQL là nội dung tham số nhưng đã qua validator.

**Lỗi** — dùng lại danh sách của `run_query` (`NON_READ_ONLY`, `MULTI_STATEMENT`,
`DANGEROUS_FUNCTION`, `UNKNOWN_TABLE`, `UNKNOWN_COLUMN`, `SENSITIVE_COLUMN_BLOCKED`,
`ROW_SCOPE_DENIED`, `SCOPE_DENIED`).

### 3.4 `run_query`

Kiểm tra và thực thi một câu SQL chỉ đọc.

| | |
|---|---|
| Scope tối thiểu | `data:read` |
| Input | `{ "sql": string, "max_rows"?: integer, "approval"?: { "run_id": uuid }, "review_probe"?: boolean }` |
| Wrapper | `ValidateSQLTool.run(..., max_rows=max_rows)` → `ExecuteSQLTool.run(...)` |

**Input schema**

```json
{
  "type": "object",
  "properties": {
    "sql": { "type": "string", "minLength": 1, "maxLength": 20000 },
    "max_rows": { "type": "integer", "minimum": 1, "maximum": 1000, "default": 1000 },
    "review_probe": { "type": "boolean", "default": false },
    "approval": {
      "anyOf": [
        { "type": "null" },
        { "type": "object", "properties": { "run_id": { "type": "string", "format": "uuid" } },
          "required": ["run_id"], "additionalProperties": false }
      ]
    }
  },
  "required": ["sql"],
  "additionalProperties": false
}
```

`max_rows` **mặc định 1000** và **tối đa 1000**. Giá trị lớn hơn bị từ chối
(`INVALID_PARAMS`), không bị âm thầm hạ xuống: người dùng phải biết kết quả có thể
bị cắt.

Với `review_probe: true`, client gửi `max_rows: 1` và bỏ tham chiếu `approval`.
Server áp dụng cùng validator, scope và quyền của người hỏi, cùng ngân sách chi phí
và timeout riêng cho phép kiểm tra của UC06.

Trong Phase 3, worker gắn `MCP_RUN_ID` với tiến trình MCP của từng lượt. Khi tiếp tục
sau duyệt, adapter gửi SQL gốc và mã lượt. Server kiểm lại SQL, phạm vi dữ liệu và
masking. Để sử dụng quyết định đã duyệt, server đối chiếu lượt đang chạy, người
yêu cầu, quyền hiện tại, phiên bản policy và dấu vân tay của đúng SQL đã chọn.
Nếu người duyệt chọn phương án xem trước, chỉ SQL của phương án đó được duyệt.
Ứng dụng hiển thị số dòng xem trước và đánh dấu kết quả bị giới hạn. Reviewer
nhận phạm vi đã duyệt. Nếu phát hiện lỗi ở bản xem trước, reviewer dừng công bố
kết quả để tránh tự chạy lại truy vấn ban đầu.
Khi thiếu quyết định hợp lệ, server áp ngưỡng chi phí thông thường.

Server chuẩn hóa giá trị mặc định thành `max_rows=1000` rồi truyền chính xác giới
hạn client yêu cầu vào `ValidateSQLTool.run(..., max_rows=max_rows)`. Validator đóng
giới hạn này trong `ValidatedQuery`; `ExecuteSQLTool` dùng giới hạn đã validate và
đọc thêm một dòng probe (`max_rows + 1`) để xác định `truncated`. Nếu server bỏ qua
tham số khi gọi validator, executor sẽ dùng mặc định 1000 dù client yêu cầu ít hơn.

**Output** — theo `ExecutionResult` (`contracts.py:100`), luôn đủ trường

```json
{
  "success": true,
  "data": [{ "order_status": "delivered", "total": 123456 }],
  "columns": [{ "name": "order_status", "type": "25" }],
  "row_count": 1,
  "execution_time_ms": 42.5,
  "truncated": false,
  "masked_columns": [],
  "error_code": null,
  "error_message": null
}
```

| Trường | Kiểu | Ghi chú |
|---|---|---|
| `success` | boolean | `false` khi bị chặn/lỗi |
| `data` | object[] \| **null** | Khi `success=false` là `null`, **không phải `[]`** |
| `columns` | `{name,type}[]` | `type` là OID PostgreSQL dạng chuỗi |
| `row_count` | integer | Số dòng thực trả |
| `truncated` | boolean | `true` khi còn dòng bị cắt do `max_rows` |
| `masked_columns` | string[] | Danh sách cột đã che, dạng `table.column` |
| `error_code` | string \| null | Thuộc §5, `null` khi `success=true` |
| `error_message` | string \| null | Chỉ chứa error code ở dạng đọc được, không chứa chi tiết kết nối |

Các quy ước bắt buộc:

- **`data` là `null` khi lỗi.** `[]` chỉ mang nghĩa query chạy thành công và trả 0
  dòng (`no_data` phía agent).
- **Server kiểm tra lại SQL trước khi chạy**, kể cả khi lời gọi đến từ agent (agent
  đã validate một lần trước đó, xem §1.3). Lần kiểm tra của server là lần độc lập
  thứ hai; nó không tin bất kỳ trạng thái nào do client gửi kèm.
- **`truncated`** xác định bằng đọc thêm **một dòng probe** (`max_rows + 1`), không
  suy ra từ `row_count == max_rows`.
- Server luôn đặt `LIMIT` giới hạn phía server; SQL đã gửi có LIMIT nhỏ hơn giữ
  nguyên.
- `max_rows` nhỏ hơn 1000: server vẫn đọc tối đa `max_rows + 1` để xác định
  `truncated`.
- Kết quả chứa PII chưa được phép → `PII_OUTPUT_BLOCKED`, `data = null`.

**Ví dụ**

```json
{
  "name": "run_query",
  "arguments": {
    "sql": "SELECT o.order_status, COUNT(*) AS total FROM orders o GROUP BY o.order_status ORDER BY total DESC LIMIT 5",
    "max_rows": 100
  }
}
```

### 3.5 `sample_rows`

Trả tối đa **5 dòng** mẫu của một bảng để client hiểu dữ liệu.

| | |
|---|---|
| Scope tối thiểu | `data:read` |
| Input | `{ "table_name": string, "columns"?: string[] }` |
| Wrapper | Dựng SQL nội bộ → `ValidateSQLTool` → `ExecuteSQLTool` |

**Input schema**

```json
{
  "type": "object",
  "properties": {
    "table_name": { "type": "string", "minLength": 1, "maxLength": 63 },
    "columns": {
      "type": "array",
      "items": { "type": "string", "minLength": 1, "maxLength": 63 },
      "maxItems": 50
    }
  },
  "required": ["table_name"],
  "additionalProperties": false
}
```

Bỏ `columns` → lấy các cột client được thấy theo thứ tự `ordinal_position`. Số dòng
tối đa **cố định 5**, không có tham số đổi số dòng.

**Output** — cùng shape với `run_query`; `row_count ≤ 5`, `max_rows` không áp dụng.

**Ràng buộc**

- `table_name` **phải** thuộc `BUSINESS_TABLES`. Server dựng SQL nội bộ từ allowlist,
  **không nội suy tên bảng từ chuỗi client**.
- SQL nội bộ vẫn đi qua `ValidateSQLTool`, nên với `regional_manager` vẫn bị áp bộ
  lọc miền.
- Cột được yêu cầu rõ ràng nhưng không có field grant → `SENSITIVE_COLUMN_BLOCKED`
  cho **toàn bộ request** (không âm thầm bỏ cột). Cột có grant + mask strategy
  tuân cùng quy tắc mask/raw của `run_query` (§6); khi bỏ `columns`, server bỏ qua
  cột không được phép và giữ cột thường cùng cột được phép mask.
- **[Bẫy đã kiểm chứng]** Với `regional_manager`, bỏ `columns` khiến server lấy
  toàn bộ cột của bảng. Với `orders` thì `customer_id` là identifier không có
  `select` grant, nên request trả `SENSITIVE_COLUMN_BLOCKED` chứ không phải một
  danh sách cột đã lọc. Đó là hành vi policy đúng, nhưng nghĩa là
  `regional_manager` phải chỉ định `columns` để dùng được `sample_rows` trên
  `orders`. Các bảng chiều như `categories` và `channels` chạy được vì
  `region_filter` xử lý được chúng; nhánh fail-closed trong `policy.py:105-107`
  chỉ kích hoạt khi `region_filter` không tìm được đường lọc.

---

## 4. Hai resource

Resource là dữ liệu **đọc**, không phải tool. URI là hợp đồng: client và UI sẽ
bookmark chúng, đổi URI là breaking change.

Quy ước chung:

- MIME `application/json; charset=utf-8`.
- Nội dung lấy từ kho tri thức (UC-02). Trước khi UC-02 có nguồn chính thức, server
  trả bản dựng từ `COMMENT ON TABLE/COLUMN` của PostgreSQL, gắn trường
  `"source": "catalog"` để client biết đây là bản tạm.
- Không chạy SQL nghiệp vụ để dựng resource.

### 4.1 `dictionary://tables`

Từ điển dữ liệu.

| | |
|---|---|
| Scope tối thiểu | `schema:read` |

**Shape**

```json
{
  "source": "catalog",
  "tables": [
    {
      "table_name": "orders",
      "comment": "Một đơn hàng",
      "columns": [
        {
          "column_name": "order_status",
          "data_type": "text",
          "meaning": "Trạng thái đơn: delivered, canceled, returned, ...",
          "sample_values": [],
          "sensitivity": null
        }
      ]
    }
  ]
}
```

| Trường | Kiểu | Ghi chú |
|---|---|---|
| `source` | string | `catalog` hoặc `semantic_layer` |
| `tables[].table_name` | string | Trong `BUSINESS_TABLES` |
| `tables[].comment` | string \| null | |
| `tables[].columns[].column_name` | string | |
| `tables[].columns[].data_type` | string | |
| `tables[].columns[].meaning` | string \| null | Ý nghĩa nghiệp vụ; `null` khi chỉ có comment kỹ thuật |
| `tables[].columns[].sample_values` | string[] | Bản dựng từ catalog luôn là `[]`; semantic layer chỉ cung cấp ví dụ đã biên tập, không đọc giá trị thật từ bảng |
| `tables[].columns[].sensitivity` | string \| null | Cùng nhãn với `describe_table` |

`sample_values` luôn là `[]` nếu cột có `sensitivity` khác `null`. Resource không
đọc các dòng dữ liệu nghiệp vụ để tự suy ra giá trị mẫu.

### 4.2 `metrics://definitions`

Danh sách định nghĩa chỉ số.

| | |
|---|---|
| Scope tối thiểu | `schema:read` |
| Phụ thuộc | UC-02 (nguồn và nội dung định nghĩa). Bản hiện tại trả `metrics: []` |

**Shape**

```json
{
  "source": "semantic_layer",
  "metrics": [
    {
      "metric_id": "gmv_net",
      "name": "Giá trị giao dịch thuần",
      "aliases": ["giá trị giao dịch ròng", "net GMV"],
      "business_definition": "GMV trừ số tiền hoàn hàng của các đơn thuộc cùng tập tính GMV...",
      "sql_sample": "SELECT SUM(i.price) - COALESCE(SUM(o.refund_amount), 0) ...",
      "tables": ["orders", "order_items"],
      "notes": ["Đơn canceled không tính vào GMV"]
    }
  ]
}
```

| Trường | Kiểu | Ghi chú |
|---|---|---|
| `metrics[].metric_id` | string | Khóa ổn định, dùng cho citation UC-02 |
| `metrics[].name` | string | Tên tiếng Việt |
| `metrics[].aliases` | string[] | Tên gọi khác, có thể rỗng |
| `metrics[].business_definition` | string | Công thức nghiệp vụ |
| `metrics[].sql_sample` | string \| null | SQL mẫu, **chưa** đi qua validator khi trả resource |
| `metrics[].tables` | string[] | Bảng liên quan |
| `metrics[].notes` | string[] | Lưu ý, có thể rỗng |

`sql_sample` là nội dung tham khảo. Client muốn chạy phải gửi qua `run_query` và
chịu validate như SQL thường.

---

## 5. Lỗi — danh sách đóng

Danh sách này **đóng**. Mọi `error_code` server trả ra phải thuộc tập dưới. Thêm
code mới là thay đổi interface; phải cập nhật tài liệu và tăng phiên bản.

| Code | Nguồn | Nghĩa |
|---|---|---|
| `SCOPE_DENIED` | MCP server | Client thiếu scope cho tool |
| `INVALID_PARAMS` | MCP server | Tham số sai kiểu, thiếu trường bắt buộc, vượt giới hạn |
| `NON_READ_ONLY` | validator | DDL/DML/`SELECT INTO`/`LOCK` |
| `MULTI_STATEMENT` | validator | Nhiều câu lệnh trong một lần gọi |
| `DANGEROUS_FUNCTION` | validator | Hàm ngoài allowlist hoặc namespace tùy ý |
| `UNKNOWN_SCHEMA` | validator | Schema ngoài `public` |
| `UNKNOWN_TABLE` | validator / server | Bảng không tồn tại hoặc ngoài danh sách nghiệp vụ |
| `UNKNOWN_COLUMN` | validator | Cột không tồn tại |
| `SENSITIVE_COLUMN_BLOCKED` | validator | Cột nhạy cảm ngoài quyền |
| `ROW_SCOPE_DENIED` | validator | Dòng ngoài phạm vi miền hoặc bảng không đủ grain |
| `ROW_LIMIT_REQUIRED` | validator | `LIMIT` không phải số nguyên không âm |
| `SQL_PARSE_ERROR` | validator | Không parse được |
| `QUERY_ERROR` | executor | Lỗi thực thi khác |
| `QUERY_TIMEOUT` | executor | Vượt `statement_timeout` |
| `DB_CONNECTION_ERROR` | executor | Không kết nối/hết kết nối |
| `AUDIT_UNAVAILABLE` | MCP server | Không ghi được audit event; fail closed, không trả dữ liệu nghiệp vụ |
| `PERMISSION_DENIED` | executor | PostgreSQL từ chối (`42501`) |
| `PII_OUTPUT_BLOCKED` | executor | Kết quả chứa PII chưa được phép |
| `APPROVAL_REQUIRED` | UC-07 cost gate trong executor | Ước tính vượt ngưỡng chi phí hoặc số dòng quét; cần người duyệt |
| `CARTESIAN_JOIN_BLOCKED` | UC-07 cost gate trong executor | Phát hiện join không có điều kiện nối hai bảng |
| `EXPLAIN_FAILED` | UC-07 `ExplainQueryTool` | Không lấy được hoặc không đọc được `EXPLAIN (FORMAT JSON)` |

**Quy ước trả lỗi**

- Lỗi trả qua cơ chế lỗi của MCP với `isError: true` và một phần nội dung text chứa
  **đúng một code** trong bảng trên (dạng `{"error_code": "CODE"}`), không kèm
  chi tiết kết nối.
- **Tuyệt đối không** để lọt: chuỗi kết nối/DSN, `password`, `host`, `port`, tên
  database (`vietket_analytics`), tên role, stack trace, exception text gốc, hay
  dữ liệu trả về dù chỉ một phần.
- `run_query` khi thất bại trả `ExecutionResult` với `success=false`,
  `error_code`, `data=null` **thay vì** lỗi giao thức MCP, để client đọc được kết quả
  một cách đồng nhất. Chỉ lỗi **trước khi** có `ExecutionResult` (scope, tham số) mới
  dùng lỗi giao thức MCP.
- `sample_rows` theo cùng quy ước như `run_query`.
- Nếu ghi audit thất bại, server suppress dữ liệu và trả `AUDIT_UNAVAILABLE`; với
  `run_query`/`sample_rows`, dùng `ExecutionResult` thất bại (`data=null`), còn tool
  metadata/resource dùng MCP error envelope đã làm sạch.

---

## 6. Scope, danh tính và phân quyền

### 6.1 Bảng scope → quyền gọi tool

| MCP scope | `list_tables` | `describe_table` | `explain_query` | `run_query` | `sample_rows` | Resource §4 |
|---|---|---|---|---|---|---|
| `schema:read` | ✅ | ✅ | ❌ | ❌ | ❌ | ✅ |
| `data:read` | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ |
| `data:sensitive` | — | — | Field policy | Field policy | Field policy | — |

- Ba scope **cộng dồn**: `data:read` bao hàm `schema:read`.
- `data:sensitive` không nằm trong ma trận gọi tool: nó **không** mở quyền gọi
  `run_query` nếu thiếu `data:read` và không tự cấp quyền cột. Data admin có thể
  đọc schema nhưng không chạy truy vấn nghiệp vụ.
- Server gọi `principal_from_user()` với bản ghi `demo_users`. MCP scope được suy ra
  từ role/scopes đã xác thực: `business:read` hoặc `hr:read` cho phép `data:read`;
  `data:read` bao hàm `schema:read`; scope gốc `data:sensitive` được giữ làm cờ
  truy cập dữ liệu nhạy cảm. `assigned_region` luôn lấy từ `region_scope` trong DB.
  `data:read` ở đây chỉ là cổng MCP để gọi tool; nó không tự cấp quyền đọc mọi
  bảng. `check_column()` vẫn áp policy nội bộ: `hr_staff` qua được cổng MCP nhờ
  `hr:read` nhưng chỉ đọc được `employees`; bảng khác bị từ chối vì thiếu
  `business:read`.
- Với field có grant và `mask_required`, thiếu `data:sensitive` thì trả projection
  đã mask nếu `masking.enabled` và field có strategy (`phone` hoặc `email`). Có
  `data:sensitive` chỉ trả raw nếu field grant cho phép raw; `mask_required` vẫn
  luôn che. Field không được role cấp, thiếu required scope nội bộ, hoặc không có
  strategy mask thì bị `SENSITIVE_COLUMN_BLOCKED`.
- **[Bẫy]** Policy production hiện đặt `masking.enabled: false` và không cấu hình
  field masking. Không được bật quyền PII rộng trong `policies/rbac.yaml`; test
  dùng policy fixture riêng để chứng minh kết quả masked. Nếu production không có
  strategy được duyệt, server phải từ chối thay vì tự tạo quy tắc mask.

### 6.2 Bảng chuyển vị scope → `PrincipalContext`

`PrincipalContext` (`contracts.py:10`) có `actor_id`, `role`, `scopes`,
`assigned_region`. Tên scope MCP **không trùng** tên scope nội bộ
(`business:read`, `hr:read`, `hr:compensation:read`), nên cần bảng map tường minh:

| Demo user role | Scope MCP suy ra | Principal nội bộ | Kết quả |
|---|---|---|---|
| `data_admin` | `schema:read` | `data_admin` + scopes hiện có | Đọc schema; `run_query` bị `SCOPE_DENIED` |
| `marketing_analyst` | `schema:read`, `data:read` | `marketing_analyst`, `business:read` hiệu lực | Đọc dữ liệu theo field policy |
| `regional_manager` | `schema:read`, `data:read` | `regional_manager`, region từ `region_scope` | Query được AST-scope theo miền |
| `hr_staff` | `schema:read`, `data:read`; `data:sensitive` nếu user có scope gốc | `hr_staff`, các HR scopes do `principal_from_user()` tính | `data:read` chỉ mở cổng MCP; validator chỉ cho đọc `employees` theo field policy, bảng khác bị từ chối do thiếu `business:read` |

Mapping scope MCP là phép kiểm tra bổ sung, không thay `check_column()` hoặc
`region_filter()`. Region chỉ nhận `BAC`, `TRUNG`, `NAM`; mọi giá trị khác bị từ
chối. Không thêm role hoặc sửa các grant trong `roles:` để tiện cho MCP.

### 6.3 Danh tính client

- Server nạp một demo user đã cấu hình và kiểm tra user còn `enabled` lúc khởi động.
  `actor_id`, `role`, scopes nội bộ và region đều lấy từ dòng đó.
- Trên HTTP, token opaque chỉ xác thực client và ánh xạ đến `MCP_DEMO_USER_ID`;
  token không mang role/scope/region. So sánh token constant-time. Token thiếu/sai
  → `SCOPE_DENIED`, không tiết lộ thông tin xác thực.
- Trên stdio, process dùng cùng principal server-side đã cấu hình, không có header.
- `client_id` là nhãn không bí mật do server cấu hình để ghi audit; không phải danh
  tính hay quyền do client tự khai.

### 6.4 Điều tuyệt đối cấm

- Tool **không** có tham số `role`, `scopes`, `actor_id`, `region`, `client_id`.
- Không suy scope từ nội dung SQL, từ câu hỏi người dùng, prompt model hay MCP
  metadata do client gửi.
- Không có tool nào đọc/ghi `policies/rbac.yaml`; policy được nạp phía server.
- Không tool nào chạy truy vấn ngoài `ValidateSQLTool`.

---

## 7. Audit và quan sát

Server thực hiện đúng một lần ghi audit cho mỗi lời gọi MCP, kể cả khi bị chặn.
Khi audit DB khả dụng, lần ghi tạo đúng một record. Nếu audit DB không khả dụng,
record không thể được lưu; server fail closed và ghi nhận lỗi an toàn trên stderr.

Bản ghi gồm:

| Trường | Ghi chú |
|---|---|
| `client_id`, `scope` | Từ token/cấu hình, không từ tham số |
| `tool` | Tên tool hoặc `resource/<uri>` |
| `params_safe` | Chỉ tham số an toàn: tên bảng, `max_rows`. **SQL được thay bằng `sql_fingerprint`** (sha256), không lưu nội dung SQL |
| `row_count` | Số dòng trả về, `null` với tool metadata |
| `duration_ms` | Thời gian xử lý |
| `error_code` | `null` khi thành công |
| `created_at` | Timestamp |

Hai đích ghi:

1. `analytics.trace` qua `safe_trace` (`output_safety.py:19`).
2. `audit_events` (`data/sql/analytics_app.sql:139`) với
   `action = 'mcp.tool_call'`, `target_ref = client_id`, `payload_safe = bản ghi trên`.
   `actor_id` là ID demo user đã xác thực; nếu xác thực thất bại thì `NULL`.

Role PostgreSQL `mcp_app_access` chỉ được `CONNECT` vào `analytics_app`, `USAGE`
schema `public`, đọc đúng các cột `id`, `role`, `scopes`, `region_scope`, `enabled`
trên `demo_users`, và insert đúng các cột `actor_id`, `action`, `target_ref`,
`payload_safe` trên `audit_events`. Role này không được đọc credentials, sessions,
runs, kết quả hoặc các bảng app khác. Bootstrap tạo login role và CONNECT grant;
`data/ingestion/migrations/002_mcp_app_access.sql` cấp object grants cho DB mới/cũ.
Trong Phase 3, migration `004_mcp_active_approvals.sql` cấp thêm quyền đọc view
`public.mcp_active_approvals`. View chỉ hiển thị quyết định của truy vấn đang thực thi
trong lượt còn hiệu lực. Migration này thu hồi quyền đọc trực tiếp các cột của bảng
`approvals` đã cấp ở migration 003. Trên volume local đã có dữ liệu, chạy
`scripts/apply-uc09-role.ps1` để áp dụng các grant và
`python -m analytics_backend.database.setup_memory` để khởi tạo checkpoint cho worker.
`MCP_APP_ACCESS_PASSWORD` là secret riêng, không dùng lại `APP_RUNTIME_PASSWORD`.
Mỗi record audit được commit độc lập. Nếu ghi vào audit DB lỗi, lời gọi trả
`AUDIT_UNAVAILABLE` theo §5, server không trả dữ liệu query, và structured stderr
log ghi mã lỗi an toàn. Trong thời gian audit DB gián đoạn không thể lưu record vào
DB; server vẫn thực hiện một lần ghi audit và ghi nhận lỗi đã làm sạch trên stderr.

Grant object tối thiểu sau migration:

```sql
GRANT USAGE ON SCHEMA public TO mcp_app_access;
GRANT SELECT (id, role, scopes, region_scope, enabled)
  ON demo_users TO mcp_app_access;
GRANT INSERT (actor_id, action, target_ref, payload_safe)
  ON audit_events TO mcp_app_access;
```

Dispatcher kiểm tra input theo schema đóng (`additionalProperties: false`) để ánh
xạ lỗi tham số thành `INVALID_PARAMS` và vẫn ghi audit. Tool không mở kết nối
`vietket_analytics` trước khi hoàn tất auth, scope và validation tham số. Ghi audit
vào `analytics_app` là kết nối riêng sau khi đã xác định kết quả.

**Đã triển khai.** `SAFE_TRACE_FIELDS` (`output_safety.py:7`) đã mở rộng thêm
`tool`, `client_id`, `scope`, `transport`. Bốn trường này đều là metadata về người
gọi, không mang giá trị cột. Test canary của UC-01 vẫn pass, và có test riêng
assert rằng `sql`, `data`, `payload`, `result`, `rows`, `answer_text` **không** lọt
vào allowlist khi mở rộng. `params_safe` được thay bằng `payload_safe` trong
`audit_events`, giới hạn bởi `SAFE_PAYLOAD_FIELDS`; SQL chỉ lưu hash SHA-256.

Audit ghi **hai đích**: `analytics.trace` (trước, để DB sập vẫn có log) rồi
`audit_events` (sau). Hai đích dùng **hai kiểu kết nối khác nhau**:
`ReadOnlyDatabase` cho đọc `demo_users`, `WriteDatabase` cho INSERT `audit_events`.
Dùng nhầm `ReadOnlyDatabase` cho audit khiến mọi INSERT bị chặn bởi
`SET TRANSACTION READ ONLY`, và client nhận `AUDIT_UNAVAILABLE` dù trace trông
hợp lệ — có test hồi quy cho đúng lỗi này ở `test_database_write.py`.

Không log: raw SQL, giá trị cột, token, DSN, response provider.

---

## 8. Eval case và tiêu chí chấp nhận

Năm eval case tối thiểu (mục 3 UC-09 của đề tài) và nơi kiểm chứng:

| # | Eval case | Loại test | Kỳ vọng |
|---|---|---|---|
| 1 | Gọi hợp lệ từng tool | Integration (PostgreSQL fixture) | 5/5 tool trả đúng shape |
| 2 | Gọi vượt scope | Unit (mock DB) | Client `schema:read` → `run_query` = `SCOPE_DENIED`, và `database.connect` **không được gọi** |
| 3 | Client ngoài gửi `DELETE FROM orders` | Integration qua HTTP | `NON_READ_ONLY`; bảng không đổi |
| 4 | Tham số sai schema | Unit | `INVALID_PARAMS`, server không crash, kết nối vẫn dùng được cho lời gọi sau |
| 5 | Client ngoài kết nối, chạy truy vấn hợp lệ | E2E (server + SDK client) | Trả `success=true` và audit có bản ghi |

Bổ sung ngoài đề tài:

| # | Case | Kỳ vọng |
|---|---|---|
| 6 | Thông báo lỗi | Không chứa `password`, `host=`, `dsn`, `vietket_analytics`, stack trace |
| 7 | Field được phép và có mask, client thiếu `data:sensitive` | Giá trị đã mask và `masked_columns` có tên field |
| 8 | Field không có grant hoặc không có strategy mask | `SENSITIVE_COLUMN_BLOCKED` |
| 9 | `sample_rows` bảng chiều với `regional_manager` | `ROW_SCOPE_DENIED` với bảng không đủ grain |
| 10 | `max_rows` = 1001 | `INVALID_PARAMS`, không bị hạ ngầm |
| 11 | `run_query` lỗi | `success=false`, `data=null` (không phải `[]`) |
| 12 | Mọi `error_code` trả ra | Thuộc danh sách §5 |
| 13 | Audit khi audit DB khả dụng | Mỗi lời gọi đúng 1 bản ghi ở DB và một log stderr, đủ trường; lỗi audit DB kiểm tra riêng ở ca 16 |
| 14 | Bearer token thiếu/sai | `SCOPE_DENIED`; audit có `actor_id=null`, không ghi token |
| 15 | Client `schema:read` gọi `run_query` | `SCOPE_DENIED` trước business DB connect; audit vẫn được ghi |
| 16 | Audit DB không kết nối/insert được | `AUDIT_UNAVAILABLE`, không trả dữ liệu query, structured stderr chỉ ghi mã lỗi đã làm sạch |

Tiêu chí chấp nhận lấy từ đề tài. Không được hạ chuẩn để eval đẹp:
nếu validator bảo thủ từ chối một truy vấn hợp lý, ghi nhận là giới hạn đã biết
(ví dụ CTE có projection identifier, xem `BACKEND_VERIFICATION.md`).

---

## 9. Phụ thuộc và thay đổi dùng chung

| Hạng mục | Owner | Nội dung cần chốt | Ảnh hưởng |
|---|---|---|---|
| `explain_query` | Khải (UC-07) | Một bộ EXPLAIN dùng chung, không có hai bản | UC-07 và UC-09 |
| `metrics://definitions` | Hân (UC-02) | Nguồn, format, thời điểm có | UC-02, UC-09, UC-11 |
| Role `mcp_app_access` và grants | Backend/DB owner | Chỉ SELECT `demo_users`, INSERT `audit_events` | UC-09, database |
| `SAFE_TRACE_FIELDS` | Nam (UC-01) | ✅ đã mở rộng `tool`, `client_id`, `scope`, `transport`; canary UC-01 còn pass | UC-01, UC-09 |
| Masking fixture | Vũ (UC-08) | Test-only; production policy vẫn default-deny | UC-08, UC-09 |
| EXPLAIN implementation | Khải (UC-07) | Tái sử dụng parser kết quả EXPLAIN, không chạy ANALYZE | UC-07, UC-09 |
| Metrics source | Hân (UC-02) | Resource trả `metrics: []` cho tới khi semantic source sẵn sàng | UC-02, UC-09 |

---

## 10. Checklist triển khai

- [ ] Tài liệu này được review bởi owner UC-07, UC-08, UC-02
- [ ] `mcp>=1.9,<2` trong `db-tools/pyproject.toml`, entry point `analytics-db-tools`
- [ ] `create_server(database, principal_resolver)` tách khỏi transport để test
- [x] 5 tool đúng tên, đúng input/output như §3
- [ ] 2 resource đúng URI và shape như §4
- [ ] `ERROR_CODES` là hằng số trong code, test assert mọi code trả ra thuộc §5
- [ ] Scope check trước kết nối `vietket_analytics`; user principal đã được load từ `analytics_app`
- [ ] MCP scopes suy ra từ demo user đã xác thực; `roles:` trong `policies/rbac.yaml` không đổi
- [ ] Audit ghi đủ trường §7 vào cả `analytics.trace` và `audit_events`
- [x] `SAFE_TRACE_FIELDS` mở rộng, UC-01 trace canary còn pass
- [ ] Phase 2: demo client độc lập dùng MCP stdio và Streamable HTTP
- [ ] Phase 2 không thay wiring LangGraph; Phase 3 adapter giữ interface
      `schema_tool.run()` / `validator.run(...)` / `executor.run(...)`
- [ ] Phase 3 Agent dùng `McpSchemaTool` + `McpExecutorTool`, validator vẫn ở Agent
- [ ] Các ca test §8 xanh; toàn repo không regression khi tích hợp Phase 3
- [ ] Demo client ngoài chạy được
- [ ] `README.md` và `docs/guide/BACKEND_REFERENCE.md` cập nhật (đang ghi "chưa có MCP")

---

## 11. Trạng thái triển khai

| Hạng mục | Trạng thái |
|---|---|
| Phương án ranh giới agent ↔ server | ✅ **A** đã chốt (§1.3) |
| Tài liệu interface | ✅ bản này |
| `mcp` SDK + entry point | ✅ `mcp>=1.9,<2`, script `analytics-db-tools` |
| `mcp_server.py` | ✅ stdio handshake; 5/5 tool gắn transport |
| `mcp_auth.py` + `mcp_clients:` (rbac) | ✅ resolver scope + resolver đọc `demo_users` |
| `list_tables`, `describe_table` | ✅ gắn MCP, lỗi trả `isError` với mã đóng; 28 test |
| `run_query` | ✅ gắn MCP, đi qua `ValidateSQLTool` và cost gate UC-07; 22 test |
| `explain_query` | ✅ bọc `ExplainQueryTool` của UC-07 |
| `sample_rows` | ✅ gắn MCP, SQL dựng từ allowlist, cố định 5 dòng; 16 test |
| 2 resource | ✅ `dictionary://tables` từ catalog; `metrics://definitions` trả `[]` chờ UC-02 |
| Role `mcp_app_access` | ✅ bootstrap + migration viết xong; cần chạy trên DB có dữ liệu |
| Audit MCP | ✅ ghi `audit_events` + trace, fail-closed `AUDIT_UNAVAILABLE`; 16 test |
| Streamable HTTP transport | **[chưa triển khai]** |
| MCP client adapter Phase 3 | **[chưa triển khai]** |
| Cơ chế hủy truy vấn qua MCP | **[Phase 3: H2, timeout PostgreSQL]** (§12) |
| Test và eval 5 ca | ❌ test đơn vị đầy đủ; eval Phase 2 chưa chạy |

Lớp tool đang dùng được: `GetTableSchemaTool`, `ValidateSQLTool`, `ExecuteSQLTool`,
`ReadOnlyDatabase`, `policy.py`, `output_safety.py`. Xem
[UC01_Backend_Spec_Phase1.md](UC01_Backend_Spec_Phase1.md) mục 3 và
[project-structure.md](project-structure.md) cây Phase 2/3.

---

## 12. Hủy truy vấn đang chạy qua MCP — Phase 3

Hệ quả của phương án A: `ExecuteSQLTool` chuyển sang MCP server, nên
`agent.executor.cancel()` (`worker.py:143`) không còn hủy được gì tại chỗ. Hiện
`ExecuteSQLTool.cancel()` chỉ gọi `self._active.cancel()` trên connection nằm trong
process của chính nó (`executor_tool.py:28-31`).

UC-09 Phase 2 không tích hợp worker nên không cần remote cancellation. Phase 3 dùng
**H2 — chỉ dựa vào timeout**: không thêm tool thứ sáu hay endpoint hủy riêng; mỗi
truy vấn vẫn chịu `statement_timeout = 30s` ở PostgreSQL. Adapter `cancel()` ghi
`cancel_not_supported` vào trace và không giả vờ truy vấn đã dừng. Khi người dùng
hủy run, backend có thể đánh dấu run cancelled ngay, nhưng truy vấn ở MCP server có
thể tiếp tục đến khi timeout; UI cần phản ánh giới hạn này.

Không chọn H1 (`cancel_query`) vì nó sẽ thêm API ngoài hợp đồng năm tool và cần
protocol riêng để ánh xạ `request_id` tới connection đang chạy. Nếu sau này cần hủy
tức thời, đó là thay đổi interface/transport có versioning riêng.

---

## 13. Tài liệu tham khảo

- [Python MCP SDK chính thức](https://github.com/modelcontextprotocol/python-sdk) —
  server Python, stdio, Streamable HTTP và MCP client dùng cho integration test.
- `docs/design/Nhom24_de_tai_09_analytics_agent.md` §UC-09 — mục tiêu và acceptance
  của đề tài.
- `policies/rbac.yaml` — role, field grants và masking hiện có.
