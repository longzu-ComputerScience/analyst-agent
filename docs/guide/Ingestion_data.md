# Nạp dữ liệu vào PostgreSQL

## 1. Đứng đúng thư mục và chuẩn bị Python

**Tất cả lệnh trong guide chạy tại thư mục gốc dự án**, nơi có
`compose.yaml`, `.env` và thư mục `data/`. Không chạy bên trong `data/ingestion/`.
Tên và vị trí thư mục tùy máy; mở terminal tại thư mục gốc đó.

**Không bắt buộc tạo venv.** Có Python local **3.11** thì dùng trực tiếp;
Python 3.12 cũng phù hợp. Kiểm tra phiên bản:

```sh
python --version
```

**Nếu muốn dùng venv** để tách thư viện dự án, tạo rồi kích hoạt trước khi cài
dependencies (không dùng venv thì bỏ qua bước này):

```sh
python -m venv _local/ingestion-venv
```

- Windows PowerShell: `.\_local\ingestion-venv\Scripts\Activate.ps1`
- Linux/macOS: `source _local/ingestion-venv/bin/activate`

Sau đó cài thư viện, dùng Python local hoặc Python trong venv đã kích hoạt:

```sh
python -m pip install -r data/ingestion/requirements.txt
```

Nếu Linux/macOS chỉ có lệnh `python3` hoặc `python3.11`, dùng lệnh đó để kiểm
tra phiên bản/tạo venv; sau khi kích hoạt venv có thể dùng `python` như bên dưới.
Không cần dấu `&` hoặc đường dẫn đầy đủ đến `python.exe`.

## 2. Điền .env và đặt CSV

Chuẩn bị PostgreSQL theo [guide Docker/pgAdmin](POSTGRESQL.md). Giữ đúng các
mật khẩu kết nối DB đang dùng. Bổ sung vào `.env` theo `.env.example`:

```dotenv
ALL_PASSWORD=
DEMO_MARKETING_PASSWORD=
DEMO_NORTH_PASSWORD=
DEMO_CENTRAL_PASSWORD=
DEMO_SOUTH_PASSWORD=
DEMO_ADMIN_PASSWORD=
DEMO_HR_PASSWORD=

INGESTION_SOURCE=_local/data-v2/processed
INGESTION_MODE=auto
INGESTION_WORKERS=auto
```

- Điền `ALL_PASSWORD` để sáu user dùng chung; khi có giá trị, các mật khẩu riêng
  bên dưới bị bỏ qua. Muốn dùng riêng thì để trống `ALL_PASSWORD` và điền đủ sáu biến `DEMO_*`.
- `ALL_PASSWORD` **không thay đổi mật khẩu PostgreSQL**. DB chỉ lưu hash mật khẩu user.
- `INGESTION_SOURCE`: thư mục chứa đủ 15 file `vietket_*.csv`; đường dẫn tương đối
  tính từ gốc repository. Nên đặt trong `_local/` vì dữ liệu mô phỏng có thông tin
  khách hàng/nhân viên cần kiểm soát. **Không push CSV hoặc `.env` lên Git.**
- `INGESTION_MODE=auto`: tự nạp mới, tiếp tục lần nạp dở hoặc bỏ qua bộ đã xong.
- `INGESTION_WORKERS=auto`: tự chọn số worker theo máy, tối đa 4.

## 3. Kiểm tra rồi nạp

Khởi động Docker Desktop, sau đó chạy lần lượt:

**Chạy từng lệnh và dừng nếu có `event: failed` hoặc exit code khác 0.** Chỉ
chạy `load` sau khi `check` báo `preflight_passed`, rồi `validate` sau khi `load`
thành công. `seed-app` thành công không chứng minh dữ liệu nghiệp vụ đã nạp.

```sh
docker compose up -d --wait
python -m data.ingestion check
python -m data.ingestion load
python -m data.ingestion validate
python -m data.ingestion seed-app
```

- `check`: kiểm tra kết nối, file/header và cấu hình; chưa nạp dữ liệu.
- `load`: tự tạo bảng, nạp Việt Kết, tạo index phụ sau nạp và chạy `ANALYZE`.
  Giữ PK/UNIQUE/FK/CHECK; không cần chạy SQL bằng tay hoặc drop index thủ công.
- `validate`: đối soát số dòng, quan hệ và chỉ số. Mong đợi `validation_passed`.
- `seed-app`: tạo sáu user gồm marketing, quản lý Bắc/Trung/Nam, admin và nhân sự.
  Không tạo lịch sử hội thoại giả. RAG được bỏ qua.

Nếu báo `Missing/unreadable CSV: customers`, kiểm tra có file
`vietket_customers.csv` trong đúng `INGESTION_SOURCE`. Tương tự, cần đủ 15 file
theo SQL, gồm cả `vietket_orders.csv`, `vietket_order_items.csv` và
`vietket_reviews.csv`; không dùng file trống hoặc CSV Olist chưa chuyển đổi để thay.
Chạy validate khi bảng nghiệp vụ chưa được tạo có thể báo
`Column layout differs from SQL: regions`; cần sửa nguồn CSV và nạp thành công
trước, không xóa volume hoặc đổi schema để bỏ qua lỗi.

Muốn thử ít dữ liệu trước (tùy chọn):

```sh
python -m data.ingestion sample --orders 5
```

Mẫu dùng DB tạm rồi tự dọn, không nạp vào ba DB chính. Lệnh này cần mật khẩu
quản trị `POSTGRES_PASSWORD` để tạo/dọn DB tạm. Ba file SQL bàn giao giữ nguyên;
bộ nạp xử lý `CREATE DATABASE` trong bộ nhớ.

## 4. Chạy lại hoặc đổi mật khẩu

| Mục đích | Lệnh |
|---|---|
| Tiếp tục/chạy lại an toàn với mode auto | `python -m data.ingestion load` |
| Yêu cầu tiếp tục từ nhật ký | `python -m data.ingestion load --resume` |
| Giảm số worker | `python -m data.ingestion load --workers 1` |
| Đổi nguồn CSV thay cho .env | `python -m data.ingestion load --source "duong-dan/processed"` |
| Đổi mật khẩu sáu user sau khi sửa .env | `python -m data.ingestion seed-app --reset-password` |

Seed lại bình thường giữ mật khẩu đã lưu. Sửa `.env` chỉ có hiệu lực với mật khẩu
user đã seed sau khi chạy `--reset-password`; không cần restart Docker cho bước này.
Backend vẫn cần triển khai login xác minh hash; seed không tự tạo API đăng nhập.

**Chỉ khi muốn xóa dữ liệu Việt Kết cũ và nạp lại toàn bộ**, chạy:

```sh
python -m data.ingestion reload --confirm-database vietket_analytics
```

Reload chỉ reset 15 bảng nghiệp vụ và tạo lại index phụ, không đụng app/RAG.
Auto/resume không xóa dữ liệu hoặc drop index. Không sửa CSV/SQL hay dữ liệu DB
trong lúc nạp; giữ nhật ký `_local/ingestion/` để tiếp tục nếu lỗi. Mỗi bảng commit
riêng: bảng lỗi rollback, các bảng đã commit vẫn còn. Nếu nguồn/nhật ký không khớp,
chương trình dừng thay vì tự xóa hoặc nạp chồng.

Code đã kiểm thử thực tế trên Windows với Python 3.12; Linux/macOS và Python
3.11 chưa được chạy toàn bộ bộ kiểm thử trong dự án này.
