# Tích hợp UC04–UC07 và đánh giá ảnh hưởng

Cập nhật: **07/11/2026**. Phạm vi: ghép `dev` có UC07 vào nhánh `feat/uc04-memory-state`, giải quyết conflict và kiểm thử bản code cục bộ. Kết quả này không xác nhận CI GitHub hoặc những nhánh sẽ merge sau đó.

Bản review ngày 06/11/2026 chỉ đối chiếu UC04 với **thiết kế** UC07. Nội dung dưới đây thay thế bản đối chiếu đó bằng tình trạng **code đã tích hợp**; các yêu cầu mở rộng chưa kiểm chứng được ghi riêng ở cuối.

## Kết luận về mức độ ảnh hưởng

**Hai UC giao nhau ở một số điểm tập trung, nhưng đó là phần quan trọng của Chat: graph, worker và vòng đời trạng thái.** Không cần viết lại toàn bộ nghiệp vụ của hai UC, tuy nhiên không thể giải quyết conflict bằng cách chọn toàn bộ code của một phía.

UC04 vẫn phụ trách ngữ cảnh hội thoại, câu hỏi nối tiếp, sở thích và trạng thái phân tích đã chốt. UC07 bổ sung ước tính chi phí, chờ quyết định, lưu SQL riêng và tiếp tục truy vấn được duyệt. Bản ghép giữ cả hai chức năng và phân biệt xác nhận bộ nhớ với phê duyệt SQL.

**Kiểm thử tự động trước lượt smoke AI thật chưa phát hiện hồi quy của phần ghép.** Lượt thử AI thật ban đầu phát hiện sai lệch kỳ tương đối trong UC04; bản sửa sau đó đã đạt lại 5/5 ca chọn lọc và 252 test Python. Xem hai phần bổ sung cuối tài liệu để đối chiếu trước/sau. Điều này chưa chứng minh full eval với model/dataset thật giữ nguyên kết quả. Có thể hoãn full eval tới đợt tích hợp cuối, nhưng vẫn cần kiểm thử tự động và thử nhanh các luồng bị ảnh hưởng sau mỗi lần merge.

## Sáu file conflict đã được xử lý

Các đường dẫn dưới đây tính từ thư mục gốc repository. Mức ảnh hưởng biểu thị hậu quả nếu ghép sai, không phải khẳng định bản hiện tại đang có lỗi.

| File | Cách ghép đã thực hiện | Mức ảnh hưởng |
|---|---|---|
| `.env.example` | Giữ `UC04_INPUT_BUDGET`; bổ sung ngưỡng chi phí, số dòng quét và cấu hình kho SQL UC07. | Thấp về code; cấu hình sai vẫn có thể khiến nhiều truy vấn chờ duyệt ngoài dự kiến. |
| `README.md` | Ghi nhận cả bộ nhớ UC04 và EXPLAIN/phê duyệt/resume UC07, giữ các giới hạn đánh giá còn lại. | Thấp, chỉ tài liệu. |
| `backend/src/analytics_backend/agents/text_to_sql/graph.py` | Truyền cả `approvals` và `preference_writer` vào nodes. Giữ nhánh kết thúc khi UC04 đã trả lời trực tiếp; thêm nhánh khôi phục SQL UC07 trước luồng thông thường. | Cao tại điểm điều phối: ghép sai có thể chạy SQL cho yêu cầu chỉ ghi nhớ hoặc sinh SQL lại khi resume. |
| `backend/src/analytics_backend/agents/text_to_sql/nodes.py` | Giữ xử lý bộ nhớ, đơn vị và cách trình bày UC04; ghép EXPLAIN, phê duyệt và thông báo lỗi UC07 trước thực thi SQL. | Cao tại bước thực thi; nghiệp vụ hai UC vẫn được giữ riêng. |
| `backend/src/analytics_backend/main.py` | Đăng ký cả router `memories` và `approvals`, giữ cơ chế review ghi chú UC04. | Vừa: bỏ một phía sẽ mất API tương ứng. |
| `backend/src/analytics_backend/worker.py` | Giữ `AnalyticsModel`, chuẩn bị ngữ cảnh và ghi sở thích; thêm cấu hình chi phí cho executor, `ApprovalService` và xử lý `ApprovalPaused`. | Cao tại vòng đời job: pause phải giữ run chờ duyệt, không công bố kết quả như một lượt bình thường. |

