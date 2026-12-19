# Tích hợp API frontend

Tài liệu mô tả các API và dữ liệu frontend đang sử dụng, dựa trên tài liệu thiết kế hệ thống và mã nguồn hiện tại. Mục tiêu là giúp đọc code và tích hợp backend mà không cần tìm tài liệu bên ngoài để hiểu các yêu cầu dưới đây.

## Phạm vi và trạng thái

- `npm run dev`: gửi HTTP đến backend thật. Lỗi API được hiển thị trên giao diện, không tự chuyển sang dữ liệu mẫu.
- `npm run dev:demo`: dùng bộ mô phỏng API trong trình duyệt. Kết quả mô phỏng không chứng minh backend đã triển khai hoặc kiểm soát quyền đúng.
- Đăng nhập bằng mật khẩu và thao tác ghim, đổi tên, xóa phiên là các phần mở rộng đề xuất. Frontend đã gọi và mock đã hỗ trợ; cần thống nhất và triển khai phía backend trước khi tích hợp thật.
- Các kiểu dữ liệu trình bày trong frontend cần được đối chiếu với schema backend khi tích hợp. Tài liệu này mô tả yêu cầu hiện tại của frontend, không xác nhận tình trạng triển khai backend.

## Đối chiếu với thiết kế hệ thống

