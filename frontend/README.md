# Khởi chạy frontend

Yêu cầu Node.js 22.12+ và npm. Các lệnh dưới đây chạy trong thư mục `frontend`.

## 1. Cài thư viện

```bash
npm ci
```

`npm ci` cài đúng các phiên bản thư viện đã chốt trong `package-lock.json`, giúp mọi người dùng cùng bộ thư viện. Nếu đã có `node_modules`, lệnh sẽ xóa thư mục đó rồi cài lại; không sửa `package.json` hay file lock. Nếu hai file này không khớp, lệnh sẽ báo lỗi.

Chạy khi mới tải dự án hoặc cần cài lại thư viện theo file lock; không cần chạy mỗi lần mở frontend. Khi thêm hoặc cập nhật thư viện, dùng `npm install` để cập nhật file lock.

## 2. Chọn một chế độ chạy

### Kết nối backend thật

```bash
npm run dev
```

Khởi động Vite để phát triển giao diện, tự cập nhật khi sửa code. Frontend gọi API thật qua `/api/v1`; Vite mặc định chuyển các request `/api` đến `http://127.0.0.1:8000`. Cần chạy backend có các API tương ứng để đăng nhập và dùng chức năng. Nếu backend chưa chạy hoặc thiếu API, các thao tác đó sẽ báo lỗi, không tự chuyển sang dữ liệu mẫu.

Có thể đổi `API_PROXY_TARGET` và `VITE_API_BASE_URL` trong file `frontend/.env.local` theo mẫu `frontend/.env.example`.

### Xem giao diện với dữ liệu mẫu

```bash
npm run dev:demo
```

Lệnh này chạy Vite với `--mode demo`. Code frontend nhận biết chế độ đó và dùng bộ mô phỏng API (mock) trong trình duyệt thay cho backend thật. Dùng để xem, thử giao diện khi chưa có backend; dữ liệu là giả, không chạy SQL hay gọi AI thật. Các thay đổi dữ liệu mẫu được lưu trong localStorage nên tải lại trang vẫn có thể còn dữ liệu đã thử.

Hai chế độ đều mở trang đăng nhập tại http://127.0.0.1:5173/login. Chỉ chạy một chế độ tại một thời điểm; nhấn `Ctrl+C` để dừng trước khi đổi chế độ.

Trong `npm run dev:demo`, chọn một trong sáu tài khoản mẫu để tự điền username và mật khẩu mock công khai `VietKet@2026`, rồi bấm Đăng nhập. `npm run dev` gọi backend thật chỉ điền username; nhập mật khẩu đã cấu hình trong `.env` khi seed. Không đưa mật khẩu thật vào frontend. Chi tiết xem [LOGIN_API.md](docs/LOGIN_API.md).

## Reset dữ liệu mock

Khi muốn đưa dữ liệu mẫu về trạng thái ban đầu để thử lại, chạy trong thư mục `frontend` (dừng server hiện tại bằng `Ctrl+C` trước):

```bash
npm run dev:demo:reset
```

Lệnh khởi động chế độ demo và mở trang reset. Nếu server demo đang chạy, có thể mở trực tiếp http://127.0.0.1:5173/chat?resetMock=1 hoặc mở DevTools (`F12`), chọn Console và chạy:

```js
window.vietketMock.reset();
```

Reset khôi phục dữ liệu mẫu của **mọi tài khoản trên cùng địa chỉ web**, gồm phiên trò chuyện, run, phê duyệt, bộ nhớ và tri thức; các thay đổi thử nghiệm sẽ mất. Trang chuyển về `/chat`, giữ tài khoản đang chọn. Nếu mở nhiều tab, tải lại các tab còn lại sau khi reset. Nếu dùng host hoặc cổng khác, thay URL bằng đúng địa chỉ đang mở vì localStorage được tách theo origin.

Chức năng này chỉ có ở chế độ demo, không áp dụng khi chạy `npm run dev` và không thay đổi dữ liệu backend/PostgreSQL.

## Đường dẫn giao diện

Tài liệu thiết kế hệ thống mô tả các màn hình và endpoint API, không ấn định URL trang giao diện. Frontend dùng các URL tiếng Anh dưới đây; nội dung giao diện giữ tiếng Việt.

