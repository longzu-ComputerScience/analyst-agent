# Kế hoạch tích hợp Docker cho frontend

Trạng thái: **dự kiến triển khai ở giai đoạn tích hợp hệ thống**. Frontend hiện chạy trực tiếp bằng npm. File [compose.yaml](../../compose.yaml) ở thư mục gốc hiện chỉ có PostgreSQL; chưa có service frontend và backend API.

## Khi nào thực hiện?

Thực hiện kế hoạch này khi chuyển từ phát triển giao diện sang chạy thử toàn hệ thống hoặc chuẩn bị môi trường triển khai chung. Trước khi bắt đầu, cần đáp ứng các điều kiện:

1. Backend đã cung cấp các API cần cho luồng chạy thử, gồm đăng nhập, phiên trò chuyện, run, SSE và báo cáo nếu có sử dụng. Đối chiếu với [API_INTEGRATION.md](API_INTEGRATION.md).
2. Frontend kết nối được backend bằng `npm run dev` và đã kiểm tra các luồng cần sử dụng với dữ liệu thật.
3. Đã thống nhất tên service backend, cổng nội bộ, cổng truy cập frontend và cách cấu hình môi trường.
4. Có nhu cầu chạy frontend, backend và PostgreSQL cùng nhau bằng Docker Compose để kiểm tra tích hợp hoặc triển khai.

Hiện chưa ấn định ngày thực hiện. Mốc bắt đầu là khi các điều kiện trên được đáp ứng; trong giai đoạn phát triển giao diện, tiếp tục dùng `npm run dev` hoặc `npm run dev:demo` theo [README](../README.md).

## Mô hình dự kiến

```text
Trình duyệt
    -> frontend: Nginx phục vụ giao diện đã build
        -> /api/* được chuyển đến backend trong mạng Compose
            -> PostgreSQL và các dịch vụ phía server
```

Trình duyệt truy cập giao diện và API qua cùng một địa chỉ. Tên service backend chỉ dùng bên trong mạng Docker. Ví dụ, nếu thống nhất service tên `api` và cổng `8000`, Nginx sẽ chuyển request đến `http://api:8000`; cần điều chỉnh theo cấu hình backend thực tế.

## Các file cần tạo khi triển khai

Các đường dẫn trong bảng tính từ thư mục gốc dự án `AnalyticAIAgent`.

| File                     | Nội dung cần cấu hình                                                                                                                                                                                       |
| ------------------------ | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `frontend/Dockerfile`    | Build nhiều giai đoạn: dùng Node.js tương thích với dự án để chạy `npm ci` và `npm run build`, sau đó dùng Nginx phục vụ thư mục `dist/`. Chọn và cố định phiên bản image phù hợp tại thời điểm triển khai. |
| `frontend/.dockerignore` | Loại `node_modules`, `dist`, file môi trường cục bộ, kết quả kiểm tra và cache khỏi ngữ cảnh build. Truyền riêng cấu hình công khai cần cho build.                                                          |
| `frontend/nginx.conf`    | Phục vụ file tĩnh, fallback về `index.html` cho URL con của SPA, chuyển `/api/` đến backend và cấu hình streaming cho SSE.                                                                                  |
| `compose.yaml`           | Bổ sung service frontend và backend, mạng chung, cổng truy cập, healthcheck và điều kiện sẵn sàng giữa các service. Giữ service PostgreSQL cùng volume dữ liệu hiện tại.                                    |

## Trình tự thực hiện

1. **Xác nhận API và môi trường.** Kiểm tra các endpoint frontend sử dụng, cơ chế xác thực, địa chỉ backend nội bộ và cấu hình PostgreSQL. Backend chịu trách nhiệm kết nối database và kiểm tra quyền dữ liệu.
2. **Tạo cấu hình build frontend.** Viết `Dockerfile` và `.dockerignore`, sử dụng `package-lock.json` để cài thư viện, sau đó build bản gọi API thật bằng `npm run build`.
3. **Cấu hình địa chỉ API.** Ưu tiên `VITE_API_BASE_URL=/api/v1` để trình duyệt gọi cùng origin với giao diện. Giá trị `VITE_*` cần được cung cấp lúc build và là thông tin công khai; không đưa mật khẩu database hoặc khóa AI vào image frontend.
4. **Cấu hình Nginx.** Chuyển `/api/` đến service backend đã thống nhất và giữ nguyên đường dẫn `/api/v1/...`. Tắt proxy buffering cho SSE, đặt timeout phù hợp và cho phép truyền các header danh tính, idempotency, cursor mà frontend sử dụng. Thêm fallback `index.html` cho URL giao diện, tách riêng xử lý lỗi API để không trả HTML thay JSON.
5. **Ghép Compose.** Khai báo frontend và backend trong `compose.yaml`, dùng tên service để kết nối nội bộ và chỉ mở các cổng cần truy cập từ máy ngoài. Thiết lập kiểm tra sẵn sàng và cơ chế kết nối lại phù hợp cho backend trước khi chạy thử toàn bộ hệ thống.
6. **Kiểm tra và cập nhật hướng dẫn chạy.** Build image, khởi động các service và kiểm tra theo tiêu chí bên dưới. Khi đạt, bổ sung lệnh Compose chính xác, cổng truy cập và cách cấu hình môi trường vào [README](../README.md), đồng thời cập nhật trạng thái tài liệu này theo cấu hình thực tế.

`API_PROXY_TARGET` trong [vite.config.ts](../vite.config.ts) chỉ cấu hình proxy của Vite khi phát triển. Khi dùng bản build do Nginx phục vụ, cần cấu hình proxy trong `nginx.conf`. Các giá trị `VITE_*` đã đưa vào bản build cần được build lại nếu thay đổi theo phương án trên.

## Tiêu chí hoàn thành

- Frontend được build và phục vụ từ container, không phụ thuộc Vite dev server.
- Truy cập giao diện và tải lại trực tiếp các URL như `/login`, `/chat` không bị lỗi định tuyến.
- Đăng nhập, tạo phiên, tạo run và các chức năng trong phạm vi chạy thử sử dụng backend thật.
- SSE cập nhật tiến trình liên tục; thử ngắt kết nối, nối lại và hủy run thành công.
- Báo cáo HTML được xem và tải xuống đúng nếu chức năng này nằm trong phạm vi tích hợp.
- Backend chưa sẵn sàng hoặc API trả lỗi thì frontend hiển thị lỗi phù hợp, không nhận HTML của SPA thay response API.
- Cấu hình frontend không chứa credential phía server; khởi động lại các container vẫn giữ dữ liệu PostgreSQL theo volume đã cấu hình.
- README phản ánh đúng lệnh chạy, cổng, biến cấu hình và các giới hạn còn lại của môi trường Docker.
