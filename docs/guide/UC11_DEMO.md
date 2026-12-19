# Demo UC11 — Báo cáo kinh doanh theo kỳ

**Demo chính khoảng 3 phút**, với một báo cáo tuần cho miền Nam.

## Chuẩn bị một lần

### 1. Chuẩn bị và nạp CSV Việt Kết V2

Chuẩn bị bộ CSV Việt Kết V2 và cấu hình `INGESTION_SOURCE` theo [hướng dẫn nạp dữ liệu](Ingestion_data.md). Repo có [CSV sự kiện mẫu](../../data/uc11_event/vietket_business_events.csv) chứa `EV001`, `EV002` và `EV003` từ bộ Việt Kết V2.

Nếu thư mục dữ liệu thiếu `vietket_business_events.csv`, chạy từ gốc repo trước bước `data.ingestion check`:

```powershell
$sourceDir = '.\_local\data-v2\processed' # Đổi nếu INGESTION_SOURCE trỏ đến thư mục khác
$eventCsv = Join-Path $sourceDir 'vietket_business_events.csv'

if (-not (Test-Path -LiteralPath $eventCsv)) {
    Copy-Item -LiteralPath '.\data\uc11_event\vietket_business_events.csv' -Destination $eventCsv
}
```

Tiếp tục các bước `check`, `load`, `validate` và `seed-app` trong hướng dẫn nạp dữ liệu. Nếu PostgreSQL đã có đúng bộ Việt Kết V2 và đủ ba event, chuyển thẳng sang bước lập chỉ mục.

### 2. Lập chỉ mục sự kiện

Ca demo tuần 27 cần lập chỉ mục sự kiện từ bảng `business_events`. Từ gốc repo, chạy lệnh sau với cùng cấu hình PostgreSQL và embedding mà worker sẽ dùng. `.env` cần có `RAG_WRITER_PASSWORD`.

```powershell
.\_local\venv\Scripts\python.exe -m evals.uc11.index_events
```

Chờ lệnh trả về `knowledge_version`. Nếu đã gặp `REPORT_EVENT_INDEX_INCOMPLETE`, tạo **lượt báo cáo mới** sau khi lập chỉ mục thành công.

## Khởi động demo nghiệm thu

Dừng backend demo đang chạy bằng Ctrl+C trong terminal của nó. Từ thư mục gốc repo, khởi động lại API và worker với cùng độ phủ **06/01/2025–05/08/2026** như bộ eval. Cấu hình này chỉ áp dụng cho phiên chạy nghiệm thu.

```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\start-uc11-acceptance-demo.ps1
```

