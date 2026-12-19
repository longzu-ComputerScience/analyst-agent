# Cấu hình PostgreSQL Docker và MCP server để test UC

Tài liệu dành cho thành viên chuẩn bị hoặc bổ sung môi trường PostgreSQL–MCP trên Windows: điền thông tin kết nối, cập nhật role/grant, chọn user và kiểm tra MCP trước khi test UC. Các bước kiểm tra kết nối dưới đây không gọi model.

## 1. Cấu trúc kết nối

```text
Client MCP / test UC09
    | stdio: khởi động tiến trình Python
    v
analytics_db_tools.mcp_server
    +--> vietket_analytics : mcp_reader (đọc nghiệp vụ)
    +--> analytics_app     : mcp_app_access (danh tính, audit, approval)
                                 |
                       PostgreSQL trong Docker
```

PostgreSQL chạy trong Docker; MCP server là tiến trình Python riêng do client khởi động qua stdio. Không cần cài MCP vào PostgreSQL hoặc mở thêm cổng HTTP cho MCP. Có role tên `mcp_reader` chưa chứng minh client đang dùng giao thức MCP; cần gọi thử ở bước 6.

Backend/worker còn có đường gọi `db-tools` trực tiếp. Từng UC sử dụng đường kết nối theo triển khai của nó; MCP hoạt động không có nghĩa tất cả UC tự động chạy qua MCP.

## 2. Chuẩn bị Python và bổ sung `.env`

Mở PowerShell tại repository của mình, thay đường dẫn nếu clone ở nơi khác:

```powershell
$py = '.\_local\venv\Scripts\python.exe'
```

Nếu chưa có venv, tạo bằng Python 3.11 hoặc 3.12 đã cài:

```powershell
py -3.12 -m venv _local/venv
& $py -m pip install -e ./db-tools -e './backend[test]'
```

Tạo `.env` nếu chưa có:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\init-env.ps1
```

Script sinh mật khẩu cho môi trường mới; nếu `.env` đã có thì không sửa. Với môi trường cũ, giữ các giá trị đúng với PostgreSQL đang chạy và bổ sung khóa thiếu theo `.env.example`.

| Khóa MCP trong `.env` gốc | Cách điền |
| --- | --- |
| `POSTGRES_HOST` | Python trên Windows dùng `127.0.0.1` |
| `POSTGRES_PORT` | Cổng host Docker đang map, ví dụ `5433` |
| `MCP_READER_PASSWORD` | Mật khẩu hiện có của role `mcp_reader` |
| `MCP_APP_ACCESS_PASSWORD` | Mật khẩu hiện có của role `mcp_app_access` |
| `MCP_DEMO_USER_ID` | UUID user enabled trong `analytics_app.demo_users`, lấy ở bước 5 |

Ví dụ cấu trúc; không thay mật khẩu thật bằng chuỗi minh họa:

```dotenv
POSTGRES_HOST=127.0.0.1
POSTGRES_PORT=5433
MCP_READER_PASSWORD=<mật khẩu hiện có>
MCP_APP_ACCESS_PASSWORD=<mật khẩu hiện có>
MCP_DEMO_USER_ID=<UUID lấy từ DB của máy mình>
```

Bootstrap/ingestion còn cần các mật khẩu quản trị, migrator, loader và runtime trong `.env.example`; không chỉ tạo riêng năm khóa trên. Kiểm tra MCP ở đây không cần API key model/embedding.

`McpSettings` đọc `.env` và ưu tiên biến môi trường của tiến trình. Nếu sửa `.env` mà vẫn dùng giá trị cũ, kiểm tra biến môi trường trùng tên và khởi động lại phiên MCP. Không commit `.env` hoặc mật khẩu thật.

## 3. Khởi động PostgreSQL Docker

```powershell
docker compose config --quiet
docker compose up -d --wait postgres
docker compose ps postgres
Test-NetConnection 127.0.0.1 -Port 5433
```

Đổi cổng theo `POSTGRES_PORT` thực tế. Cần container healthy và TCP kết nối được; TCP mở chưa xác nhận mật khẩu, dữ liệu hay MCP đúng.

- Python trên Windows dùng `127.0.0.1:<POSTGRES_PORT>`.
- Tiến trình trong cùng mạng Compose dùng `postgres:5432`.
- Clone/pull Git không chuyển Docker volume, dữ liệu đã seed hoặc `.env` sang máy khác.

Volume mới chạy `docker/postgres/init/01-init.sql` để tạo DB/role. Volume cũ không chạy lại init SQL khi code hoặc `.env` thay đổi. Sửa mật khẩu trong `.env` không tự đổi mật khẩu role đang có trong PostgreSQL.

## 4. Chuẩn bị dữ liệu và cập nhật role/grant MCP

Máy mới cần chuẩn bị CSV, `INGESTION_SOURCE`, dependencies ingestion và mật khẩu demo user theo [Ingestion_data.md](Ingestion_data.md), rồi chạy từng bước:

```powershell
& $py -m data.ingestion check
& $py -m data.ingestion load
& $py -m data.ingestion validate
& $py -m data.ingestion seed-app
```

Dừng nếu một bước thất bại. `seed-app` tạo user ứng dụng, không thay thế load dữ liệu nghiệp vụ. Máy đã có dữ liệu hợp lệ không cần nạp lại chỉ để dùng MCP.

Với volume cũ thiếu `mcp_app_access` hoặc cần đồng bộ grant, sau khi đã có schema ứng dụng, chạy:

```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\apply-uc09-role.ps1
if ($LASTEXITCODE -ne 0) { throw 'Cập nhật role/grant MCP thất bại' }
```

Script tạo/cập nhật mật khẩu `mcp_app_access` theo `.env`, cấp CONNECT vào `analytics_app`, rồi áp migrations `002_mcp_app_access.sql` và `004_mcp_active_approvals.sql`. Script yêu cầu `MCP_APP_ACCESS_PASSWORD` gồm 48 ký tự hex thường theo định dạng `init-env.ps1`; mật khẩu quản trị/migrator trong `.env` phải khớp DB hiện tại.

Role này chỉ đọc các cột danh tính được phép, ghi audit và đọc view approval đang thực thi. Không cấp superuser hoặc toàn quyền DB cho MCP để giải quyết lỗi quyền.

Nếu thiếu quyền đọc nghiệp vụ của `mcp_reader`, đối chiếu [POSTGRESQL.md](POSTGRESQL.md): bảng cần được tạo bằng đúng migrator và nhận grant theo bootstrap. Script trên chỉ xử lý role ứng dụng `mcp_app_access`, không sửa mọi role.

Không dùng `docker compose down -v` để cập nhật quyền: lệnh đó xóa volume dữ liệu.

## 5. Lấy và lưu user mà MCP đại diện

Lấy UUID từ chính DB đã seed bằng role MCP, đồng thời kiểm tra mật khẩu và quyền đọc danh tính:

```powershell
$demoId = @'
import psycopg
from analytics_db_tools.mcp_config import McpSettings
settings = McpSettings.read()
with psycopg.connect(**settings.app_kwargs(), connect_timeout=5) as conn:
    row = conn.execute("SELECT id FROM demo_users WHERE enabled AND role='marketing_analyst' LIMIT 1").fetchone()
    if row is None:
        raise SystemExit('Chưa có marketing_analyst enabled; cần seed-app')
    print(row[0])
