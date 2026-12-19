# Chat hỗ trợ ứng dụng và lịch sử liên tục

## Phạm vi đã thống nhất trong chat

Người dùng yêu cầu khung chat như chatbot thông thường, hiển thị toàn bộ lượt
trao đổi và thanh điều hướng theo ảnh tham khảo. Trò chuyện ngoài phân tích chỉ
gồm chào hỏi, giới thiệu khả năng và hướng dẫn dùng app; không mở rộng sang kiến thức chung.
Giữ nguyên schema DB, quyền truy cập và contract SQLAnswer cho câu hỏi phân tích.

## Luồng backend đề xuất

Thêm bước route_request vào đầu graph, trước get_schema/generate_sql.
Structured output chỉ phân loại analytics/greeting/capabilities/app_help/out_of_scope.
Nhánh analytics đi tiếp luồng UC1 hiện có; các nhánh khác dùng câu trả lời hỗ trợ
được viết sẵn, khớp tính năng đã triển khai. Không dùng model để sáng tác tính
năng/role hoặc truy vấn dữ liệu ở nhánh hỗ trợ. Nội dung vừa chứa lời chào vừa
yêu cầu số liệu phải đi analytics. Yêu cầu PII/SQL không được đi nhánh hỗ trợ để lách validator.

Lựa chọn của người triển khai: classifier có structured output thay vì bộ regex
chào hỏi rộng; tránh bắt nhầm câu hỏi dữ liệu. Đổi lại thêm một model call cho mỗi
lượt hỏi; ghi nhận trong token/latency. App-help trả hướng dẫn Chat, ví dụ câu hỏi,
đăng nhập demo, xem SQL, dừng/chờ làm rõ và giới hạn tính năng. Không đọc code/env
hoặc thông tin người dùng khác để sinh hướng dẫn. Không xây memory nhiều lượt UC4.

## Contract và lưu trữ

Giữ result.sql_answer cho kết quả phân tích. Thêm result.assistant_message:
{kind: greeting|capabilities|app_help|out_of_scope, answer_text: string} cho hỗ trợ.
Nhánh hỗ trợ có attempts=0, không gọi schema/validator/executor, run thành succeeded.
Không gắn status ok vào SQLAnswer khi không chạy SQL. Graph trả union nội bộ,
worker và safe serializers lưu metadata loại trả lời vào snapshot hiện có;
nội dung vẫn ở messages.content_safe. Không tạo results row cho hỗ trợ.
Scope snapshot/ownership/idempotency/cancellation giữ nguyên với cả hai loại.
Run cũ thiếu assistant_message vẫn đọc được; dữ liệu mock cập nhật cùng contract.

## Giao diện

- Giữ sidebar quản lý các phiên; vùng chính hiển thị lịch sử trong phiên liên tục,
  không dùng details thu gọn câu hỏi cũ. Tin người dùng bên phải, trợ lý bên trái.
- Render đầy đủ từng message theo thời gian, gắn kết quả giàu thông tin ở đúng run.
  Không lặp lại đáp án khi session snapshot và live run cùng cung cấp kết quả.
  Clarification user/assistant trong cùng run giữ đúng thứ tự; không gắn kết quả
  cuối vào tất cả câu làm rõ trước đó. Message cũ vẫn hiển thị khi thiếu run snapshot.
- Composer cố định dưới vùng cuộn. Enter gửi, Shift+Enter xuống dòng; giữ chống gửi
  lặp, idempotency và trạng thái run đang chờ. Nút về cuối xuất hiện khi đọc lượt cũ.
- Thanh mảnh bên phải: một vạch mỗi user message, bấm/keyboard để cuộn tới message,
  hover/focus xem tóm tắt câu hỏi và câu trả lời kế tiếp, đánh dấu đoạn đang xem.
  Đây là điều hướng trong phiên, không đổi selected run hay tạo API run mới.
  Nhiều lượt thì thanh có cuộn riêng; mobile thu gọn để không che nội dung.
- Tôn trọng prefers-reduced-motion, có aria-label, focus và điều khiển bàn phím.
- Chỉ hiện các nút SQL/nguồn/review/full result khi có dữ liệu tương ứng.
  Hỗ trợ thông thường không có badge lỗi thiếu dữ liệu hoặc hàng nút SQL rỗng.
- Không tự cuộn xuống cuối khi người dùng đang xem tin cũ; gửi câu hỏi mới thì
  theo dõi lượt mới. Có trạng thái chờ/lỗi/dừng hiện tại ở đúng vị trí.

## Kiểm chứng

Unit router: help/greeting không đụng DB tools, mixed requests đi analytics,
out_of_scope gợi ý phạm vi app, malformed output/error không giả thành dữ liệu.
API/worker persistence: hỗ trợ reload được, không results/query execution,
ownership/scopes giữ nguyên, SQLAnswer cũ không thay đổi. Test bằng DB fixture riêng.
Frontend: timeline order/no duplicate/clarifications, fallback messages, six SQL
statuses, no empty actions, navigator preview/click/keyboard, responsive và reduced motion.
Chạy Python tests, frontend tests/typecheck/build và xem UI trong trình duyệt.
Không đổi DB người dùng hoặc gọi provider thật để test khi chưa cần.

## Các file liên quan

backend schemas/uc01.py, agents/text_to_sql/{prompts,nodes,graph,state}.py,
worker.py, database/{run_state,repositories}.py; tests liên quan.
frontend api/contracts.ts, components/analysis.tsx, features/chat/ChatPage.tsx,
thêm chatTimeline.ts và ConversationNavigator.tsx, styles/index.css, mocks/server.ts.
Hướng dẫn backend cập nhật phạm vi hội thoại và cách dùng thanh điều hướng.