## Những điểm nối đã tích hợp

### 1. Phân biệt lượt mới với tiếp tục truy vấn đã duyệt

Nếu chưa có SQL cần khôi phục, graph đi vào route/planner bình thường. UC04 có thể trả lời ngay cho yêu cầu chỉ ghi nhớ, hỏi làm rõ hoặc yêu cầu xác nhận sở thích; những nhánh này không cấp quyền chạy SQL.

Khi tiếp tục UC07, `restore_query` lấy SQL nguồn đã lưu qua `ApprovalService.resume_sql()`, rồi chuyển tới validate. Luồng resume hợp lệ không chạy lại route/planner/sinh SQL. SQL được validate lại theo quyền hiện tại và phải khớp fingerprint đã ràng buộc; không tái dựng từ SQL đã che literal trong bộ nhớ UC04.

### 2. Chờ duyệt và vòng đời worker

Worker gắn `ApprovalService` vào `UC01Agent`. Khi cần duyệt, service lưu interaction `approval`, chuyển run sang `waiting_approval` và phát `ApprovalPaused`. Graph giữ exception điều khiển này; worker hoàn tất job hiện tại mà không gọi `finish()` để công bố kết quả phân tích.

API quyết định phê duyệt xếp job tiếp tục. Hủy khi đang chờ cũng đánh thức worker để xác nhận hủy và đóng phê duyệt liên quan. Cơ chế lease/cancellation được giữ.

### 3. Checkpoint UC04, checkpoint UC07 và kho SQL

| Dữ liệu | Nơi giữ và vai trò |
|---|---|
| Tiến trình UC04 | Snapshot `uc04.run`, gồm intent, kế hoạch lượt hỏi, thông tin xác nhận sở thích và cách trình bày. |
| Phân tích đã chốt của phiên | Snapshot `uc04.analysis`, được trỏ tới qua `session_memory.checkpoint_ref`. |
| Tiến trình phê duyệt UC07 | Subgraph riêng dùng `interrupt`/`Command(resume=...)` và `EventCheckpointer`, lưu trong cơ chế event hiện có. |
| SQL để thực thi sau duyệt | `QueryStore` riêng, tham chiếu từ `query_executions`, kèm hash và SQL nguồn đã lưu. SQL hiển thị là bản đã che giá trị nhạy cảm. |

Graph Chat bên ngoài vẫn dùng `compile().invoke(...)`; **không chuyển toàn bộ graph sang native checkpoint**. Native pause/resume thuộc subgraph phê duyệt UC07. Không dùng con trỏ phân tích UC04 làm con trỏ thực thi UC07.

Kho SQL phải tồn tại qua lần khởi động lại worker. Compose hiện gắn volume `uc07_queries` cho kho này. Test đã đổi đối tượng worker/saver để kiểm tra phục hồi; chưa thay thế thử restart toàn bộ container ứng dụng thực tế.

### 4. Điều kiện chốt trạng thái phân tích

`Worker.finish()` chỉ chốt trạng thái phân tích khi answer là `ok`/`no_data` và execution thành công. Chờ duyệt, từ chối hoặc hủy không công bố kết quả phân tích mới. Run bị từ chối có thể kết thúc `succeeded` về mặt xử lý yêu cầu, nhưng không có nghĩa SQL đã chạy thành công.

Quy tắc này nói về **trạng thái phân tích đã chốt**, không phải mọi dữ liệu bộ nhớ. Sở thích người dùng được xác nhận hợp lệ có thể được lưu trước bước phê duyệt SQL; phần tóm tắt hội thoại cũng có vòng đời riêng.

