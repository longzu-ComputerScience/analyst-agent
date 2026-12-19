# Đề xuất cải thiện UC01, UC02 và UC06

Rà soát ngày 04/12/2026 trên nhánh `release/full-integration`. Tài liệu này ghi nhận hành vi hiện tại, mức ảnh hưởng và cách kiểm tra từng thay đổi khi nhóm triển khai. [Đặc tả gốc của nhóm 24](../Nhom24_de_tai_09_analytics_agent.md)

## 1. UC01 · Tự sửa một số trường hợp kết quả rỗng bất thường

**Hiện tại.** Khi SQL chạy thành công nhưng trả về danh sách rỗng, `execute_sql` gán `no_data`. Vòng tự sửa của UC01 quay lại sinh SQL khi nhận lỗi thuộc nhóm có thể sửa, với ngân sách tối đa ba lần sinh. Ở luồng tích hợp, Reviewer vẫn có thể yêu cầu sinh lại SQL nếu phát hiện vấn đề cụ thể và còn ngân sách. UC01 chưa có bước tự nhận diện kết quả rỗng bất thường như đặc tả mô tả. [Đặc tả gốc UC01](../Nhom24_de_tai_09_analytics_agent.md#L169) · [Rẽ nhánh của graph](../../../backend/src/analytics_backend/agents/text_to_sql/graph.py#L94) · [Xử lý kết quả SQL](../../../backend/src/analytics_backend/agents/text_to_sql/nodes.py#L351) · [Luồng sửa theo Reviewer](../../../backend/src/analytics_backend/agents/text_to_sql/nodes.py#L474)

**Lịch sử Git.** Commit `6097960` ngày 25/10 đã có cả hành vi `no_data` và test `test_empty_is_not_retry`. Hai phần này có trước merge `a7a5394` của `fix-demo`. Trong nhánh demo, `53d1cae` bổ sung cách xử lý lỗi `CARTESIAN_JOIN_BLOCKED`; `dcf1471` cải thiện việc Reviewer chọn sửa SQL hay sửa lời diễn giải. Lịch sử này xác nhận việc dừng ở `no_data` là hành vi có test từ sớm. Nhánh phát hiện rỗng bất thường theo đặc tả vẫn còn thiếu. [Test kết quả rỗng](../../../backend/tests/test_agent.py#L222)

**Đề xuất.** Bắt đầu bằng một trường hợp xác định được từ schema hoặc từ điển đã duyệt. Ví dụ, truy vấn liệt kê đơn trả rỗng và dùng `orders.order_status = 'đã giao'`, trong khi giá trị chuẩn là `delivered`. Khi có ánh xạ rõ ràng và còn ngân sách, cho phép một lần sửa trong tổng ba lần sinh SQL, ghi lý do vào trace và đưa SQL mới qua validator, quyền người dùng và cổng chi phí hiện có. Giữ nguyên kỳ, miền và các điều kiện còn lại. Trả `no_data` nếu thiếu tín hiệu đáng tin hoặc câu đã sửa vẫn rỗng. Phạm vi ban đầu là tập dòng rỗng, vì một truy vấn tổng hợp trả một dòng có số 0 là trường hợp riêng. [Ràng buộc trạng thái đơn](../../../data/sql/vietket_analytics.sql#L84)

**Ảnh hưởng dự kiến · Vừa.** Thay đổi nằm ở đường đi sau `execute_sql` và chạm vùng dùng chung với Reviewer, checkpoint và duyệt chi phí. Tái dùng ngân sách sửa và rẽ nhánh sinh SQL hiện có. Kiểm tra ba tình huống chính: trạng thái sai có ánh xạ thì sửa đúng một lần, bộ lọc hợp lệ trả rỗng thì vẫn `no_data`, và SQL sửa sau một lượt đã duyệt phải được kiểm tra theo fingerprint mới. Với approved preview, giữ quy tắc đã duyệt cho phạm vi xem trước.

## 2. UC02 · Đo EX khi bật và tắt ngữ cảnh semantic

**Hiện tại.** Backend đã có `UC02_SQL_CONTEXT_ENABLED` để bật/tắt ngữ cảnh semantic cho đường sinh SQL. Runner UC02 so sánh các chiến lược retrieval và đo citation. Runner benchmark UC01 khởi tạo agent riêng mà chưa truyền `semantic_layer`, nên chỉ đổi biến môi trường rồi chạy nguyên lệnh benchmark hai lần vẫn chưa tạo được hai cấu hình SQL cần đo. Mục nghiệm thu yêu cầu báo cáo cả hai EX và mức chênh lệch tối thiểu 15 điểm phần trăm. [Cấu hình backend](../../../backend/src/analytics_backend/config.py#L46) · [Khởi tạo semantic trong worker](../../../backend/src/analytics_backend/worker.py#L85) · [Khởi tạo agent trong benchmark UC01](../../../evals/uc01/runner.py#L242) · [Phạm vi benchmark UC02](../../../evals/uc02/README.md)

**Lịch sử Git.** Commit `288d8c1` ngày 09/11 thêm công tắc này. [Review tích hợp UC02](../UC02_Integration_Review.md#L24) đã ghi nhận phép đo EX bật/tắt còn thiếu trước merge `fix-demo`. Commit `dcf1471` cải thiện việc tra metric theo tên/alias và cấp nguồn cho luồng sinh SQL. Cả hai runner eval nằm ngoài diff của merge `a7a5394`.

**Đề xuất.** Thêm chế độ so sánh vào phần eval, tái dùng chấm EX và gold SQL của UC01. Bắt đầu với 13 câu có nhãn `metric_definition` trong benchmark hiện có. Cấu hình bật cần khởi tạo và truyền retriever thực vào agent. Cấu hình tắt dùng cùng agent với ngữ cảnh SQL semantic bị tắt. Giữ cùng model, prompt tĩnh, quyền, transport, trạng thái Reviewer, chính sách chi phí, snapshot dữ liệu và bộ câu hỏi. Ghi release RAG ở lượt bật và kiểm tra trace để phát hiện cấu hình bật nhưng retrieval không hoạt động. Báo riêng EX bật, EX tắt, chênh lệch theo điểm phần trăm và các ca đổi kết quả. [Bộ câu hỏi benchmark hiện tại](../../../evals/uc01/questions/full_benchmark.jsonl)

**Ảnh hưởng dự kiến · Thấp.** Thay đổi tập trung vào runner và báo cáo eval. Có thể kiểm tra cấu hình bằng vài ca trước, rồi đo toàn bộ tập phụ thuộc định nghĩa khi chuẩn bị nghiệm thu. Bộ 20 câu retrieval tiếp tục đo truy xuất/citation. Bộ 9 câu mở rộng dùng khi nhóm cần kiểm tra tri thức mới; phép đo EX dùng các câu SQL hiện có.

## 3. UC06 · Bổ sung bằng chứng fan-out bằng truy vấn kiểm tra giới hạn

**Hiện tại.** Reviewer kiểm tra cấu trúc SQL đã làm sạch, intent, kết quả và lời diễn giải. Nó có thể phát hiện nguy cơ fan-out từ cấu trúc JOIN. `SqlReviewer` chỉ nhận model review và thiếu đường thực thi truy vấn kiểm tra nhỏ theo đặc tả. Ví dụ, một phát hiện có thể chỉ rõ việc nối `orders` với `payments` gây nguy cơ nhân đơn, còn số dòng tăng bao nhiêu cần bằng chứng được đo thực tế. [Mã Reviewer](../../../backend/src/analytics_backend/agents/reviewer/reviewer.py#L57) · [Đặc tả gốc UC06](../Nhom24_de_tai_09_analytics_agent.md#L317)

**Lịch sử Git.** Từ commit `8711cec` ngày 07/11, [thiết kế riêng của UC06](../UC06_REVIEWER.md#L9) đã ghi rõ Reviewer không gọi SQL executor. Đây là giới hạn kiến trúc có chủ đích từ đầu. Trên `fix-demo`, `93739c0` tăng lượng bằng chứng kết quả có thể gửi an toàn và thêm xử lý khi thiếu bằng chứng. `dcf1471` tiếp tục phân biệt sửa lời diễn giải với sửa SQL. [Skill Reviewer hiện hành](../../../skills/sql-review/SKILL.md) vẫn giữ giới hạn thực thi SQL. Git xác nhận quyết định về quyền của thành phần; lý do nhóm chấp nhận sai khác với đặc tả gốc cần đối chiếu với nhóm.

**Đề xuất.** Bắt đầu với đúng một mẫu kiểm tra fan-out đã duyệt, ví dụ đối chiếu số dòng JOIN và số đơn phân biệt cho một truy vấn `orders`–`payments` có cấu trúc mà backend hỗ trợ. Backend dựng truy vấn kiểm tra từ cấu trúc đã xác thực và giữ các bộ lọc gốc. Reviewer nhận hai số tổng hợp làm bằng chứng; backend thực thi bằng quyền của người hỏi qua validator, executor/MCP và kiểm tra chi phí hiện có. Đặt ngân sách chi phí và timeout riêng cho phép kiểm tra. Bỏ qua khi truy vấn vượt ngưỡng, có cấu trúc chưa hỗ trợ hoặc đang dùng approved preview. Khi thiếu số đo, giữ kết luận ở mức bằng chứng cấu trúc. Cập nhật hợp đồng skill để mô tả đúng nguồn số liệu và quyền của Reviewer.

**Ảnh hưởng dự kiến · Vừa đến cao.** Đây là thay đổi chạm nhiều nhất tới vùng `fix-demo` đã sửa vì nối thêm một đường từ bước review sang validator, policy, cổng chi phí và executor. Giữ `ReviewReport` hiện có và đưa bằng chứng vào finding. Kiểm tra ca fan-out thật, JOIN hợp lệ, truy vấn bị chặn theo quyền/chi phí và trường hợp quay về bằng chứng cấu trúc. Đồng thời kiểm tra quy tắc sửa lời diễn giải không phát sinh truy vấn lại.

## Thứ tự triển khai

1. **UC02** có thể làm độc lập trong eval khi nhóm cần chuẩn bị đo nghiệm thu.
2. **UC01** nên làm tiếp bằng ca lỗi rỗng hẹp, dựa trên từ điển đã duyệt, rồi kiểm tra lại retry, checkpoint và duyệt chi phí.
3. **UC06** cần thống nhất cách đáp ứng đặc tả với nhóm trước khi mở thêm đường lấy bằng chứng từ DB.
