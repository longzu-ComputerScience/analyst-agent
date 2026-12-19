# Hướng dẫn chạy PostgreSQL bằng Docker Compose

Một server **PostgreSQL 17**, ba database, chạy trong một container. Image
`pgvector/pgvector:0.8.7-pg17-bookworm` có sẵn pgvector 0.8.7; extension `vector`
được bật trong `analytics_rag`. Chưa nạp dataset hoặc tạo bảng nghiệp vụ.

| Database | Nội dung | Migration | Tài khoản sử dụng |
|---|---|---|---|
| `vietket_analytics` | Dữ liệu nghiệp vụ Việt Kết | `analytics_migrator` | `data_loader` (đọc/ghi/nạp lại), `mcp_reader` (SELECT) |
| `analytics_app` | Phiên, checkpoint, bộ nhớ, yêu cầu duyệt | `app_migrator` | `app_runtime` (đọc/ghi) |
| `analytics_rag` | Chunk, metadata, embedding | `rag_migrator` | `rag_reader` (SELECT), `rag_writer` (đọc/ghi) |

`bootstrap_admin` là superuser để khởi tạo/quản trị, không dùng cho agent,
backend, loader hoặc indexer. Cả ba DB dùng chung tài nguyên của server.

## 1. Chuẩn bị

Cài Docker Desktop, bật Linux containers và chờ Docker hoạt động. Cài pgAdmin
trên Windows nếu muốn quản lý bằng giao diện. Mở PowerShell tại thư mục gốc
repository, nơi có `compose.yaml`.

## 2. Tạo và chỉnh .env trước khi chạy

```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\init-env.ps1
```

Script tạo `.env` từ `.env.example` với mật khẩu ngẫu nhiên riêng cho từng tài
khoản, không in mật khẩu và không ghi đè file đã tồn tại. Nếu cấu hình thủ công,
copy `.env.example` thành `.env` và điền đầy đủ các biến mật khẩu.

Mở `.env` trên máy và kiểm tra:

| Biến | Cách cấu hình |
|---|---|
| `POSTGRES_IMAGE` | Giữ image mặc định nếu chưa có quyết định đổi phiên bản |
| `POSTGRES_PORT` | Mặc định `5432`; đổi thành `5433` nếu cổng bị chiếm hoặc Windows từ chối mở cổng |
| Các biến kết thúc bằng `_PASSWORD` | Phải có giá trị riêng; script đã tự sinh nếu tạo file thành công |

Máy đã thử nghiệm trong dự án này dùng cổng local **5433**. Mỗi thành viên chọn
cổng còn trống trên máy mình; cổng PostgreSQL bên trong container vẫn là 5432.
Không commit hoặc gửi `.env` cho người khác. Mỗi người tự tạo cấu hình local.

## 3. Khởi chạy PostgreSQL bằng Compose

Sau khi lưu `.env`, chạy:

```powershell
docker compose config --quiet
docker compose up -d --wait
docker compose ps
```

Kết quả mong đợi: service `postgres` có trạng thái `healthy`, cổng hiển thị theo
`POSTGRES_PORT`. Compose hiện chỉ chạy PostgreSQL, chưa chạy backend/frontend.
Lần đầu cần tải image nên có thể mất thêm thời gian.

Không dùng `docker compose config` không có `--quiet` trong log công khai vì
lệnh đó có thể in mật khẩu đã nội suy. Nếu cổng 5432 bị chiếm hoặc báo
`ports are not available`, sửa `POSTGRES_PORT=5433` trong `.env` rồi chạy lại
`docker compose up -d --wait`. Thao tác này giữ dữ liệu trong named volume.

## 4. Kết nối pgAdmin


| Nơi kết nối | Host | Port |
|---|---|---|
| pgAdmin/code chạy trên máy | `localhost` | Giá trị `POSTGRES_PORT` trong `.env` |
| Container trong cùng mạng Compose | `postgres` | `5432` |

Chọn database, tài khoản theo bảng quyền; mật khẩu tương ứng nằm trong `.env`.
Ví dụ MCP dùng `mcp_reader` + `MCP_READER_PASSWORD`; backend ghi trạng thái dùng
`app_runtime` + `APP_RUNTIME_PASSWORD`; truy xuất RAG dùng kết nối thứ hai với
`rag_reader` + `RAG_READER_PASSWORD`.

Chỉ cổng localhost được publish. Container khác phải được nối vào cùng mạng
Compose để dùng tên `postgres`. Dùng `psql` nếu không cần pgAdmin; pgAdmin
không bắt buộc để server hoạt động.

Thao tác trên giao diện pgAdmin cài trên Windows:

1. **Nhấp chuột phải vào dòng `Servers`** ở góc trên bên trái → **Register → Server…**
2. Trong tab **General**, nhập Name tùy ý, ví dụ `Analytics Docker`.
3. Chuyển sang tab **Connection**, điền:

   | Ô | Giá trị |
   |---|---|
   | Host name/address | `127.0.0.1` |
   | Port | **`5433`** nếu `.env` đang đặt `POSTGRES_PORT=5433` |
   | Maintenance database | `postgres` |
   | Username | `bootstrap_admin` |
   | Password | Giá trị của dòng `POSTGRES_PASSWORD=...` trong `.env` |

   Mở `.env` tại thư mục gốc `AnalyticAIAgent`, copy **chỉ phần sau dấu `=`**
   của dòng `POSTGRES_PASSWORD`. Không dùng mật khẩu đăng nhập pgAdmin.
4. Bấm **Save**.
5. Ở cây bên trái, mở **Servers → Analytics Docker → Databases**. Bạn sẽ thấy
   `vietket_analytics`, `analytics_app`, `analytics_rag` và `postgres`.

Máy đã cấu hình trong dự án này dùng cổng **5433**. Nếu máy khác đặt
`POSTGRES_PORT` khác thì nhập đúng giá trị đó. Nếu đang mở các tab kết nối
server khác, tạo kết nối mới theo năm bước trên.

Đây là kết nối quản trị local. Khi viết/chạy SQL tạo bảng, tạo kết nối riêng
với đúng database và tài khoản migrator trong bảng trên; Maintenance database
cũng đặt bằng database đó vì migrator không có CONNECT vào `postgres`.
Không chạy migration bằng kết nối superuser cho tiện.

pgAdmin trên máy khác không kết nối trực tiếp được với cấu hình localhost này.
Mỗi thành viên clone code, tạo `.env` và chạy server riêng; push Git không đưa
server đang chạy, named volume hoặc dữ liệu đã nạp sang máy người khác.

## 5. Chạy SQL tạo bảng sau khi có file bàn giao

- Script `docker/postgres/init/01-init.sql` tạo DB, roles, quyền và extension;
  chỉ tự chạy khi volume dữ liệu còn trống.
- Mỗi database dùng tài khoản migration tương ứng để tạo/cập nhật bảng trong
  schema `public`. Quyền mặc định tự áp dụng cho bảng/sequences do **tài khoản
  đó** tạo. Tạo bảng bằng `bootstrap_admin` sẽ không nhận các quyền mặc định này.
- Loader có quyền nạp/sửa/xóa/TRUNCATE dữ liệu, không có quyền tạo bảng.
  Tạo cấu trúc trước rồi mới chạy loader khi có code; hiện chưa có lệnh loader hoàn chỉnh.
- Cài bảng/checkpoint của LangGraph bằng `app_migrator`; chạy ứng dụng bằng
  `app_runtime`. Nếu thư viện yêu cầu DDL trong bước `.setup()`, thực hiện bước
  đó trong migration, không cấp DDL cho runtime.
- Các schema bổ sung ngoài `public` cần migration cấp quyền/default privileges
  riêng. Tài khoản runtime không có quyền truy cập database khác hay tạo bảng tạm.
- `mcp_reader` đọc được các bảng nghiệp vụ được tạo theo quy tắc trên. Đây là
  quyền dịch vụ, **chưa phải** chính sách từng người dùng/miền/cột của UC-08.
  MCP vẫn phải triển khai RBAC, masking, validator SQL, denylist hàm nguy hiểm,
  giới hạn dòng và kiểm tra scope. SELECT không tự chặn mọi hàm gây tốn tài nguyên.
- `statement_timeout=30s` áp cho MCP; loader/migration không bị ép timeout này.
  Giữ bộ gold, đáp án và metadata kịch bản ngoài database agent được đọc và ngoài RAG.

### Role `mcp_app_access` (UC-09)

MCP server cần đọc danh tính demo user và ghi audit, nên có role riêng bên
`analytics_app` thay vì dùng `app_runtime` (role này đọc được mọi bảng, gồm
`demo_user_credentials`).

- Volume mới: `01-init.sql` tạo login role, CONNECT và `USAGE` trên schema. Chỉ
  vậy thôi; **không** cấp default privileges, nên bảng mới không đọc được cho tới
  khi được grant có chủ đích.
- Volume đã có dữ liệu: chạy một lần
  `powershell -ExecutionPolicy Bypass -File .\scripts\apply-uc09-role.ps1`
  (tạo/đổi mật khẩu role theo `MCP_APP_ACCESS_PASSWORD` rồi áp
  `data/ingestion/migrations/002_mcp_app_access.sql`).