### 5. Phương án xem trước và intent

UC07 hiện chỉ tạo phương án xem trước giới hạn tối đa 100 dòng, và chỉ đề xuất khi EXPLAIN cho thấy rẻ hơn. Phương án không tự đổi chỉ số hoặc khoảng thời gian; kết quả được đánh dấu có thể thiếu dữ liệu.

Tình huống trong thiết kế cũ “đổi cả năm thành 30 ngày rồi hỏi nối tiếp” **chưa phải chức năng đã triển khai hoặc đã kiểm chứng**. Nếu sau này thêm phương án đổi phạm vi nghiệp vụ, phải bổ sung intent hiệu lực tương ứng trước khi chốt bộ nhớ UC04 và kiểm thử câu hỏi nối tiếp.

### 6. API, frontend và schema

- Giữ riêng `memory_confirmation`/`memory_action` của UC04 và interaction `approval`/API quyết định UC07. Xác nhận sở thích không cấp quyền duyệt SQL.
- Phê duyệt vẫn cần vai trò phù hợp và quyền `approval:decide`; truy vấn tiếp tục chịu quyền và phạm vi dữ liệu của người hỏi.
- Frontend nhận `approval.required` và các trường SQL an toàn/chi phí, đồng thời giữ interaction bộ nhớ.
- UC07 dùng các bảng phê duyệt, thực thi truy vấn và event hiện có. Lần ghép không thêm migration, không ghi đè `002_uc04_session_memory.sql` hay thay thế kho checkpoint UC04.

## Kiểm thử đã chạy ngày 07/11/2026

| Hạng mục | Kết quả | Phạm vi bằng chứng |
|---|---|---|
| Toàn bộ pytest với database kiểm thử riêng trên PostgreSQL Docker | **238 passed in 87.49s**, không có test skip. | Backend, db-tools, API, UC04, UC07, PostgreSQL integration và runner UC07 trên fixture. |
| Chạy lại pause/resume sau khi bổ sung so sánh chính xác SQL | **6 passed in 12.55s**. | Approve/reject/cancel, mỗi quyết định chạy với và không có planner UC04. |
| Frontend | **16 test files, 164 tests passed**. | Bộ kiểm thử frontend hiện có sau ghép. |
| `npm run typecheck`, `npm run build` | Đạt. | Kiểm tra kiểu và production build. |
| `docker compose config --quiet` | Đạt. | Cấu hình hợp lệ; không phải thử triển khai toàn bộ ứng dụng. |
| Kiểm tra diff/conflict | Đạt. | Đã xử lý sáu file conflict, diff không có lỗi whitespace. |

Đây là kiểm thử cục bộ, không phải kết quả CI GitHub. Bộ full pytest chạy trước lần bổ sung assertion so sánh SQL cuối cùng; sau thay đổi đó, sáu ca liên quan đã được chạy lại và đạt.

### Bằng chứng trực tiếp cho phần giao nhau

`tests/test_tools_postgres.py::test_uc07_worker_pause_restart_and_no_regeneration` kiểm tra:

1. SQL vượt ngưỡng chuyển sang chờ duyệt và chưa gọi executor.
2. Khi bật planner UC04, planner chỉ được gọi một lần; sinh SQL cũng chỉ một lần qua chu kỳ chờ/tiếp tục.
3. Đổi worker rồi approve chạy đúng SQL đã lưu; reject/cancel không thực thi SQL.
4. Phiên mới chưa có trạng thái phân tích khi đang chờ; chỉ sau approve và thực thi thành công mới có trạng thái với metric tương ứng.

Các test UC07 khác kiểm tra quyền duyệt, chống quyết định lặp/đồng thời, checkpoint qua saver mới, snapshot/hash, thay đổi quyền/policy và chọn đúng phương án. Test UC04 tiếp tục kiểm tra lưu/khôi phục trạng thái, làm rõ, xác nhận sở thích và câu hỏi nối tiếp.

