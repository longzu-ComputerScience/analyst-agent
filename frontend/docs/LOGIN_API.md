# API đăng nhập

Tài liệu mô tả request, response và hành vi của trang đăng nhập hiện tại. Đăng nhập bằng mật khẩu là **phần mở rộng đề xuất** so với API nền trong tài liệu thiết kế hệ thống. Frontend đã gọi endpoint và mock đã hỗ trợ; cần thống nhất và triển khai phía backend trước khi dùng API thật.

Quy ước API chung nằm trong [API_INTEGRATION.md](API_INTEGRATION.md). Kiểu dữ liệu nằm trong [contracts.ts](../src/api/contracts.ts), cách xử lý danh tính nằm trong [auth.tsx](../src/app/auth.tsx), giao diện nằm trong [LoginPage.tsx](../src/features/identity/LoginPage.tsx).

## Đăng nhập

`POST /api/v1/auth/login`, `Content-Type: application/json`.

```json
{
  "username": "trang.nguyen@vietket.vn",
  "password": "VietKet@2026"
}
```

Frontend bỏ khoảng trắng ở hai đầu username, giữ nguyên password. Không gửi role, scope hoặc database credential. Không tự retry POST này. Form khóa nút và các ô nhập khi đang gửi để tránh gửi trùng.

HTTP `200`:

```json
{
  "request_id": "req_example",
  "user": {
    "id": "demo-marketing",
    "username": "trang.nguyen@vietket.vn",
    "display_name": "Nguyễn Thu Trang",
    "role": "marketing_analyst",
    "region_scope": "all",
    "scopes": ["data:read"],
    "enabled": true
  }
}
```

User tuân theo `DemoUser` trong [contracts.ts](../src/api/contracts.ts), cùng danh tính với `GET /demo-users`. Trang đăng nhập có URL `/login`; sau thành công, UI chuyển sang `/chat`, dùng `user.id` cho `X-Demo-User-Id`. Frontend chỉ lưu ID trong sessionStorage, key `vietket.demo-user`, để khôi phục qua `GET /demo-users`; không lưu mật khẩu. Chọn tài khoản có sẵn chỉ điền form; người dùng vẫn bấm Đăng nhập để gửi request.

## Danh sách tài khoản có sẵn

`GET /api/v1/demo-users` cần truy cập được trước đăng nhập. Frontend sử dụng trường trình bày **đề xuất** `username?: string` trong từng user; chấp nhận mảng hoặc `{ "items": [...] }`. Nếu thiếu username, form điền ID; backend cần hỗ trợ ID như tên đăng nhập nếu sử dụng cách này. User có `enabled: false` được ẩn. GET lỗi chỉ ảnh hưởng danh sách mẫu; người dùng vẫn có thể nhập tài khoản để đăng nhập. Khi tải lại trang sau đó, frontend cần lấy được tài khoản đã đăng nhập từ danh sách này để khôi phục danh tính.

## Tự điền tài khoản mẫu

Chỉ trong `npm run dev:demo`, chọn một trong sáu tài khoản mẫu bên dưới sẽ điền cả username và mật khẩu mock công khai `VietKet@2026`. Mật khẩu này không phải mật khẩu đã seed vào PostgreSQL. `npm run dev` gọi backend thật chỉ điền username; người dùng tự nhập mật khẩu cấu hình qua `.env` khi seed.

Quy tắc nằm trong [demoCredentials.ts](../src/features/identity/demoCredentials.ts): chỉ tự điền mật khẩu khi ID và username khớp bộ tài khoản mẫu, tài khoản đang được bật và mode là `demo`. Mọi chế độ gọi API thật chỉ điền username, không đưa mật khẩu từ `.env` vào mã trình duyệt.

Ở chế độ `npm run dev`, thông tin được gửi đến `POST /api/v1/auth/login` của backend thật. Bộ ingestion seed sáu tài khoản, đọc `ALL_PASSWORD` hoặc mật khẩu riêng từ `.env` và lưu hash Argon2id tại `demo_user_credentials`. Backend cần triển khai tra username, xác minh hash, kiểm tra user enabled và trả UUID/role/scope theo contract. Frontend không lấy hash/mật khẩu từ API và không tự chuyển sang mock khi backend lỗi. Xem [hướng dẫn seed](../../docs/guide/Ingestion_data.md).

## Lỗi

Dùng cấu trúc lỗi chung trong [API_INTEGRATION.md](API_INTEGRATION.md). Ví dụ HTTP `401`:

```json
{
  "request_id": "req_example",
  "error": {
    "code": "INVALID_CREDENTIALS",
    "message": "Tài khoản hoặc mật khẩu không chính xác.",
    "retryable": false
  }
}
```

| HTTP | Code                | Hành vi UI                                                |
| ---- | ------------------- | --------------------------------------------------------- |
| 401  | INVALID_CREDENTIALS | Hiện lỗi chung, không phân biệt sai username hay password |
| 422  | VALIDATION_ERROR    | Báo thiếu trường hoặc sai kiểu dữ liệu                    |
| 429  | RATE_LIMITED        | Hiện thông báo an toàn do server trả về, không tự gửi lại |
| 503  | SERVICE_UNAVAILABLE | Cho phép người dùng thử lại bằng nút đăng nhập            |

Backend quyết định role, scope và trạng thái tài khoản. `X-Demo-User-Id` chỉ là cơ chế danh tính demo, không thay thế xác thực thật. Cookie/token, API khôi phục phiên bảo mật và đăng xuất phía server chưa được định nghĩa trong luồng hiện tại; cần thống nhất riêng khi triển khai xác thực thật. Response đăng nhập hiện tại chỉ trả `request_id` và `user`; không trả lại mật khẩu hoặc lưu mật khẩu trong log hay storage trình duyệt.

## Dữ liệu mock

Chạy `npm run dev:demo` trong thư mục `frontend`. Sáu tài khoản có mật khẩu giả dùng chung **`VietKet@2026`**, được kiểm tra trong [server.ts](../src/mocks/server.ts):

| Username                | Tên              | Role              |
| ----------------------- | ---------------- | ----------------- |
| trang.nguyen@vietket.vn | Nguyễn Thu Trang | marketing_analyst |
| nam.le@vietket.vn       | Lê Hoàng Nam     | regional_manager  |
| duc.vu@vietket.vn       | Vũ Minh Đức      | data_admin        |
| lan.tran@vietket.vn     | Trần Mai Lan     | hr_staff          |
| quan.ly.bac@vietket.example | Quản lý miền Bắc | regional_manager |
| quan.ly.trung@vietket.example | Quản lý miền Trung | regional_manager |

Mật khẩu mẫu là dữ liệu công khai phục vụ chạy thử. Sai mật khẩu trả 401; đúng mật khẩu vào ứng dụng với số liệu giả. Chế độ API thật gửi request đến backend theo cấu hình và không tự fallback sang mock.

“Quên mật khẩu?” hiện hướng dẫn liên hệ quản trị viên; chưa có endpoint tự đặt lại mật khẩu trong frontend.
