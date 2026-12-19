# API quản lý phiên trò chuyện

Tài liệu mô tả thao tác ghim, đổi tên và xóa phiên. Đây là **phần mở rộng đề xuất** so với API nền trong tài liệu thiết kế hệ thống. Frontend đã gọi và mock đã hỗ trợ; cần thống nhất và triển khai phía backend trước khi dùng với API thật.

Dùng prefix `/api/v1`, cấu trúc lỗi và header danh tính trong [API_INTEGRATION.md](API_INTEGRATION.md). Server kiểm tra quyền theo chủ phiên. Kiểu `Session`, `SessionDetail` và `UpdateSession` nằm trong [contracts.ts](../src/api/contracts.ts); các request nằm trong [endpoints.ts](../src/api/endpoints.ts).

## Metadata và thứ tự lịch sử

Session bổ sung `pinned?: boolean`, mặc định `false` nếu thiếu. GET danh sách/chi tiết phiên trả trường này cùng `title`, `created_at` và `updated_at`. Sắp xếp ghim trước, sau đó `updated_at` (hoặc `created_at`) mới nhất. Backend cần sắp xếp trên toàn bộ dữ liệu trước khi phân trang bằng cursor; frontend sắp lại các trang đã tải theo cùng thứ tự.

Nút “Hỏi đáp mới” chỉ mở bản nháp trong giao diện. Lần gửi câu hỏi đầu tiên mới gọi POST tạo session rồi POST tạo run; các câu tiếp theo dùng cùng session. GET lịch sử chỉ nên trả phiên đã có câu hỏi được nhận. Mock đã lọc phiên trống để tránh mục lịch sử thừa khi tạo run đầu thất bại.

## Đổi tên, ghim và bỏ ghim

`PATCH /api/v1/sessions/{session_id}` nhận `title` và/hoặc `pinned`, ít nhất một trường:

```json
{ "title": "Phân tích GMV quý 3", "pinned": true }
```

Đổi tên gửi riêng `{ "title": "..." }`; ghim/bỏ ghim gửi riêng `{ "pinned": true }` hoặc `{ "pinned": false }`. Title được trim và có 1–120 ký tự. Pinned phải là boolean. Không nhận owner, role hoặc scope trong payload; chỉ chủ phiên được sửa.

HTTP `200` trả metadata Session, ví dụ:

```json
{
  "request_id": "req_example",
  "session_id": "ses_example",
  "owner_id": "demo-marketing",
  "title": "Phân tích GMV quý 3",
  "pinned": true,
  "created_at": "2026-10-23T08:00:00Z",
  "updated_at": "2026-10-23T08:10:00Z"
}
```

Lỗi `422/VALIDATION_ERROR` nếu dữ liệu không hợp lệ hoặc ngoài allowlist; `404/NOT_FOUND` nếu không tồn tại/không thuộc user. PATCH đặt giá trị cụ thể để gửi lại cùng payload không đảo ghim hai lần. Frontend không tự retry các thao tác cập nhật.

## Xóa

`DELETE /api/v1/sessions/{session_id}`, không có body, trả `204` không có JSON. UI có bước xác nhận. Xóa phiên đang mở chuyển về khung chat trống `/chat` mà không tạo phiên mới; xóa phiên khác giữ nguyên phiên đang mở.

Phiên, messages và run liên quan không còn truy cập được sau khi xóa. Mock xóa các run, approval và bản ghi idempotency liên quan; giữ nguyên bộ nhớ cá nhân. Backend có thể dùng xóa mềm nhưng cần giữ hành vi API nhất quán.

Nếu còn run chưa kết thúc (`queued`, `running`, `waiting_input`, `waiting_approval`), trả `409/SESSION_BUSY` và hướng dẫn dừng lượt hiện tại trước khi xóa. Không tự báo worker đã dừng. User dùng thao tác Dừng hiện có, chờ GET run kết thúc rồi xóa lại. Không tồn tại/không thuộc chủ sở hữu trả `404/NOT_FOUND`.

Thành công sẽ làm mới lịch sử và bỏ cache phiên/run bị xóa. Lỗi giữ nguyên hộp thoại để hiển thị thông báo an toàn và cho người dùng thử lại.

## Khôi phục dữ liệu mẫu

Trong chế độ `npm run dev:demo`, các thao tác được lưu vào localStorage qua lớp API chung. Mở `http://127.0.0.1:5173/chat?resetMock=1` hoặc chạy `window.vietketMock.reset()` trong Console của trình duyệt để khôi phục bộ dữ liệu mẫu ban đầu.

Reset ảnh hưởng dữ liệu mẫu của mọi tài khoản trên cùng origin, gồm phiên, run, phê duyệt, bộ nhớ và tri thức; các thay đổi thử nghiệm sẽ mất. Tài khoản đang chọn trong sessionStorage được giữ lại và trang chuyển về `/chat`. Nếu mở nhiều tab, tải lại các tab còn lại sau khi reset.

Cơ chế này được đăng ký trong [controls.ts](../src/mocks/controls.ts), chỉ ở chế độ demo; không có endpoint reset backend và không có hiệu lực khi chạy `npm run dev`.