'@ | & $py -X utf8 -
if ($LASTEXITCODE -ne 0) { throw 'Chưa lấy được user MCP' }
$env:MCP_DEMO_USER_ID = "$demoId".Trim()
Write-Host "MCP_DEMO_USER_ID=$env:MCP_DEMO_USER_ID"
```

Để dùng lâu dài, mở `.env` và cập nhật dòng `MCP_DEMO_USER_ID=` bằng UUID vừa lấy. Không thêm nhiều dòng trùng khóa. Biến `$env:MCP_DEMO_USER_ID` trên chỉ có hiệu lực trong terminal hiện tại; lưu vào `.env` để phiên sau vẫn có cấu hình.

Không copy UUID máy người khác nếu DB của mình không có user đó. Khi test vai trò khác, chọn UUID đúng user rồi tạo phiên MCP mới. Các test scope UC09 còn cần user `data_admin` đã seed. Đổi UUID không tự cấp thêm quyền cho user.

## 6. Gọi thử qua client MCP

```powershell
& $py -X utf8 scripts/mcp_client_demo.py --sql 'SELECT region_name FROM regions LIMIT 3'
```

Client tự khởi động MCP server qua stdio. Mong đợi:

- Discovery thấy 5 tools: `list_tables`, `describe_table`, `run_query`, `explain_query`, `sample_rows`.
- Resources có `dictionary://tables` và `metrics://definitions`.
- `list_tables`, `describe_table(orders)` và `run_query` đều in `[ok]`.
- `run_query` có `success: true`, trả dữ liệu vùng đã seed.

Đọc kết quả từng tool, không chỉ dựa vào exit code của script demo. `-X utf8` tránh lỗi in tiếng Việt `UnicodeEncodeError` trên Windows. Bước này không gọi model.

Nếu viết client MCP riêng, dùng các thông số khởi chạy dưới đây. Đây là thông số stdio chung, không phải định dạng file cấu hình riêng của một ứng dụng:

| Thuộc tính | Giá trị |
| --- | --- |
| Command | Đường dẫn tuyệt đối tới `_local\venv\Scripts\python.exe` |
| Arguments | `-X utf8 -m analytics_db_tools.mcp_server` |
| Working directory | Thư mục gốc repository |
| Environment | `PROJECT_ROOT` là đường dẫn tuyệt đối tới repository; có thể ghi đè các khóa ở bước 2 |