- Quyền thực tế: `SELECT` đúng 5 cột `demo_users`; `INSERT` đúng 4 cột
  `audit_events`. Không đọc `sessions`, `messages`, `results`, `runs`,
  `idempotency_records`, `demo_user_credentials`; không ghi được bảng nào khác.
- Không dùng `docker compose down -v` để "kích hoạt" phần init mới; volume đã có
  dữ liệu 1 triệu dòng nạp từ CSV.
- `MCP_DEMO_USER_ID` trong `.env` là UUID của demo user mà server MCP hành động
  thay. Lấy một UUID hợp lệ bằng:

  ```
  docker compose exec -T postgres psql -U bootstrap_admin -d analytics_app -tAc \
    "SELECT id FROM demo_users WHERE role='marketing_analyst' AND enabled LIMIT 1;"
  ```

## 6. Kiểm tra và xem lỗi

Các lệnh dưới đây chạy trong container, không cần cài PostgreSQL trên máy:

```powershell
docker compose exec postgres psql -U bootstrap_admin -d postgres -c "SELECT datname FROM pg_database WHERE datname IN ('vietket_analytics', 'analytics_app', 'analytics_rag');"
docker compose exec postgres psql -U bootstrap_admin -d analytics_rag -c "SELECT extname, extversion FROM pg_extension WHERE extname = 'vector';"
docker compose exec postgres psql -U bootstrap_admin -d postgres -c "SELECT rolname, rolsuper, rolcreatedb, rolcreaterole, rolbypassrls FROM pg_roles WHERE rolname IN ('mcp_reader', 'mcp_app_access', 'data_loader', 'app_runtime', 'rag_reader', 'rag_writer');"
```

Healthcheck dùng TCP và kiểm tra dấu hoàn tất khởi tạo; DB khởi tạo lỗi sẽ
không được báo healthy. Xem lỗi bằng `docker compose logs --tail 100 postgres`.

## 7. Dừng và chạy lại

```powershell
docker compose stop
docker compose start --wait
```

`stop`, `start` và `down` thông thường giữ named volume. **Không dùng
`docker compose down -v` trừ khi chủ động muốn xóa toàn bộ dữ liệu cả ba DB.**
Volume không thay thế backup. Khi bắt đầu có dữ liệu cần giữ, bổ sung backup
và kiểm tra restore bằng `pg_dump`/`pg_restore` theo từng DB, kèm cấu hình roles.

Thay đổi mật khẩu trong `.env` không đổi mật khẩu của DB đã khởi tạo. Thay đổi
quyền/schema hoặc mật khẩu về sau cần migration/`ALTER ROLE`; không xóa volume
để cập nhật. Nếu lần khởi tạo đầu thất bại, xem log và sửa nguyên nhân; không
giả định restart sẽ tự chạy lại phần script còn thiếu trên volume đã có dữ liệu.

Tag image cố định phiên bản pgvector và major PostgreSQL nhưng vẫn có thể được
build lại với bản vá PostgreSQL. Trước eval chính thức, chốt `POSTGRES_IMAGE`
bằng digest của image đã kiểm chứng và ghi nhận phiên bản PostgreSQL thực tế.
Không đổi major image trên volume cũ nếu chưa có quy trình nâng cấp dữ liệu.

## 8. Các file đưa lên Git

Đưa `compose.yaml`, `.env.example`, `docker/postgres/init/01-init.sql`,
`docker/postgres/healthcheck.sh`, `scripts/init-env.ps1` và hướng dẫn này lên
Git; giữ `.gitattributes` và `.gitignore` để bảo đảm quy tắc xuống dòng và bỏ
qua `.env`. Không đưa mật khẩu thật, volume dữ liệu hoặc file backup lên Git.

Mỗi người clone/pull rồi tạo `.env` và chạy Compose trên máy mình. Push code
không đưa server đang chạy hoặc dữ liệu đã nạp sang máy người khác.

Phần cấu trúc tiếp theo được chia thành ba file SQL theo database; xem
[công việc SQL](../../sql_task.md). SQL tạo bảng và nạp CSV là các bước riêng.
App cần seed user demo khi tích hợp; RAG được nạp tri thức ở giai đoạn sau.

Tham khảo: [PostgreSQL Docker image](https://hub.docker.com/_/postgres),
[pgvector Docker](https://github.com/pgvector/pgvector#docker),
[default privileges](https://www.postgresql.org/docs/17/sql-alterdefaultprivileges.html).

[Quay lại README](../../README.md).