Mở frontend bằng `npm --prefix frontend run dev` ở terminal khác. Để xác nhận ngày chốt, tạo một lượt mới rồi kiểm tra dòng **Chốt dữ liệu 05/08/2026** trong HTML. Sau buổi nghiệm thu, có thể khởi động backend theo [hướng dẫn thông thường](BACKEND.md). Lệnh chạy lại cả ba bộ nằm trong [hướng dẫn eval UC11](../../evals/uc11/README.md#reproduce-the-acceptance-run).

Khi chạy backend thông thường, nếu thiếu hai biến UC11 hoặc cả hai để trống, backend dùng cùng độ phủ mặc định **06/01/2025–05/08/2026**. Muốn tự suy ra độ phủ, đặt `UC11_DATA_CUTOFF=CURRENT` và để trống `UC11_COVERAGE_START`. UC11 tự lấy ngày có đơn mới nhất trong phạm vi báo cáo rồi lùi một ngày. Khởi động lại backend sau khi đổi cấu hình.

| Dùng khi | Tài khoản | Phạm vi báo cáo |
| --- | --- | --- |
| Demo chính | Nguyễn Thu Trang — `trang.nguyen@vietket.vn` | Toàn quốc hoặc từng miền |
| Minh họa giới hạn quyền (tùy chọn) | Lê Hoàng Nam — `nam.le@vietket.vn` | Miền Nam |

Dùng mật khẩu đã seed bằng `ALL_PASSWORD` hoặc biến riêng tương ứng `DEMO_MARKETING_PASSWORD` / `DEMO_SOUTH_PASSWORD`.

## Điều kiện để báo cáo xuất được

- **Quyền và kỳ hợp lệ.** Trang có thể chọn toàn quốc hoặc từng miền. Nam chỉ chọn được Miền Nam. Kỳ phải bắt đầu trong khoảng dữ liệu UC11 sử dụng cho phạm vi đó.
- **Có đủ điểm dữ liệu để dựng ít nhất hai biểu đồ.** Với dữ liệu mẫu, chọn tuần hoặc tháng có đơn ở ít nhất hai ngày, hoặc quý hoặc năm có đơn ở ít nhất hai tháng. Một kỳ có thể kết thúc sớm theo ngày chốt. Kỳ trước hoặc cùng kỳ có thể bỏ trống khi thiếu dữ liệu.
- **Sự kiện phải khớp chỉ mục.** Nếu bảng gốc có sự kiện trong kỳ và miền đã chọn, chỉ mục RAG phải có bản ghi tương ứng. Nếu kỳ không có sự kiện phù hợp, báo cáo vẫn có thể xuất và ghi **“Chưa rõ nguyên nhân”**.
- **Nếu SQL vượt ngưỡng chi phí**, lượt chạy chờ duyệt qua UC07. Khi báo cáo **Sẵn sàng**, có thể xem và tải HTML.

## Kỳ có đủ dữ liệu để chọn

Đã đối chiếu các kỳ dưới đây với CSV Việt Kết V2 và độ phủ nghiệm thu **06/01/2025–05/08/2026**. Cùng danh sách áp dụng cho Toàn quốc và ba miền, trong phạm vi tài khoản được cấp.

| Loại kỳ | Kỳ có đủ điểm dữ liệu | Kỳ 2026 có cả kỳ trước và cùng kỳ năm trước |
| --- | --- | --- |
| Tuần ISO | Tuần 02–52/2025 và tuần 01–32/2026 | Tuần 02–32/2026 |
| Tháng | Tháng 02–12/2025 và tháng 01–08/2026 | Tháng 02–08/2026 |
| Quý | Quý 2/2025 đến quý 3/2026 | Quý 2 và quý 3/2026 |
| Năm | Năm 2026, tính đến ngày chốt | Năm 2025 thiếu dữ liệu đầu năm để đối chiếu |

Tuần 32, tháng 08, quý 3 và năm 2026 đều kết thúc phần tính KPI tại **05/08/2026**. Các kỳ bắt đầu sau ngày này, ví dụ tháng 09 hoặc 10/2026, nằm ngoài phạm vi demo nghiệm thu.

| Muốn demo | Kỳ và phạm vi | Kết quả cần chỉ trên màn hình |
| --- | --- | --- |
| Báo cáo tuần có sự kiện | **Tuần 27/2026, Miền Nam** | Đủ kỳ đối chiếu, có **EV002** |
| Báo cáo tháng có sự kiện | **Tháng 07/2026, Miền Nam** | Đủ kỳ đối chiếu, có **EV002** |
| Báo cáo không có sự kiện | **Tuần 28/2026, Toàn quốc** | Có KPI và biểu đồ, ghi **“Chưa rõ nguyên nhân”** |
| Báo cáo quý đầy đủ | **Quý 2/2026, Toàn quốc** | So với quý 1/2026 và quý 2/2025. Nhật ký có **EV001** |
| Báo cáo tuần thiếu ngày | **Tuần 32/2026, Miền Nam** | Chỉ tính **03–05/08/2026**, mỗi kỳ đối chiếu cũng lấy 3 ngày |

## Kịch bản chính

1. Đăng nhập bằng **Trang**. Vào **Báo cáo** → **Tạo lượt chạy mới**. Chọn **Theo tuần ISO**, năm **2026**, tuần **27**, phạm vi **Miền Nam**. Kiểm tra khoảng ngày **29/06–05/07/2026**, rồi bấm **Bắt đầu xử lý**.
2. Cho xem tiến trình. Khi báo cáo **Sẵn sàng**, mở **Chi tiết** và chỉ ba KPI **GMV**, **Giá trị giao dịch thuần** và **Tỷ lệ hủy**, cùng số liệu kỳ trước và cùng kỳ năm trước. Lướt qua biểu đồ và **Điểm đáng chú ý**. Trong **Nhật ký sự kiện**, tìm **EV002 — Chiến dịch khuyến mãi tháng 7** nếu đã lập chỉ mục dữ liệu Việt Kết V2.
3. Bấm **Xem HTML** để xem bảng KPI có đường kẻ và nhận xét dưới mỗi biểu đồ. Bấm **Tải HTML** rồi mở file vừa tải để xem cùng bố cục. Sau khi cập nhật mẫu HTML, khởi động lại backend, tải lại trang và mở lại báo cáo đã có để lấy bản mới.

**Nếu cần minh họa phân quyền:** mở phiên trình duyệt khác, đăng nhập bằng **Nam** và mở form tạo báo cáo. Danh sách **Phạm vi dữ liệu** chỉ có **Miền Nam**. Có thể dừng tại form.

**Nếu lượt chạy chờ duyệt:** dùng tài khoản `duc.vu@vietket.vn` trong phiên riêng để duyệt tại **Phê duyệt**, rồi quay về phiên của Trang theo dõi. Xem [luồng UC07](UC07.md). Chạy thử một lần trước buổi demo để kiểm tra dữ liệu, thời gian xử lý và bước duyệt nếu phát sinh.