`PROJECT_ROOT` giúp server chọn đúng `.env` khi client chạy từ thư mục khác. Giữ mật khẩu trong `.env` local, không đưa vào command arguments hoặc file cấu hình được commit.

## 7. Test UC sau khi MCP hoạt động

Kiểm tra MCP/UC09 với DB Docker đã seed, không gọi model:

```powershell
& $py -m pytest -q tests/test_uc09_eval.py tests/test_mcp_timeout.py -rs --tb=short
```

Test tự khởi động MCP server khi cần. Các bộ offline độc lập:

```powershell
& $py -m pytest -q -m 'not postgres'
npm.cmd --prefix frontend test
& $py -m evals.uc03.runner --mode offline
& $py -m evals.uc06.runner --mode offline
& $py -m evals.uc08.runner --mode offline
& $py -m evals.uc11.runner --mode offline
```

PowerShell không tự dừng khi chương trình trả exit code khác 0; kiểm tra kết quả từng lệnh. Đọc lý do `skipped` với `-rs`: ca skip vẫn là ca chưa kiểm chứng.

PostgreSQL–MCP sẵn sàng không thay thế cấu hình riêng của từng UC. Các luồng dùng model/embedding, worker hoặc dịch vụ khác vẫn cần cấu hình tương ứng.

### Toàn bộ integration cần thêm cụm test riêng

`pytest -m postgres` còn có fixture tạo DB/role và có test thay đổi mật khẩu role. Cấu hình `UC01_TEST_ADMIN_DSN` tới cụm test riêng có CREATE DATABASE/ROLE; không trỏ vào cụm dữ liệu Docker đang sử dụng. Xem [BACKEND_REFERENCE.md](BACKEND_REFERENCE.md), phần test PostgreSQL.

Ví dụ khi đã có cụm test ở cổng 55454 với tài khoản `test_admin`:

```powershell
$env:UC01_TEST_ADMIN_DSN = 'host=127.0.0.1 port=55454 user=test_admin dbname=postgres'
```

Trên cụm test mới, tạo role mà migration yêu cầu trước khi chạy fixture:

```powershell
@'
import os
import psycopg
with psycopg.connect(os.environ['UC01_TEST_ADMIN_DSN'], autocommit=True) as conn:
    if not conn.execute("SELECT 1 FROM pg_roles WHERE rolname='mcp_app_access'").fetchone():
        conn.execute('CREATE ROLE mcp_app_access LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS')
'@ | & $py -
if ($LASTEXITCODE -ne 0) { throw 'Chuẩn bị role cụm test thất bại' }
& $py -m pytest -q -m postgres -rs --tb=short
```

Giữ `POSTGRES_HOST/POSTGRES_PORT` trỏ cụm Docker đã seed để các ca MCP dùng dữ liệu ở đó. `UC01_TEST_ADMIN_DSN` chỉ phục vụ fixture tạo DB tạm.

## 8. Lỗi cấu hình thường gặp

| Hiện tượng | Cách kiểm tra/xử lý |
| --- | --- |
| Thiếu `mcp_app_access` trên cụm dữ liệu | Áp script role/grant bước 4 sau khi có schema |
| Thiếu role trên DB fixture | Tạo role ở cụm test riêng theo bước 7 |
| `password authentication failed` | Mật khẩu `.env` có khớp role hiện tại không; có biến môi trường ghi đè không |
| `permission denied` cho bảng/view | Đã áp migration/grant và dùng đúng role chưa |
| Thiếu UUID, user không tồn tại hoặc disabled | Lấy UUID từ DB của mình theo bước 5 |
| `SCOPE_DENIED` | Kiểm tra role/scope của user và mục tiêu test |
| Docker API bị từ chối trong Codex | Sandbox Windows có thể chặn Docker pipe; chạy lệnh cần thiết ngoài sandbox hoặc trong PowerShell thông thường |
| `pg_ctl` lỗi restricted token, test `taskkill` thất bại | Quyền thực thi tiến trình Windows; chạy lại ngoài sandbox trước khi kết luận lỗi DB |
| `UnicodeEncodeError` | Dùng Python `-X utf8` như bước 6 |

## 9. Trạng thái đã xác minh trên máy phát triển

Ngày 24/11/2026: container `analytics-agent-postgres-1` healthy, map `127.0.0.1:5433 -> 5432`. Client MCP độc lập discovery đủ 5 tools, `list_tables` thấy 15 bảng, `describe_table` thành công, `run_query` trả ba vùng Bắc/Trung/Nam. Phiên kiểm tra truyền UUID user đã seed qua biến môi trường.

Nền PostgreSQL Docker và MCP đã hoạt động để phục vụ test UC dùng DB/MCP trên máy này. Thành viên khác cần điền cấu hình, chuẩn bị dữ liệu và kiểm tra trên máy mình theo hướng dẫn; Git không chuyển môi trường local.
