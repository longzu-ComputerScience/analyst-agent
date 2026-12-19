# Chạy backend và frontend để thử UC1

Hướng dẫn này dùng **Windows PowerShell**: PostgreSQL chạy trong Docker, API,
worker và frontend chạy trên máy.

**Nếu đã cài thư viện, nạp dữ liệu và seed tài khoản, bắt đầu từ bước 2.**
Mỗi lần mở lại dự án chỉ cần làm bước 3 và 4.

| Thành phần | Dùng để làm gì? | Chạy ở đâu? |
|---|---|---|
| PostgreSQL | Lưu dữ liệu | Docker Desktop |
| API | Nhận yêu cầu từ giao diện | Terminal 1 |
| Worker | Gọi model, sinh và chạy SQL | Cùng Terminal 1 với API |
| Frontend | Giao diện đăng nhập và chat | Terminal 2 |

## 1. Chuẩn bị một lần

Mở terminal tại **thư mục gốc `nhom-24`**, nơi có `compose.yaml`,
`.env`, `backend/` và `frontend/`.

Cần Docker Desktop, Node.js 22.12+ kèm npm và Python theo phần bên dưới.

### Database và tài khoản

Hoàn thành [hướng dẫn ingestion](Ingestion_data.md) trước:
nạp đủ 15 CSV, chạy `validate` nhận `validation_passed` và chạy
`seed-app` nhận `app_seeded`.

Nếu một lệnh báo `failed`, dừng ở bước đó để xử lý; đừng chạy tiếp các bước sau.
Nếu đã nạp và seed thành công, không cần làm lại.