| Trang                 | Route                         |
| --------------------- | ----------------------------- |
| Đăng nhập             | `/login`                      |
| Hỏi đáp mới           | `/chat`                       |
| Phiên trò chuyện      | `/chat/:sessionId`            |
| Phân tích nguyên nhân | `/chat/:sessionId/root-cause` |
| Báo cáo               | `/reports`                    |
| Tri thức              | `/knowledge`                  |
| Phê duyệt             | `/approvals`                  |
| Đánh giá              | `/evaluations`                |

Bộ nhớ cá nhân mở bằng hộp thoại từ menu tài khoản. Các URL tiếng Việt cũ được chuyển sang URL mới, giữ query và hash. Các endpoint `/api/v1/...` giữ theo thiết kế hệ thống; xem [đối chiếu API](docs/API_INTEGRATION.md#đối-chiếu-với-thiết-kế-hệ-thống).

## Phân tích nguyên nhân

Từ một kết quả Hỏi đáp, bấm **Phân tích nguyên nhân** để xem yếu tố nào đóng góp vào biến động theo danh mục, kênh bán, miền hoặc nhà bán hàng. Nhập hiện tượng cần kiểm tra, bắt đầu phân tích, sau đó thêm/bỏ/sắp xếp các chiều được phép và xác nhận kế hoạch để thực thi.

Màn hình hiển thị tiến trình từng bước, bảng đóng góp, SQL dẫn chứng và các giới hạn của kết luận. Có thể mở bằng chứng từng bước và xuất HTML khi lượt phân tích thành công. Đóng góp số học giúp khoanh vùng yếu tố cần kiểm tra, chưa tự chứng minh quan hệ nhân quả. Trong chế độ demo, dữ liệu và SQL đều là minh họa. Chi tiết API xem [API_INTEGRATION.md](docs/API_INTEGRATION.md#dữ-liệu-cho-màn-hình-phân-tích-nguyên-nhân).

## Báo cáo kinh doanh

Mở `/reports`, bấm **Tạo lượt chạy mới**, chọn kỳ tháng/quý/năm và phạm vi dữ liệu được cấp. Trang mặc định chọn tháng vừa kết thúc; có thể đổi kỳ trước khi tạo. Theo dõi tiến trình, phản hồi yêu cầu bổ sung hoặc dừng lượt đang chạy trong phần chi tiết.

Danh sách có tìm kiếm tên/người tạo và bộ lọc kỳ, phạm vi, trạng thái. Số tổng quan chỉ tính trên dữ liệu đã tải; dùng **Tải thêm báo cáo** nếu còn trang lịch sử. Bấm **Chi tiết** để xem KPI, biểu đồ, nguồn và giới hạn dữ liệu; **Xem** mở bản HTML trong ngăn bên phải, **Tải HTML** lưu báo cáo đã hoàn tất. Demo dùng số liệu minh họa, giữ đúng kỳ và phạm vi đã chọn. Lập lịch tự động chưa được hỗ trợ. Chi tiết xem [API_INTEGRATION.md](docs/API_INTEGRATION.md#dữ-liệu-cho-màn-hình-báo-cáo).

## Phê duyệt truy vấn

Tài khoản quản trị dữ liệu mở `/approvals` để xem yêu cầu chờ duyệt, đã duyệt và đã từ chối. Có thể tìm theo mã/người gửi/nội dung SQL, lọc theo ngưỡng chi phí và sắp xếp theo thời gian hoặc chi phí. Danh sách tự cập nhật mỗi 15 giây; nút **Chi tiết** mở SQL đầy đủ, lý do, ước lượng tài nguyên và các phương án thay thế.

Chọn **Phê duyệt**, **Từ chối** hoặc **Chọn phương án này**, kiểm tra lại nội dung rồi xác nhận với ghi chú tùy chọn. Nếu yêu cầu thay đổi hoặc đã được xử lý, đọc bản mới trước khi quyết định. Duyệt chi phí không cấp thêm quyền đọc dữ liệu. Lịch sử hiển thị người xử lý, thời gian và ghi chú/phương án khi API cung cấp.

## Hướng tích hợp Docker tiếp theo

Frontend hiện chạy bằng npm; Compose ở thư mục gốc hiện chỉ chạy PostgreSQL. Tích hợp Docker cho frontend sẽ thực hiện khi backend đã sẵn sàng, frontend đã chạy được với API thật và cần chạy thử hoặc triển khai toàn hệ thống bằng Compose. Xem điều kiện bắt đầu, các file cần tạo và trình tự thực hiện trong [DOCKER_INTEGRATION_PLAN.md](docs/DOCKER_INTEGRATION_PLAN.md).

## Kiểm tra và build

Chạy trong thư mục `frontend`:

```bash
npm run typecheck
npm test
npm run build
```

Các lệnh lần lượt kiểm tra kiểu TypeScript, chạy test và tạo bản build vào `dist/`. `npm run build` dùng API thật; `npm run build:demo` tạo bản dùng dữ liệu mẫu. Test của frontend kiểm tra code và hành vi mô phỏng; cần kiểm tra tích hợp riêng khi có backend thật.

## Cây thư mục frontend

```text
frontend/
├── docs/
│   ├── API_INTEGRATION.md    # API chung, kiểu dữ liệu và luồng xử lý
│   ├── DOCKER_INTEGRATION_PLAN.md # Kế hoạch tích hợp Docker khi backend sẵn sàng
│   ├── LOGIN_API.md          # API và dữ liệu đăng nhập
│   └── SESSION_API.md        # Lịch sử, ghim, đổi tên và xóa phiên
├── public/                  # Tài nguyên tĩnh, gồm favicon.svg
├── src/
│   ├── api/                 # Kiểu dữ liệu, HTTP client, endpoint, SSE, HTML
│   ├── app/                 # Router, danh tính, bố cục và theo dõi run
│   ├── components/          # Thành phần giao diện dùng chung
│   ├── features/
│   │   ├── approvals/       # Phê duyệt truy vấn
│   │   ├── chat/            # Hỏi đáp và lịch sử trò chuyện
│   │   ├── evaluations/     # Kết quả đánh giá
│   │   ├── identity/        # Đăng nhập
│   │   ├── knowledge/       # Quản lý tri thức và index
│   │   ├── memories/        # Bộ nhớ cá nhân
│   │   ├── reports/         # Báo cáo kinh doanh
│   │   └── root-cause/      # Phân tích nguyên nhân
│   ├── mocks/               # Dữ liệu mẫu, API mô phỏng và reset
│   ├── styles/              # CSS chung
│   ├── main.tsx             # Điểm khởi tạo ứng dụng
│   └── vite-env.d.ts        # Khai báo kiểu môi trường Vite
├── tests/                   # Test API, mock, quản lý phiên và kỳ báo cáo
├── .env.example             # Mẫu cấu hình API cho frontend
├── .gitignore               # File và thư mục không đưa vào Git
├── .prettierrc.json          # Cấu hình định dạng code
├── index.html               # HTML đầu vào
├── package.json             # Thư viện và lệnh npm
├── package-lock.json        # Phiên bản thư viện đã chốt
├── README.md                # Hướng dẫn chạy và mục lục tài liệu
├── tsconfig.json            # Cấu hình TypeScript
└── vite.config.ts           # Cấu hình Vite, React, Tailwind và proxy API
```

Các mục phát sinh hoặc chỉ dùng cục bộ như `node_modules/`, `dist/`, `.validation/`, `*.tsbuildinfo` và `.env.local` được bỏ qua trong cây trên; xem [.gitignore](.gitignore).

## Tài liệu trong docs

Đọc tài liệu tích hợp API trước, sau đó xem chi tiết đăng nhập hoặc quản lý phiên khi cần. Khi chuẩn bị chạy thử hoặc triển khai toàn hệ thống, đọc kế hoạch tích hợp Docker. Các liên kết mã nguồn trong tài liệu trỏ đến file có sẵn trong frontend.

| Tài liệu                                                      | Nội dung                                                                                                         |
| ------------------------------------------------------------- | ---------------------------------------------------------------------------------------------------------------- |
| [API_INTEGRATION.md](docs/API_INTEGRATION.md)                 | Địa chỉ, header, danh sách endpoint, dữ liệu frontend sử dụng, vòng đời run, SSE và yêu cầu khi nối backend.     |
| [LOGIN_API.md](docs/LOGIN_API.md)                             | Request/response đăng nhập, xử lý lỗi, khôi phục danh tính và tài khoản mẫu để thử giao diện.                    |
| [SESSION_API.md](docs/SESSION_API.md)                         | Quy tắc lịch sử, ghim, đổi tên, xóa phiên, quyền chủ sở hữu và khôi phục dữ liệu mẫu.                            |
| [DOCKER_INTEGRATION_PLAN.md](docs/DOCKER_INTEGRATION_PLAN.md) | Điều kiện và thời điểm bắt đầu tích hợp Docker, các cấu hình cần tạo, trình tự thực hiện và tiêu chí hoàn thành. |