Các test UC04 vốn dùng executor SQL giả đã được bổ sung planner chi phí thấp giả (`ExplainOnlyDatabase`) để đáp ứng bước EXPLAIN mới. Chúng vẫn kiểm tra lưu trữ/trạng thái trên PostgreSQL, nhưng không phải bằng chứng EXPLAIN/thực thi SQL nghiệp vụ thật. Phần đó được kiểm tra bằng các test dùng `business_db` trong `tests/test_tools_postgres.py`.

## Phần chưa kết luận và kế hoạch eval sau tích hợp

Chưa chạy lại full eval UC04 với provider/dataset thật; chưa xác nhận chất lượng câu hỏi nối tiếp, diễn giải và hiệu chuẩn chi phí UC07 trên dataset mở rộng. Runner UC07 trên fixture nhỏ không thay thế đánh giá Spearman/hiệu chuẩn trên dữ liệu thật. Chưa thử lại toàn bộ luồng qua giao diện và restart container ứng dụng thực tế.

Các ca nên bổ sung vào đợt nghiệm thu tích hợp cuối:

- Phiên đã có phân tích trước đó → truy vấn mới chờ duyệt → từ chối/hủy: kiểm tra trạng thái phân tích cũ còn nguyên. Sáu ca ghép hiện tại bắt đầu từ phiên mới.
- Chọn preview giới hạn dòng → hỏi nối tiếp: kiểm tra cách diễn giải dữ liệu chưa đầy đủ và ngữ cảnh được dùng. Test phương án riêng hiện có chưa thay thế ca hội thoại nhiều lượt này.
- Xác nhận sở thích trong cùng yêu cầu phân tích → chờ duyệt SQL → restart worker → duyệt và hỏi nối tiếp, qua cả API/UI.

Có thể tiếp tục merge các nhánh còn lại vào `dev`, chạy kiểm thử tự động và thử nhanh các luồng liên quan sau mỗi lần ghép. Khi gom đủ nhánh, chốt **cùng một commit trên `dev`** để từng người chạy full eval UC mình phụ trách. Nếu sửa code dùng chung sau đó, chạy lại test và eval chịu ảnh hưởng trước khi đưa lên `main`.

Không dùng kết quả eval trước merge để khẳng định bản tích hợp mới đã đạt full eval. Kết luận hiện tại là **phần ghép UC04–UC07 đã qua kiểm thử tự động trong phạm vi nêu trên**, chưa phải nghiệm thu cuối của toàn bộ hệ thống.

## Bổ sung: thử chọn lọc với AI thật qua 9router ngày 07/11/2026

Sau khi gateway AI cục bộ đã bật, chạy 5 lượt qua API và worker đang hoạt động, dùng model cấu hình `cx/gpt-5.6-terra` và dữ liệu PostgreSQL nghiệp vụ hiện có. Đây là thử luồng thực tế qua API, không phải thao tác bấm giao diện. Ngưỡng cost quan sát là 50; không đổi cấu hình hoặc prompt trong lượt thử.

| Ca chọn lọc | Kết quả |
|---|---|
| UC04-01 lượt 1: đếm đơn tháng 9/2025 | Đạt: 42.858 đơn, khớp gold. |
| UC04-01 lượt 2: “Còn quý trước thì sao?” | Không đạt: planner chọn quý III/2025 (126.409 đơn), trong khi gold yêu cầu quý II/2025 (93.506 đơn). |
| UC04-01 lượt 3: tách theo kênh | Không đạt so với gold: phân nhóm đúng thao tác nhưng kế thừa kỳ sai từ lượt 2. |
| UC07 q08: đếm đơn năm 2026, duyệt | Đạt: chờ duyệt, SQL che literal ngày, resume trả 541.299 đơn, khớp gold. |
| UC07 q07: đếm đơn tháng 6/2026, từ chối | Đạt: thông báo từ chối, không có kết quả SQL hay audit bắt đầu thực thi. |