Frontend có hàm gọi đủ **25 tổ hợp method và đường dẫn API** được nêu trong phần API và các nhóm API bổ sung của thiết kế hệ thống. Quy ước URL giao diện được trình bày trong [README](../README.md#đường-dẫn-giao-diện); thiết kế không ấn định các URL trang này.

| Nhóm trong thiết kế                                                              | Số endpoint | Nơi gọi trong frontend                                                                             |
| -------------------------------------------------------------------------------- | ----------- | -------------------------------------------------------------------------------------------------- |
| Người dùng, session, run, input, cancel, SSE, phê duyệt, kết quả và HTML báo cáo | 13          | `src/api/endpoints.ts`, `src/api/run-events.ts`, `src/api/reports.ts`                              |
| Bộ nhớ cá nhân                                                                   | 3           | `api.memories`, `api.updateMemory`, `api.deleteMemory`                                             |
| Tài liệu tri thức và công việc index                                             | 5           | `api.documents`, `api.createDocument`, `api.updateDocument`, `api.reindex`, `api.indexJob`         |
| Kết quả đánh giá                                                                 | 2           | `api.evals`, `api.eval`                                                                            |
| Sức khỏe dịch vụ                                                                 | 2           | `api.health` gọi `/health/ready`; `api.liveness` gọi `/health/live`. UI định kỳ chỉ cần readiness. |

Các endpoint bổ sung ngoài danh sách trên gồm `POST /auth/login`, `PATCH /sessions/{id}`, `DELETE /sessions/{id}`. Đây là phần mở rộng cho UI hiện tại, cần backend hỗ trợ theo [LOGIN_API.md](LOGIN_API.md) và [SESSION_API.md](SESSION_API.md).

Độ phủ đường dẫn không đồng nghĩa đã kiểm chứng đầy đủ hệ thống. Khi tích hợp còn cần xác nhận:

- Response GET run luôn có `request_id`, `session_id`, `run_id`, `status`, `result`, `interaction`, `error` theo thiết kế. `request_id` bắt buộc trong kiểu `Run`; mock sinh ID cho từng request, kể cả khi đọc run đã lưu từ trước.
- Các trường phiên bản dataset/tri thức/policy, timestamp, metadata phạm vi của kết quả và schema nghiệp vụ phải khớp backend. Các kiểu trong `contracts.ts` hiện chủ yếu phục vụ hiển thị, chưa phải bộ kiểm tra schema runtime đầy đủ.
- Quyền sở hữu, giới hạn câu hỏi 8.000 ký tự, xung đột session đang chạy, idempotency, kiểm tra kế hoạch cho phép và xác nhận hủy bởi worker được thực thi phía server. Mock chỉ mô phỏng các luồng cho giao diện.
- Khi cursor SSE hết hạn, frontend yêu cầu tải lại snapshot run và chi tiết phiên; cơ chế phát lại sự kiện và thời gian giữ sự kiện cần backend triển khai.
- Danh sách mock hiện có bốn tài khoản đại diện; nếu cần demo đầy đủ quản lý Bắc/Trung/Nam như thiết kế, cần bổ sung và thống nhất bộ tài khoản tương ứng với backend.

Các request theo thiết kế được kiểm tra trong [design-api.test.ts](../tests/design-api.test.ts), gồm cả header SSE và tải HTML. Đây là kiểm tra lớp HTTP bằng response giả lập; kiểm tra với backend thật vẫn cần thực hiện riêng.

## Mã nguồn liên quan

Các đường dẫn dưới đây tính từ thư mục `frontend`.

| File                                              | Nội dung                                                                          |
| ------------------------------------------------- | --------------------------------------------------------------------------------- |
| [src/api/contracts.ts](../src/api/contracts.ts)   | Kiểu TypeScript của request, response và dữ liệu hiển thị                         |
| [src/api/endpoints.ts](../src/api/endpoints.ts)   | Method, đường dẫn và payload của API JSON                                         |
| [src/api/client.ts](../src/api/client.ts)         | Chọn chế độ thật/demo, thêm header, xử lý lỗi và hủy request cũ khi đổi tài khoản |
| [src/api/run-events.ts](../src/api/run-events.ts) | Đọc SSE và nối lại luồng sự kiện                                                  |
| [src/api/reports.ts](../src/api/reports.ts)       | Tải, làm sạch và xuất báo cáo HTML                                                |
| [src/app/useRun.ts](../src/app/useRun.ts)         | Theo dõi trạng thái run bằng SSE và truy vấn định kỳ                              |
| [src/mocks/server.ts](../src/mocks/server.ts)     | Dữ liệu mẫu và hành vi API mô phỏng                                               |

## Địa chỉ và header

Prefix mặc định là `/api/v1`, có thể đổi bằng `VITE_API_BASE_URL`. Khi phát triển, Vite chuyển `/api` đến `API_PROXY_TARGET`, mặc định `http://127.0.0.1:8000`. Cấu hình tham khảo nằm trong [vite.config.ts](../vite.config.ts) và [.env.example](../.env.example).

| Header            | Cách sử dụng                                                                               |
| ----------------- | ------------------------------------------------------------------------------------------ |
| `Accept`          | `application/json` cho API JSON; `text/event-stream` cho SSE; `text/html` cho báo cáo HTML |
| `Content-Type`    | `application/json` khi gửi body JSON                                                       |
| `X-Demo-User-Id`  | ID tài khoản đã chọn; dùng cả khi đọc SSE và tải HTML                                      |
| `Idempotency-Key` | Gửi khi tạo run và quyết định phê duyệt để tránh thực hiện trùng một thao tác              |
| `Last-Event-ID`   | Cursor sự kiện gần nhất khi nối lại SSE                                                    |

`X-Demo-User-Id` là cơ chế danh tính demo, không thay thế xác thực thật. Backend phải tự kiểm tra chủ sở hữu, role và phạm vi dữ liệu. `GET /demo-users` cần truy cập được trước đăng nhập. Chi tiết đăng nhập nằm trong [LOGIN_API.md](LOGIN_API.md).

Khi người dùng thử lại cùng thao tác tạo run hoặc duyệt, frontend giữ nguyên idempotency key; đổi nội dung thì tạo key khác. Frontend không tự gửi lại POST làm thay đổi trạng thái.

## Danh sách endpoint

Mọi đường dẫn trong bảng đều nối sau prefix `/api/v1`. Tham số `{id}` là ID của tài nguyên tương ứng và được mã hóa khi đưa vào URL.

| Method | Endpoint                      | Request hoặc dữ liệu trả về                                                                    |
| ------ | ----------------------------- | ---------------------------------------------------------------------------------------------- |
| POST   | `/auth/login`                 | `{username,password}` → `{request_id,user}`; phần mở rộng theo [LOGIN_API.md](LOGIN_API.md)    |
| GET    | `/demo-users`                 | Danh sách tài khoản mẫu                                                                        |
| GET    | `/sessions?limit=20&cursor=…` | Lịch sử phiên; chỉ gửi `cursor` khi có trang tiếp theo                                         |
| POST   | `/sessions`                   | `{title?}` → metadata phiên; dự kiến HTTP 201                                                  |
| GET    | `/sessions/{id}`              | Metadata, `messages` và tùy chọn `runs`                                                        |
| PATCH  | `/sessions/{id}`              | `{title?,pinned?}`; phần mở rộng theo [SESSION_API.md](SESSION_API.md)                         |
| DELETE | `/sessions/{id}`              | Xóa phiên; HTTP 204; phần mở rộng theo [SESSION_API.md](SESSION_API.md)                        |
| POST   | `/sessions/{id}/runs`         | `{question,mode,options?}` → run; có idempotency key, dự kiến HTTP 202                         |
| GET    | `/runs/{id}`                  | Trạng thái, kết quả, tương tác và lỗi hiện tại                                                 |
| GET    | `/runs/{id}/events`           | Luồng SSE                                                                                      |
| POST   | `/runs/{id}/inputs`           | `{interaction_id,answer?,plan_patch?}` → run                                                   |
| POST   | `/runs/{id}/cancel`           | Yêu cầu hủy; frontend tiếp tục chờ trạng thái server xác nhận                                  |
| GET    | `/results/{id}`               | Kết quả đã lưu, không yêu cầu thực thi lại SQL                                                 |
| GET    | `/approvals`                  | Hàng đợi phê duyệt cho `data_admin`                                                            |
| POST   | `/approvals/{id}/decision`    | `{decision,alternative_id?,reason?}`; có idempotency key                                       |
| GET    | `/reports/{id}/html`          | Báo cáo `text/html`                                                                            |
| GET    | `/memories`                   | Bộ nhớ của tài khoản hiện tại                                                                  |
| PATCH  | `/memories/{id}`              | `{value_safe,version}` → bản ghi cập nhật                                                      |
| DELETE | `/memories/{id}`              | HTTP 204; xóa toàn bộ bằng từng request này                                                    |
| GET    | `/knowledge/documents`        | Danh sách tài liệu được phép xem                                                               |
| POST   | `/knowledge/documents`        | `{title,doc_type,content,version}` → tài liệu, có thể kèm `index_job_id`                       |
| PATCH  | `/knowledge/documents/{id}`   | `{title,content,version}` → tài liệu, có thể kèm `index_job_id`                                |
| POST   | `/knowledge/reindex`          | `{}` → công việc index                                                                         |
| GET    | `/knowledge/jobs/{id}`        | `index_job_id`, `state`, `error_safe?`                                                         |
| GET    | `/evals/runs`                 | Danh sách kết quả đánh giá                                                                     |
| GET    | `/evals/runs/{id}`            | Kết quả tổng hợp, ca kiểm thử và `trace_safe`                                                  |
| GET    | `/health/ready`               | `{status}` để hiển thị trạng thái kết nối                                                      |
| GET    | `/health/live`                | `{status}` để kiểm tra tiến trình API còn hoạt động; có hàm gọi, không cần UI truy vấn định kỳ |

Frontend chưa gọi API upload file, lập lịch báo cáo, chạy đánh giá mới hoặc liệt kê báo cáo qua `GET /reports`. Khi bổ sung các chức năng này cần định nghĩa request, response và quyền truy cập trước.

## Dữ liệu và quy tắc hiển thị

Trong bảng dưới đây, `?` nghĩa là trường tùy chọn. Kiểu đầy đủ, bao gồm các trường lồng nhau, nằm trong [contracts.ts](../src/api/contracts.ts).

| Kiểu hoặc nhóm dữ liệu | Trường frontend sử dụng và quy tắc                                                                                                                                                                                                                                                                     |
| ---------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| `Page<T>`              | `{items: T[], next_cursor?: string \| null}`. Danh sách phiên cũng nhận mảng; users, approvals, memories, documents và evals nhận mảng hoặc object có `items`.                                                                                                                                         |
| `DemoUser`             | `id`, `username?`, `display_name`, `role`, `region_scope`, `scopes?`, `enabled?`. Scope mẫu: `all`, `north`, `central`, `south`, `hr`; cần ánh xạ hiển thị nếu backend dùng mã khác.                                                                                                                   |
| `SessionDetail`        | Metadata phiên, `messages: Message[]`, `runs?: Run[]`. Message có `id`, `role`, `content_safe`, `run_id?`, `created_at`. Quy tắc lịch sử và thao tác quản lý xem [SESSION_API.md](SESSION_API.md).                                                                                                     |
| `Run`                  | `request_id`, `session_id`, `run_id`, `status`, `result`, `interaction`, `error`; có thể kèm `mode`, `question`, `current_node`, `plan`, `created_at`, `cancel_requested_at`. Ba trường `result`, `interaction`, `error` nhận `null` khi chưa có.                                                      |
| `SqlAnswer` | UC1 chuẩn: `status` là `ok`, `no_data`, `cannot_answer`, `ambiguous`, `permission_denied`, `error`; `intent`, `sql`, `tables_used`, `attempts`, `result_preview` dạng list object, `answer_text`, `execution_time_ms`; thêm `result_id?` liên kết bảng đầy đủ. Các trường chart/citations/caveats là mở rộng UI cho UC khác. |
| `QueryResult`          | `columns: {name,type}[]`, `rows: Record<string,unknown>[]`, `result_id?`, `row_count_returned?`, `truncated?`, `expires_at?`. Preview có thể bị giới hạn số dòng; không dùng preview để tính lại KPI.                                                                                                  |
| Insight và review | UC-03 trả `result.insight_report` với `chart_spec`, `chart_reason`, `insights: [{claim, evidence: [{column, row_key, value}]}]` và `caveats`. `row_key` đếm từ 0 trong mảng `rows` của cùng `result_id`. Run có kết quả hết TTL trả `insight_report_status="expired"`. Frontend vẫn đọc dạng cũ `{text,evidence_ref?}`. UC-06 trả `review_report` riêng. |
| `RootCauseResult`      | `summary?`, `steps?`, `contribution?`, `caveats?`, `depth?`, `query_count?`. Mỗi bước dùng `step_id`, `dimension`, `status?`, `description?`, `sql?`, `result_ref?`, `error_safe?`.                                                                                                                    |
| `BusinessReport`       | `report_id`, `title?`, `summary?`, `period?`, `requested_scope?`, `kpis?`, `charts?`, `highlights?`, `caveats?`, `citations?`. Giá trị so sánh `null` hiển thị thiếu dữ liệu, không chuyển thành 0.                                                                                                    |
| `Approval`             | `approval_id`, `run_id`, `status`, `sql_safe`, `reason`, `estimated_cost`; các trường tùy chọn có trong `contracts.ts`, gồm ngưỡng chi phí và phương án thay thế. Decision nhận `approve`, `reject` hoặc `use_alternative`; client không gửi người duyệt hoặc thời điểm duyệt.                         |
| `Memory`               | `id`, `key`, `value_safe`, `version`, `expires_at`, `updated_at?`. Khi PATCH gửi version hiện tại để backend phát hiện ghi đè đồng thời.                                                                                                                                                               |
| `KnowledgeDocument`    | `id`, `title`, `doc_type`, `content`, `version`, `indexed_version?`, `index_state?`, `updated_at?`. `doc_type` nhận `table`, `column`, `metric`, `join_rule`, `example`, `event`.                                                                                                                      |
| `EvalRun`              | `id`, `version`, `created_at`, `execution_accuracy` trong khoảng 0..1, `latency_p95_ms`, `avg_tokens`, `avg_cost` tính bằng VNĐ, `cases?`. Ca kiểm thử dùng `id`, `name`, `uc`, `passed`, `latency_ms`, `tokens`, `cost`, `detail`, `trace_safe?`. Không trả SQL hoặc kết quả chuẩn dùng để chấm điểm. |
| `ChartSpec`            | Dữ liệu JSON Plotly; giao diện chỉ dựng các loại `bar`, `scatter`, `pie` và các thuộc tính cho phép. Không thực thi code do mô hình sinh.                                                                                                                                                              |

## Tạo phiên và run

Nút “Hỏi đáp mới” chỉ mở khung chat trống tại `/chat`. Khi gửi câu hỏi đầu tiên, frontend tạo session rồi tạo run có `mode: "chat"`; các lượt sau dùng cùng session. GET lịch sử cần loại phiên chưa có câu hỏi được nhận để tránh mục trống khi tạo run đầu tiên thất bại. Mock đã áp dụng quy tắc này.

`POST /sessions` trả HTTP 201, có `session_id`, `owner_id`, `created_at`. Mock dùng `owner` trong bộ lưu trữ nội bộ nhưng chỉ trả `owner_id` ở response tạo, liệt kê và đọc phiên. Snapshot run khi tạo, đọc, phản hồi tương tác hoặc nằm trong chi tiết phiên đều có `request_id`; các request GET run khác nhau có ID khác nhau. Đọc dữ liệu mock cũ không yêu cầu reset.

Ba giá trị `mode` là `chat`, `root_cause`, `business_report`. Khi chuyển từ Hỏi đáp sang Phân tích nguyên nhân, frontend giữ session và run nguồn trong URL; chỉ tạo run phân tích khi người dùng bấm bắt đầu.

Với báo cáo kinh doanh, frontend gửi `options: {period: {start_date, end_date}, requested_scope}`. Backend kiểm tra khoảng thời gian và phạm vi dữ liệu. Trang Báo cáo tìm các run báo cáo trong chi tiết phiên; nếu không có `runs`, trang tải từng run theo `messages[].run_id`.

Với tương tác chỉnh kế hoạch, `interaction.kind` là `plan_review`; `payload` chứa `steps` và `allowed_dimensions`. Frontend gửi `plan_patch: {dimensions: string[]}` cùng `interaction_id` đến `/inputs`. Cấu trúc kế hoạch, giới hạn chiều phân tích và các trường kết quả cần được xác nhận với backend trước khi tích hợp.

Sau khi tạo run thành công, frontend đọc `GET /runs/{id}`. Snapshot này phải đủ để khôi phục giao diện sau khi tải lại trang; nếu không có `plan`, giao diện chỉ hiển thị các bước server đã cung cấp.

## Dữ liệu cho màn hình phân tích nguyên nhân

Màn hình tại `/chat/:sessionId/root-cause` gồm ngữ cảnh, chỉ số tổng quan, kế hoạch từng bước, bảng đóng góp, SQL và kết luận. Chức năng này khoanh vùng các yếu tố đóng góp vào biến động; đóng góp số học không tự chứng minh quan hệ nhân quả.

Luồng xử lý dùng các endpoint hiện có:

1. Đọc phiên và run nguồn, kiểm tra run thuộc đúng phiên. Gửi `POST /sessions/{id}/runs` với `mode: "root_cause"` khi người dùng bấm bắt đầu.
2. Khi nhận `waiting_input` và `interaction.kind: "plan_review"`, người dùng thêm, bỏ hoặc đổi thứ tự các chiều trong `allowed_dimensions`. Kế hoạch cần ít nhất một chiều, không trùng lặp.
3. Gửi `interaction_id` và `plan_patch: {dimensions}` đến `/inputs` để thực thi tiếp trên cùng run. Theo dõi tiến trình qua SSE và snapshot GET run; `plan` hoặc `root_cause.steps` cần phản ánh trạng thái từng bước.
4. Xem SQL đã làm sạch và lấy bằng chứng qua `GET /results/{result_ref}`. Tạo lượt phân tích mới sau khi lượt hiện tại kết thúc; không tự tạo run khi tải lại trang.

Các trường trình bày dưới đây là **phần mở rộng tùy chọn đề xuất** của `RootCauseResult`, cần backend thống nhất trước khi tích hợp:

| Trường                 | Nội dung                                                                                                                                                                                                 |
| ---------------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `context`              | `{period?, metric?, normalization?}`: kỳ so sánh, chỉ số và quy tắc chuẩn hóa đã được xác định phía server.                                                                                              |
| `query_latency_ms`     | Thời gian truy vấn phân rã tính bằng mili giây; không tự suy ra từ thời gian chờ ở trình duyệt.                                                                                                          |
| `contribution_rows`    | Mảng `{label, previous, current, change, growth_percent, share_percent}`. Các giá trị số nhận `null` khi thiếu dữ liệu. Tỷ lệ dùng đơn vị phần trăm, ví dụ `52.81` nghĩa là `52,81%`; giữ nguyên dấu âm. |
| `contribution_summary` | `{unit, total_change, total_change_percent?, largest?: {label, change, share_percent}}`: tổng biến động và yếu tố đóng góp lớn nhất đã được server tính trên tập dữ liệu phù hợp.                        |

Frontend không tự tính KPI từ preview có thể bị cắt dòng. Thiếu số liệu thì hiển thị “—”; nếu backend chỉ trả `contribution: QueryResult` theo cấu trúc cũ, màn hình vẫn hiển thị bảng đó. Thẻ kiểm định dùng `review_report`, không tự kết luận dữ liệu đã được kiểm chứng chỉ vì run kết thúc.

Nút xuất báo cáo tạo file HTML từ snapshot kết quả đã tải và được escape, không gọi thêm endpoint hoặc thực thi lại SQL. Chỉ xuất khi run thành công và có kết quả phân tích. API hiện chưa có thao tác tạm dừng tùy ý hoặc tiếp tục từ checkpoint do người dùng tự chọn; UI dùng xác nhận kế hoạch, phản hồi tương tác và yêu cầu dừng run.

Trong chế độ demo, dữ liệu và SQL đều là minh họa; SQL của bước phân rã dùng bảng giá trị mẫu để khớp số liệu hiển thị. Bảng đóng góp minh họa theo chiều đầu tiên trong kế hoạch đã xác nhận. Có thể reset mock để bắt đầu lại theo [README](../README.md#reset-dữ-liệu-mock).

## Dữ liệu cho màn hình báo cáo

Trang `/reports` tạo báo cáo với `mode: "business_report"` và `options: {period: {start_date, end_date}, requested_scope}`. Ngày bắt đầu và kết thúc là hai ngày bao gồm trong kỳ lịch đầy đủ (tháng/quý/năm). Backend cần kiểm tra quyền tài khoản, kỳ báo cáo, tạo kết quả và cấp quyền đọc HTML; bộ lọc frontend không thay thế việc kiểm tra quyền.

Danh sách tổng hợp từ các phiên thuộc tài khoản hiện tại, phân trang theo cursor của `GET /sessions`. Đọc `runs` trong chi tiết phiên; nếu thiếu, dùng `messages[].run_id` để tải snapshot. Các bộ lọc và số tổng quan chỉ áp dụng trên dữ liệu đã tải. Nút làm mới lấy lại dữ liệu; thời gian cập nhật là lúc frontend lấy danh sách thành công, không phải thời gian đồng bộ kho dữ liệu.

Trạng thái lấy từ `Run.status`: queued/running là đang xử lý; waiting_input/waiting_approval là chờ phản hồi; failed và cancelled được hiển thị riêng. Chỉ đánh dấu sẵn sàng khi run thành công và có `business_report.report_id`. Lượt thành công nhưng không có báo cáo không được tự gắn nhãn hoàn tất để tải xuống. Chi tiết giữ tiến trình, phản hồi tương tác, yêu cầu dừng, KPI, biểu đồ, dẫn nguồn và giới hạn dữ liệu.

Các trường sau là **phần mở rộng tùy chọn đề xuất**, cần thống nhất với backend; thiếu chúng vẫn xem được kết quả hiện có:

| Trường                                      | Ý nghĩa                                                                                                                      |
| ------------------------------------------- | ---------------------------------------------------------------------------------------------------------------------------- |
| `Run.options`                               | Các tùy chọn gốc đã được server chấp nhận; dùng hiển thị kỳ/phạm vi khi lượt chưa có kết quả. Không chứa thông tin nhạy cảm. |
| `BusinessReport.period_kind`                | `month`, `quarter` hoặc `year`; hỗ trợ lọc đúng kỳ.                                                                          |
| `BusinessReport.period_start`, `period_end` | Ngày bắt đầu/kết thúc theo `YYYY-MM-DD`.                                                                                     |
| `BusinessReport.created_at`                 | Thời gian tạo báo cáo, dùng sắp xếp; nếu thiếu dùng `Run.created_at`.                                                        |
| `BusinessReport.created_by`                 | `{id, display_name}` đã được backend xác thực. Nếu thiếu, danh sách phiên riêng dùng tên tài khoản hiện tại.                 |

Khi thiếu loại kỳ, frontend ưu tiên khoảng ngày đầy đủ từ kết quả hoặc tùy chọn gốc, rồi nhận biết mô tả tháng/quý/năm nếu có. Thiếu phạm vi thì ghi “Chưa cung cấp”; không tự gán toàn quốc. Các bản ghi chưa xác định loại kỳ vẫn có trong tab Tất cả.

Xem và tải đều gọi `GET /reports/{report_id}/html`, làm sạch HTML và xem trong iframe sandbox. Mỗi lần tải gọi lại endpoint để backend kiểm tra quyền hiện tại. Tên file được chuẩn hóa. Demo xuất đúng snapshot báo cáo đã chọn và kiểm tra tài khoản sở hữu, trạng thái hoàn tất; đây vẫn là mô phỏng trong trình duyệt. Frontend chưa cung cấp lịch chạy định kỳ hay các mẫu báo cáo chuyên biệt vì chưa có API tương ứng.

## Dữ liệu cho màn hình phê duyệt

Trang `/approvals` dành cho `data_admin`, dùng `GET /approvals` và `POST /approvals/{id}/decision`. Danh sách tự cập nhật mỗi 15 giây, giữ dữ liệu đã tải nếu lần làm mới bị lỗi. Các số tổng quan và bộ lọc áp dụng cho danh sách API trả về; không tự tạo số liệu tiết kiệm, thời gian chạy, mức rủi ro hoặc kết quả kiểm định.

Quyết định hợp lệ trả HTTP 202 với `{approval_id, run_id, status: "queued"}` cho cả `approve`, `reject` và `use_alternative`. Đây là response xác nhận đã nhận quyết định; đọc `GET /runs/{run_id}` để lấy trạng thái thực. Trong mock, từ chối vẫn kết thúc run với kết quả `cannot_answer`; response xác nhận không đổi trạng thái thực đó thành `queued`. Retry cùng idempotency key và payload trả lại response đã ghi.

Ngăn chi tiết hiển thị SQL, lý do, `estimated_cost`, `cost_threshold`, `estimated_rows` và `alternatives`. Giá trị chi phí không có đơn vị tiền tệ; thiếu số liệu thì hiển thị “—”. Nhãn vượt/trong ngưỡng chỉ so sánh hai giá trị ước tính không âm do API trả về, không thay thế kết luận kiểm định an toàn. Phương án thay thế có thể cung cấp SQL riêng và chi phí; không mặc định phương án nào cũng rẻ hơn yêu cầu gốc.

Khi xác nhận, frontend đọc lại hàng đợi và đối chiếu nội dung đã xem, chặn gửi lặp trong lúc xử lý, giữ idempotency key khi thử lại cùng nội dung. Payload chỉ gồm `decision`, `reason?`, `alternative_id?`; không gửi SQL chỉnh sửa hoặc người phê duyệt. Nếu nhận xung đột hoặc nội dung đã đổi, người dùng cần đọc yêu cầu mới. Backend vẫn phải kiểm tra vai trò, trạng thái chờ, phương án hợp lệ, liên kết với đúng run và phiên bản SQL tại thời điểm nhận quyết định để xử lý các quyết định đồng thời.

`Approval.decision?: {decision, alternative_id?, reason?}` là **phần mở rộng tùy chọn đề xuất** để đọc lại lịch sử; cần thống nhất với backend. Giao diện dùng thêm `decided_by`, `decided_at` nếu có, không tự suy ra ghi chú hay phương án từ trạng thái `approved`. Mock lưu thông tin này, kiểm tra payload, chặn quyết định mới cho yêu cầu đã xử lý và không mở lại run đã dừng. Demo chỉ mô phỏng luồng quyết định, không tối ưu hay thực thi SQL thật.

Các thao tác ghi dữ liệu, cây EXPLAIN, chứng nhận PII và tự động tối ưu chỉ mục chưa thuộc API hiện tại. Quyền duyệt không cho phép đọc hội thoại của tài khoản khác.

## SSE và vòng đời xử lý

Luồng trả `Content-Type: text/event-stream`. Ví dụ một frame:

```text
id: evt_001
event: run.status
data: {"run_id":"run_example","timestamp":"2026-10-23T08:00:00Z","node":"planner","message_safe":"Đang lập kế hoạch","payload_safe":{}}

```

Các tên sự kiện được dùng trong thiết kế gồm `run.status`, `node.started`, `node.completed`, `approval.required`, `input.required`, `result.ready`, `run.failed`. `data` chứa `run_id` và có thể kèm `timestamp`, `node`, `message_safe`, `payload_safe`.

Client đọc từng chunk, bỏ sự kiện trùng ID, gửi `Last-Event-ID` khi nối lại và tăng thời gian chờ sau mỗi lỗi. Khi gặp `EVENT_CURSOR_EXPIRED` (dự kiến HTTP 409), client bỏ cursor cũ và tải snapshot. HTTP 401, 403, 404 làm dừng nối lại. Sau sáu lần lỗi liên tiếp, client yêu cầu snapshot rồi dừng vòng nối lại đó.

Frontend đồng thời đọc GET run mỗi 2,5 giây khi run chưa kết thúc và truy vấn chưa có lỗi. SSE không tự tạo run mới khi mất kết nối hoặc tải lại trang.

| Nhóm trạng thái | Giá trị                                                  |
| --------------- | -------------------------------------------------------- |
| Chưa kết thúc   | `queued`, `running`, `waiting_approval`, `waiting_input` |
| Đã kết thúc     | `succeeded`, `failed`, `cancelled`                       |

Yêu cầu hủy không làm UI tự kết luận run đã dừng. Chỉ gửi `/inputs` cho tương tác đang chờ hợp lệ; frontend không có thao tác pause/resume tùy ý.

## Lỗi và nội dung an toàn

Response lỗi JSON có cấu trúc:

```json
{
  "request_id": "req_example",
  "error": {
    "code": "VALIDATION_ERROR",
    "message": "Dữ liệu không hợp lệ.",
    "retryable": false
  }
}
```

`request_id` là tùy chọn trong kiểu lỗi frontend. `message` phải an toàn để hiển thị trực tiếp; không chứa credential, stack trace hoặc dữ liệu ngoài quyền. Response HTTP 204 không có JSON body.

Frontend làm sạch HTML báo cáo bằng DOMPurify trước khi xem hoặc tải xuống; trình xem dùng iframe sandbox. Backend vẫn cần làm sạch dữ liệu, SQL và trace trước khi trả về. Các biến `VITE_*` được đưa vào mã frontend công khai nên không chứa mật khẩu database hoặc khóa AI.

## Kiểm tra tích hợp

Các lệnh kiểm tra nằm trong [README](../README.md). Khi có backend thật, cần kiểm tra thêm:

- Tạo câu hỏi đầu tiên, hỏi tiếp, tải lại phiên và khôi phục run.
- Thử lại cùng idempotency key, mất kết nối SSE, cursor hết hạn và hủy run.
- Chờ phê duyệt giữa hai tài khoản; từ chối truy cập phiên hoặc dữ liệu ngoài quyền.
- Xem và tải báo cáo HTML; kiểm tra không thực thi script.
- Xung đột version khi sửa bộ nhớ, lỗi index tài liệu và kết quả đánh giá đã làm sạch.

Nếu gọi API khác origin, backend cần cấu hình CORS cho các header đang dùng. Khi triển khai SPA, web server cần trả `index.html` cho URL con và hỗ trợ streaming nếu proxy SSE.

## Chat hỗ trợ app

Backend UC1 bổ sung `result.assistant_message = { kind, answer_text }` cho chào hỏi,
giới thiệu khả năng, hướng dẫn app và nhắc phạm vi (`greeting`, `capabilities`,
`app_help`, `out_of_scope`). Kết quả này không có `sql_answer` và không hiển thị
các nút SQL/nguồn/kiểm tra. Kết quả dữ liệu vẫn dùng SQLAnswer hiện tại.

Timeline lấy thứ tự `SessionDetail.messages`; chỉ gắn kết quả rich vào tin trợ lý cuối
của lượt tương ứng, giữ các lời hỏi lại trước đó. Snapshot live bù tin mới chưa xuất hiện
trong session. Mốc điều hướng cuộn nội dung tại chỗ, không POST run hoặc đổi run đang theo dõi.