Với DB RAG đã tạo từ trước, áp dụng migration [006_knowledge_activation.sql](../../data/sql/migrations/analytics_rag/006_knowledge_activation.sql) một lần trước khi mở API và worker có hỗ trợ lịch sử tri thức. Schema RAG khi khởi tạo mới đã có các cột này. Xem [hướng dẫn nạp tri thức](UC02_semantic_layer.md#4-các-bước-khởi-chạy-cơ-sở-dữ-liệu--nạp-tri-thức-index).

Sau khi cập nhật mã backend, khởi động lại launcher ở bước 3 để nạp các route mới. Nếu tab **Lịch sử phiên bản** báo HTTP 404, kiểm tra backend mà frontend đang gọi có route `GET /api/v1/knowledge/documents/{document_id}/history` trong `/openapi.json` hay chưa.

### Thư viện Python

Dùng Python **3.11 hoặc 3.12**. Các lệnh `python` bên dưới phải dùng môi trường
đã cài backend. Nếu terminal đang có `(.venv)` và đã cài backend trong đó thì
tiếp tục dùng môi trường đó. Nếu chưa có môi trường, có thể tạo `_local/venv`:

**Nếu chưa có `_local/venv/Scripts/python.exe`**, tạo một lần:

```powershell
py -3.12 -m venv _local/venv
.\_local\venv\Scripts\Activate.ps1
```

Cài backend và các công cụ SQL:

```powershell
python -m ensurepip --upgrade
python -m pip install -e ./db-tools -e './backend[test]'
```

Đã cài thành công rồi thì bỏ qua lần sau. Nếu `py -3.12` không có,
cài Python 3.12 hoặc dùng `uv venv --python 3.12 _local/venv` nếu đã có uv.

### Thư viện frontend

Ở gốc repo, chạy một lần:

```powershell
cd frontend
npm ci
cd ..
```

## 2. Điền thông tin model

Mở file **`.env` ở gốc repo**, điền 3 dòng này bằng thông tin dịch vụ của bạn:

```dotenv
AGENT_API_KEY=key-cua-ban
AGENT_MODEL=ten-model-cua-dich-vu
AGENT_ENDPOINT=https://dia-chi-dich-vu/v1
```

Các giá trị trên chỉ là ví dụ, cần thay bằng thông tin thật.

- `AGENT_API_KEY`: khóa API do dịch vụ cấp.
- `AGENT_MODEL`: đúng mã model mà dịch vụ hỗ trợ.
- `AGENT_ENDPOINT`: base URL; **không thêm `/chat/completions`**.
- Dịch vụ cần hỗ trợ Chat Completions và function/tool calling.

**Giữ nguyên mật khẩu DB và `POSTGRES_PORT` đã dùng khi ingestion.**
Trên máy đang thiết lập, PostgreSQL Docker dùng cổng **5433**.
Backend đọc cổng này từ `.env`; không cần đổi lại thành 5432.

Không đặt API key vào `frontend/.env.local` hoặc biến `VITE_*`.
Sửa cấu hình agent xong thì khởi động lại worker nếu worker đã chạy.

## 3. Mỗi lần chạy: bật Docker và mở 2 terminal

Mở Docker Desktop và chờ engine sẵn sàng.

### Terminal 1 — PostgreSQL, API và worker

**Thư mục làm việc: gốc `nhom-24`.**

Chạy PostgreSQL:

```powershell
docker compose up -d --wait postgres
docker compose ps
```

Chờ cột STATUS có **`healthy`**, rồi chạy cả API và worker bằng một lệnh:

```powershell
python -m analytics_backend.dev
```

Nếu dùng `_local/venv` nhưng chưa activate được, thay lệnh trên bằng
`.\_local\venv\Scripts\python.exe -m analytics_backend.dev`.

Log có nhãn `[API]` và `[Worker]` để phân biệt. Khi thấy API báo
`Uvicorn running on http://127.0.0.1:8000` và worker báo
`Worker started; waiting for queued jobs.`, **giữ terminal này mở**.
Launcher đọc `API_HOST` và `API_PORT` từ `.env`, mặc định `127.0.0.1:8000`.
Nếu một tiến trình lỗi/thoát, launcher dừng tiến trình còn lại và báo ở terminal.

Mở [kiểm tra kết nối DB](http://127.0.0.1:8000/api/v1/health/ready).
Nếu trả `{"status":"ok"}` thì API kết nối được DB và có các bảng cần dùng.
Trang này chưa kiểm tra model hoặc worker.

Không mở thêm API hoặc worker riêng khi đã dùng lệnh này, để tránh trùng cổng
hoặc chạy thừa worker. Cách chạy tách riêng vẫn có trong tài liệu tham khảo.

### Terminal 2 — Frontend

Mở **terminal mới tại gốc `nhom-24`**, rồi chạy:

```powershell
cd frontend
npm run dev
```

Mở URL Vite in trong terminal, mặc định là
[http://127.0.0.1:5173](http://127.0.0.1:5173).

Dùng **`npm run dev`** để gọi backend thật.
`npm run dev:demo` dùng dữ liệu giả trong trình duyệt, không gọi backend/model.

## 4. Đăng nhập và thử câu hỏi đầu tiên

Chọn tài khoản **marketing** để thử câu hỏi trên toàn bộ dữ liệu:

| Trường | Giá trị |
|---|---|
| Username | `trang.nguyen@vietket.vn` |
| Password | Mật khẩu bạn đã đặt khi chạy `seed-app` |

Nếu đã dùng `ALL_PASSWORD`, nhập mật khẩu đó. Nếu dùng mật khẩu riêng,
nhập giá trị `DEMO_MARKETING_PASSWORD` lúc seed.

**Đây là mật khẩu đăng nhập web, không phải `POSTGRES_PASSWORD`.**
Nếu đổi mật khẩu trong `.env` sau khi seed, xem cách reset trong
[guide ingestion](Ingestion_data.md#4-chạy-lại-hoặc-đổi-mật-khẩu).

Vào màn **Chat**, hỏi:

> Có bao nhiêu đơn hàng?

Luồng mong đợi: câu hỏi chuyển từ chờ sang xử lý, rồi hiển thị đáp án và bảng.
Nút SQL cho xem câu truy vấn đã chạy. Nếu cần làm rõ, trả lời câu hỏi mà hệ thống hiển thị.

Hiện backend hỗ trợ **chat UC1, duyệt truy vấn UC-07 và các API nền**.
Xem [hướng dẫn UC-07](UC07.md) để cấu hình ngưỡng, duyệt và đo cost–runtime.
Các màn report, root-cause, memory và knowledge chưa có nghiệp vụ backend tương ứng.

## 5. Dừng và mở lại

- Nhấn **Ctrl+C** ở Terminal 1 để dừng cả API và worker; ở Terminal 2 để dừng frontend.
- Có thể để PostgreSQL chạy. Nếu muốn dừng riêng DB: `docker compose stop postgres`.
- Mở lại dự án thì làm lại **bước 3 và 4**; không cần cài thư viện/nạp CSV/seed lại.

Giữ volume dữ liệu. Không dùng `docker compose down -v` để dừng thông thường.

## 6. Gặp lỗi thì kiểm tra đâu?

| Hiện tượng | Kiểm tra trước |
|---|---|
| Không tìm thấy `_local/venv/Scripts/python.exe` | Đứng đúng gốc repo chưa? Nếu đúng, làm phần cài Python ở bước 1. |
| `No module named analytics_backend` | Chạy lại lệnh cài backend bằng đúng Python ở bước 1. |
| API báo cổng 8000 đã dùng | Kiểm tra có API cũ đang chạy ở terminal khác không. |
| Health trả 503 | PostgreSQL phải healthy; cổng/mật khẩu trong `.env` phải khớp lúc ingestion; đã seed user chưa? |
| Không đăng nhập được | Dùng username demo và mật khẩu đã seed, không dùng mật khẩu PostgreSQL. |
| Câu hỏi chờ mãi | Xem log `[Worker]` ở Terminal 1; kiểm tra backend có báo lỗi không. |
| Worker báo thiếu `AGENT_*` | Điền đủ 3 dòng ở bước 2, rồi chạy lại worker. |
| Run báo lỗi khi gọi model | Kiểm tra key, mã model, base URL và dịch vụ có hỗ trợ function/tool calling không. |
| Báo không có quyền | Marketing để thử toàn quốc; tài khoản quản lý miền bị giới hạn theo miền được gán. |
| Màn report/root-cause báo 404 | Các chức năng đó chưa có backend trong đợt này; thử ở màn Chat. |
| `Missing/unreadable CSV` hoặc `Column layout differs` | Quay lại guide ingestion; chưa phải lỗi khởi chạy API. |

Nếu vẫn lỗi, lấy **thông báo từ terminal API hoặc worker** tại lúc gửi câu hỏi.
Không đưa API key, mật khẩu hoặc toàn bộ `.env` vào ảnh/log chia sẻ.

## 7. Tài liệu khi cần thêm

Không cần đọc các mục dưới đây để chạy thử chat:

- [Tham khảo kỹ thuật](BACKEND_REFERENCE.md): chạy API/worker bằng Docker,
  gọi API trực tiếp bằng PowerShell, contract, giới hạn truy vấn, test và eval.
- [Kết quả kiểm chứng](BACKEND_VERIFICATION.md): phần đã test và phần chưa chạy với provider thật.
- [Swagger](http://127.0.0.1:8000/docs): xem API khi backend đang chạy.
- [Cài PostgreSQL](POSTGRESQL.md) và [nạp dữ liệu](Ingestion_data.md).