Tổng cộng **3/5 lượt đạt**, không phải tỷ lệ chất lượng toàn bộ eval. Marketing gọi quyết định duyệt bị HTTP 403. Event/audit của các lượt được duyệt ghi nhận một lần route/sinh SQL và một lần thực thi thành công; validate được chạy lại khi resume.

Sai kỳ tương đối đã có trong `turn_plan.changes` trước khi chờ duyệt. Chưa có đối chứng cùng model/cấu hình trên bản trước merge để quy nguyên nhân cho merge. UC07 đã hoạt động trong các ca thử; UC04 cần xử lý/đánh giá lại “quý trước” và chạy lại chuỗi nối tiếp trước nghiệm thu. Không dùng kết quả test tự động để kết luận chất lượng AI đã đạt.

Báo cáo cục bộ: `_local/artifacts/UC04_UC07_LIVE_SMOKE_20261107.md`; bằng chứng JSON: `uc04-uc07-live-smoke-20261107.json` và `uc04-uc07-live-workflow-20261107.json` trong cùng thư mục. Những file này thuộc `_local`, không đưa vào Git. Các phiên thử mới được giữ lại để xem trên Chat; không sửa/xóa các phiên cũ hay sở thích.

## Sửa và kiểm chứng lại sau smoke AI thật

Bản sửa ngày 07/11/2026 giữ phạm vi nhỏ:

- Thêm `memories/calendar.py` để tính mốc quý trước từ kỳ phân tích đã chốt, theo ngày kết thúc exclusive. Kỳ thiếu/sai, trải qua nhiều quý hoặc ngoài miền ngày hợp lệ không được tự suy ra một quý trước.
- `MemoryModel.plan_turn()` gửi mốc lịch này cho planner; prompt chỉ dẫn dùng khi người dùng yêu cầu quý trước, không tự đổi kỳ khi chỉ tách nhóm/bộ lọc. Không thêm lượt gọi model, không thay schema API/DB hoặc nội dung SQL đã được duyệt. Mốc lịch hỗ trợ suy luận của model, không phải bảo đảm mọi cách diễn đạt đều được hiểu đúng.
- `CountingExecutor` trong runner eval UC04 chuyển tiếp thuộc tính `database` sang executor gốc để bước EXPLAIN của UC07 dùng đúng kết nối read-only. Sáu ca tích hợp duyệt/từ chối/hủy hiện đi qua chính wrapper này.

Sau khởi động lại backend/worker, chạy lại đúng 5 lượt đã chọn qua API, worker, AI 9router thật và PostgreSQL nghiệp vụ: **5/5 đạt**. UC04-01 ba lượt đầu đều khớp gold: tháng 9/2025 có 42.858 đơn; quý trước là quý II/2025 có 93.506 đơn; tách theo kênh giữ đúng quý II. UC07 q08 được duyệt trả 541.299 đơn; q07 bị từ chối không thực thi SQL. SQL phê duyệt che literal ngày; tài khoản Marketing gọi quyết định bị HTTP 403.

Toàn bộ kiểm thử Python sau sửa: **252 passed in 96.78s**, gồm PostgreSQL integration, không skip. Không sửa frontend nên không chạy lại bộ frontend vốn đã đạt ở lượt tích hợp trước.

Kết quả 5/5 thay thế kết luận chưa đạt của lượt smoke trước đối với đúng các ca này; không thay thế full eval, kiểm thử bấm giao diện hoặc đo hiệu chuẩn UC07. Bằng chứng sau sửa: `_local/artifacts/uc04-uc07-live-smoke-after-fix-20261107.json` và `_local/artifacts/uc04-uc07-live-workflow-after-fix-20261107.json`.

Backend/worker đã nạp bản sửa và giữ ngưỡng demo 50 trong môi trường tiến trình; `.env` không bị thay đổi. Các phiên thử được giữ để xem lại. Chưa commit/push.
