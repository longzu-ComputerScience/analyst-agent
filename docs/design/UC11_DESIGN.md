# UC-11 — Báo cáo kinh doanh định kỳ tự động

- **Phụ trách** — Trần Gia Phú (24521365)
- **Mảng K** — K1, K3
- **Trạng thái** — Thiết kế Phase 3
- **Căn cứ** — [Đặc tả đề tài, mục 2.3, 3, 4 và 6](Nhom24_de_tai_09_analytics_agent.md) · [Issue triển khai UC-11](issues/p3-05-uc11-business-report.md)

## 1. Mục tiêu và phạm vi

Người dùng đã đăng nhập yêu cầu một báo cáo theo kỳ và phạm vi được cấp quyền, ví dụ “Làm báo cáo tuần 39/2026 cho miền Nam”. Hệ thống tự tổng hợp KPI so với kỳ trước và cùng kỳ năm trước, tạo 2–3 biểu đồ, nêu các biến động có bằng chứng và bổ sung ngữ cảnh từ nhật ký sự kiện. Người dùng xem và tải báo cáo HTML trên web app.

UC-11 là một use case độc lập ở mức nghiệp vụ. Nó có điểm bắt đầu riêng tại trang **Báo cáo**, yêu cầu `mode=business_report`, kết quả `BusinessReport` và bộ eval riêng. UC-11 tự điều phối việc lập báo cáo và dùng chung các dịch vụ truy vấn, truy xuất và kiểm chứng. Từ “định kỳ” chỉ kỳ dữ liệu của báo cáo trong phạm vi nghiệm thu này. Việc tạo báo cáo bắt đầu từ yêu cầu của người dùng.

## 2. Điều kiện trước và sau khi chạy

| Điều kiện trước | Cách xử lý |
| --- | --- |
| Người dùng có phiên hợp lệ và vai trò được đọc số liệu kinh doanh trong phạm vi yêu cầu | Backend lấy danh tính từ phiên hiện tại và kiểm tra bằng chính sách UC-08. `requested_scope` là đầu vào cần kiểm tra. Yêu cầu vượt quyền bị từ chối trước truy vấn. |
| Kỳ báo cáo xác định được | Người dùng chọn kỳ hoặc yêu cầu tuần cụ thể. Kỳ sai hoặc thiếu dữ kiện thì trả lỗi nhập liệu hoặc yêu cầu làm rõ. |
| PostgreSQL có dữ liệu nghiệp vụ, định nghĩa KPI, danh tính đã seed và quyền DB đã cấp | Khi chạy tích hợp Phase 3 qua UC-09, worker mở MCP local dưới danh tính người yêu cầu. Dữ liệu lịch sử thiếu được phản ánh trong báo cáo. Lỗi kết nối làm run thất bại. |
| Nhật ký sự kiện của UC-11 có nguồn chuẩn và đã được lập chỉ mục | Cần dữ liệu sự kiện có ID, ngày và phạm vi để kiểm chứng, cùng bộ gold tối thiểu 10 câu cho eval. Tìm kiếm thành công nhưng không có sự kiện phù hợp là một kết quả hợp lệ. |
| API và worker chạy đúng bản code cần kiểm thử | Frontend cần chạy cho bài test xem và tải HTML. Test logic có thể thay các dịch vụ ngoài bằng fixture. |

**Khi thành công**, run lưu `BusinessReport` đã xác thực. Người dùng có quyền có thể mở lại và tải HTML từ cùng báo cáo. **Khi chờ duyệt hoặc thất bại**, frontend hiển thị trạng thái và chưa cung cấp báo cáo để tải.

Theo [RBAC hiện tại](../../policies/rbac.yaml) và [tài khoản seed](../../data/ingestion/seed_app.py), `marketing_analyst` có quyền đọc KPI tổng hợp toàn vùng và `regional_manager` chỉ đọc KPI của miền được gán. Hai vai trò này phải có `data:read` để backend cấp `business:read`. `hr_staff` có quyền dữ liệu nhân sự. `data_admin` có quyền quản lý metadata và có thể duyệt truy vấn qua UC-07 khi có `approval:decide`. Tài khoản seed của hai vai trò này không có quyền tạo báo cáo KPI kinh doanh. UI demo hiện có kiểm tra miền và dùng số liệu giả lập. Backend UC-11 phải xác thực quyền nghiệp vụ trước khi tạo run, và frontend dùng cùng điều kiện để hiện thao tác tạo báo cáo.

## 3. Phụ thuộc và ranh giới với các use case khác

| Use case hoặc thành phần | UC-11 sử dụng thế nào |
| --- | --- |
| UC-01 và luồng SQL dùng chung | Dùng lại validator và executor để chạy SQL đã kiểm tra. UC-11 chọn truy vấn theo định nghĩa KPI và kỳ, lưu tham chiếu để đối chiếu. Chạy trực tiếp từ yêu cầu báo cáo, không cần một lượt chat UC-01 trước đó. |
| K3 · Bộ truy xuất dùng chung | UC-02 truy xuất định nghĩa chỉ số và hướng dẫn dùng bảng, cột; UC-11 truy xuất nhật ký sự kiện để giải thích báo cáo. Thiết kế tích hợp chọn dùng lại phần lập chỉ mục và xếp hạng của semantic layer hiện có. UC-11 gọi bộ truy xuất trực tiếp, có nguồn sự kiện, `event_refs` và bộ eval riêng. |
| UC-03 · Biểu đồ và validator | Dùng lại `ChartSpec`, bộ dựng biểu đồ `build_chart`, logic đối chiếu số liệu và `PlotlyChart` khi hiển thị trên web. UC-11 chuẩn bị dữ liệu và chọn 2–3 biểu đồ. Graph báo cáo gọi trực tiếp các thành phần backend dùng chung. |
| UC-04 · Hội thoại và bộ nhớ | Kỳ và phạm vi lấy từ yêu cầu hiện tại và danh tính đã xác thực. UC-04 không phải điều kiện chạy báo cáo. |
| UC-05 · Phân tích nguyên nhân | UC-11 trình bày biến động và sự kiện liên quan. Các sự kiện cung cấp ngữ cảnh, còn kết luận nguyên nhân gốc thuộc UC-05. UC-11 có thể chạy độc lập với bước lập kế hoạch và duyệt kế hoạch UC-05. |
| UC-07 · Duyệt chi phí | Dùng quy trình chờ duyệt, từ chối và tiếp tục của luồng truy vấn hiện có khi chạm ngưỡng. Checkpoint gắn với đúng SQL đang chờ duyệt. |
| UC-08 · Phân quyền | Bắt buộc áp dụng khi lấy số liệu, truy xuất sự kiện và đọc hoặc tải lại báo cáo. Dùng chính sách chung cho cả ba kỳ đối chiếu. |
| UC-09 · MCP `db-tools` | Là đường lấy schema và chạy SQL trong nghiệm thu tích hợp Phase 3 theo mục 4.1 của đặc tả đề tài. Worker của repo đã có adapter local `stdio` bật bằng `MCP_EXECUTOR_ENABLED=true`. Không cần cấu hình ứng dụng MCP ngoài để chạy báo cáo từ web app. |

Tài liệu thành phần gồm [UC-02](../guide/UC02_semantic_layer.md), [UC-03](UC03_DESIGN.md), [UC-07](UC07_IMPLEMENTATION_PLAN.md), [UC-08](UC08_ACCESS_POLICY.md) và [UC-09](UC09_MCP_INTERFACE.md).

## 4. Luồng xử lý

```mermaid
flowchart TD
    Input["Đầu vào: người dùng, kỳ, phạm vi"] --> Scope["Kiểm tra quyền UC-08 và chuẩn hóa kỳ"]
    Scope -->|Vượt quyền hoặc kỳ không hợp lệ| Error["Từ chối hoặc yêu cầu làm rõ"]
    Scope -->|Hợp lệ| Plan["Xác định độ phủ và lập SQL lấy KPI"]
    Plan --> Cost{"UC-07: SQL vượt ngưỡng chi phí?"}
    Cost -->|Trong ngưỡng| KPI["Chạy SQL KPI dưới quyền người yêu cầu"]
    Cost -->|Vượt ngưỡng| Approval["Lưu SQL và chuyển sang waiting_approval"]
    Approval -->|Người có quyền duyệt đồng ý| KPI
    Approval -->|Bị từ chối| Rejected["Dừng run và hiển thị lý do"]
    KPI --> Events["Sau khi có KPI: tra nhật ký sự kiện"]
    Events -->|Có sự kiện phù hợp| Refs["Kiểm tra và gắn event_refs"]
    Events -->|Tìm thành công, không có sự kiện| Unknown["Ghi chưa rõ nguyên nhân"]
    Refs --> Draft["Dựng biểu đồ UC-03 và soạn báo cáo"]
    Unknown --> Draft
    Draft --> Check{"Schema, số liệu và nguồn hợp lệ?"}
    Check -->|Còn lượt sửa| Draft
    Check -->|Vẫn lỗi sau hai lượt sửa| Stop["Dừng run và báo lỗi"]
    Check -->|Đạt| Output["Đầu ra: BusinessReport và HTML để xem, tải"]
```

Người tạo báo cáo có thể là bất kỳ người dùng nào có quyền đọc dữ liệu trong phạm vi yêu cầu. Quyền duyệt chi phí do UC-07 xác định riêng. Worker kiểm tra quyền và tính hợp lệ của từng SQL trước khi ước tính chi phí. SQL vượt ngưỡng được lưu cùng checkpoint và đưa run vào `waiting_approval` trước khi thực thi truy vấn đó. Khi được duyệt, worker kiểm tra lại quyền và tiếp tục từ SQL đã lưu, dưới danh tính người yêu cầu. Khi bị từ chối, run dừng và thông báo lý do. Lỗi kết nối hoặc truy xuất được ghi vào trạng thái run.

1. **Tiếp nhận yêu cầu.** Trang Báo cáo tạo run qua `POST /api/v1/sessions/{sid}/runs` với `mode=business_report`, `question`, `options.period` và `options.requested_scope`. Backend validate đầu vào theo mode và lấy danh tính từ phiên. Gửi lại cùng yêu cầu do mất kết nối dùng cơ chế idempotency hiện có.
2. **Chuẩn hóa kỳ và quyền.** Báo cáo tuần dùng tuần ISO, từ thứ Hai đến Chủ nhật. Backend chuyển kỳ sang khoảng ngày có đầu bao gồm và cuối loại trừ khi truy vấn. Kỳ trước là tuần ISO liền trước. Cùng kỳ là cùng số tuần ISO năm trước. Nếu năm trước không có tuần tương ứng, chỉ tiêu cùng kỳ là `null` và có ghi chú. Tháng, quý, năm đã có trên UI giữ ý nghĩa kỳ lịch tương ứng. Bộ lọc thời gian bám theo định nghĩa của từng KPI.
3. **Xác định độ phủ dữ liệu.** Dựa trên mốc độ phủ dữ liệu của nguồn để xác định cửa sổ truy vấn, ghi rõ ngày đã có dữ liệu và đánh dấu kỳ chưa hoàn chỉnh. Chỉ tính biến động khi các kỳ có phần dữ liệu so sánh tương đương, ví dụ cùng số ngày đầu kỳ. Nếu không đối chiếu được, để giá trị so sánh hoặc mức biến động bị ảnh hưởng là `null`. Các truy vấn kiểm chứng phải dùng đúng cửa sổ ngày ghi trong báo cáo.
4. **Tạo và chạy truy vấn KPI.** Dùng các định nghĩa đã đăng ký trong semantic layer, ví dụ GMV, giá trị giao dịch thuần và tỷ lệ hủy. Dùng cùng công thức, phạm vi, đơn vị và quy tắc chốt dữ liệu cho các kỳ được so sánh. Validate quyền và chi phí trước khi thực thi qua luồng dùng chung. Tính `delta_pct = (value - prev) / prev × 100` khi kỳ trước là mốc so sánh hợp lệ và khác 0. Khi thiếu dữ liệu hoặc mốc bằng 0, để `null` và ghi lý do. Giá trị 0 chỉ được dùng khi dữ liệu đã đủ và phép tính thực sự cho kết quả 0.
5. **Tra nhật ký sự kiện.** Dùng `business_events` làm nguồn chuẩn. Lập chỉ mục sự kiện qua pipeline truy xuất dùng chung với `event_id`, `event_date`, `region_id`, loại, tiêu đề và mô tả. Bổ sung bộ lọc loại nguồn, ngày và phạm vi được phép trước khi xếp hạng top 5. Kiểm tra lại ID, ngày và phạm vi trên nguồn chuẩn trước khi chấp nhận `event_refs`. Sự kiện có phạm vi chung chỉ xuất hiện nếu nguồn xác nhận phạm vi đó và chính sách cho phép. Khi không có sự kiện phù hợp, ghi “chưa rõ nguyên nhân”. Nếu dịch vụ truy xuất lỗi, run báo lỗi thay vì kết luận về nhật ký.
6. **Dựng báo cáo.** Chọn 2–3 biểu đồ phù hợp từ dữ liệu đã xác minh, ví dụ xu hướng theo ngày và đối chiếu theo kỳ. Dùng `ChartSpec` của UC-03 và nguồn dữ liệu đã được cấp quyền. Viết tóm tắt điều hành và điểm đáng chú ý. Mỗi con số trong diễn giải phải có bằng chứng, còn nhận định gắn sự kiện phải có `event_refs` cùng kỳ. Nếu dữ liệu quá ít để dựng 2 biểu đồ trung thực, trả trạng thái thiếu dữ liệu kèm lý do.
7. **Kiểm chứng rồi công bố.** Kiểm tra schema, dữ liệu biểu đồ, số liệu trong nội dung, trích dẫn và phạm vi. Output do model sinh sai được tự sửa tối đa hai lần với cùng bằng chứng đã khóa. Khi chạy lại `sql_ref` để nghiệm thu, so sánh các trường `value`, `prev`, `yoy` và `delta_pct` sau cùng quy tắc làm tròn. Nếu vẫn lỗi hoặc mất quyền trong lúc tiếp tục run, dừng và không lưu bản sẵn sàng.

## 5. Hợp đồng dữ liệu và HTML

| Trường `BusinessReport` | Nội dung |
| --- | --- |
| `period` | Nhãn kỳ hiển thị. Metadata của API lưu `period_kind`, `period_start`, `period_end` và ngày chốt để xác định lại cửa sổ truy vấn. |
| `scope` | Phạm vi thực thi đã được xác thực, dùng cho số liệu, sự kiện, biểu đồ và HTML. `requested_scope` hỗ trợ hiển thị yêu cầu ban đầu. |
| `kpis[]` | `{name, value, prev, yoy, delta_pct, sql_ref}`. `yoy` là giá trị của cùng kỳ năm trước. Số liệu dùng cùng đơn vị, công thức và độ chính xác hiển thị. |
| `charts[]` | 2–3 `chart_spec` hợp lệ, có nguồn dữ liệu, nhãn thời gian và đơn vị đúng với KPI. |
| `highlights[]` | `{text, evidence, event_refs}`. `evidence` trỏ tới KPI hoặc điểm dữ liệu đã kiểm chứng. `event_refs` là danh sách ID trong nhật ký và để rỗng khi thiếu sự kiện liên quan. |
| `summary` | Tóm tắt điều hành. Ghi chú độ phủ kỳ và trường hợp không so sánh được được lưu kèm để thể hiện trên web và HTML. |

`sql_ref` là mã tham chiếu do backend cấp, liên kết tới SQL chỉ đọc đã thực thi, tham số kỳ, phạm vi hiệu lực và nguồn dữ liệu hoặc mốc chốt dùng khi tính. Bài eval đối chiếu trên cùng snapshot hoặc dữ liệu đã chốt, dùng cùng quyền của người yêu cầu. Tham chiếu có thể phân giải ở backend mà không đưa SQL nội bộ hoặc dữ liệu nhạy cảm vào HTML mặc định.

Kết quả đi theo `run.result.business_report`. Chốt schema backend trước, rồi cập nhật `frontend/src/api/contracts.ts` và trang chi tiết để đọc đủ trường chuẩn. UI hiện có hợp đồng tóm tắt cho KPI và highlights, cùng bộ chọn tháng, quý, năm. Bổ sung kỳ tuần xuyên suốt đầu vào, hiển thị và lọc lịch sử.

`GET /api/v1/reports/{report_id}/html` đọc báo cáo đã lưu sau khi kiểm tra danh tính và quyền xem hiện tại. HTML tạo từ cùng kết quả đã kiểm chứng, dùng template escape nội dung và nhúng bản tĩnh xuất từ chính `ChartSpec` đã dùng trên web. Phần UC-11 bổ sung là kết xuất và nhúng biểu đồ vào HTML. Cần kiểm thử định dạng nhúng qua bộ lọc HTML hiện có và kiểm tra biểu đồ khi mở file đã tải.

## 6. Phần triển khai UC-11

### 6.1. Cây thư mục dự kiến

Các file đánh dấu **mới** là đề xuất của UC-11. Các file đánh dấu **cập nhật** là điểm tích hợp đã có trong repo. [Cấu trúc Phase 3](project-structure.md)

```text
AnalyticAIAgent/
├── backend/
│   ├── src/analytics_backend/
│   │   ├── agents/business_report/       # Mới
│   │   │   ├── report.py                 # Điều phối luồng và kiểm chứng kết quả
│   │   │   ├── periods.py                # Chuẩn hóa kỳ và cửa sổ đối chiếu
│   │   │   ├── kpis.py                   # Truy vấn KPI và tạo sql_ref
│   │   │   ├── events.py                 # Truy xuất và đối chiếu event_refs
│   │   │   └── html.py                   # Kết xuất báo cáo và biểu đồ tĩnh
│   │   ├── schemas/uc11.py               # Mới, hợp đồng BusinessReport
│   │   ├── api/routes/reports.py         # Mới, phục vụ HTML theo quyền
│   │   ├── api/routes/sessions.py        # Cập nhật, tạo run business_report
│   │   ├── retrieval/semantic_layer.py   # Cập nhật, lọc nguồn và phạm vi sự kiện
│   │   └── worker.py                     # Cập nhật, điều phối run UC-11
│   └── tests/test_uc11_business_report.py # Mới, test kỳ, KPI và kiểm chứng
├── frontend/
│   └── src/
│       ├── api/contracts.ts              # Cập nhật, hợp đồng báo cáo
│       └── features/reports/            # Cập nhật, tạo, xem và tải báo cáo tuần
├── skills/weekly-report/SKILL.md         # Mới, hướng dẫn tạo và tự kiểm báo cáo
└── evals/uc11/                          # Mới
    ├── question/
    │   ├── cases.jsonl                   # Ca báo cáo và kết quả kỳ vọng
    │   └── event_questions.jsonl         # Câu hỏi và ID sự kiện chuẩn
    ├── runner.py                         # CLI, chọn chế độ và xuất kết quả
    ├── scoring.py                        # So sánh KPI, kiểm trích dẫn và Recall@5
    └── README.md                         # Cách chuẩn bị dữ liệu và chạy eval
```

### 6.2. Ranh giới triển khai

| Phần | Thay đổi dự kiến |
| --- | --- |
| Backend | Mô-đun `backend/src/analytics_backend/agents/business_report/` điều phối kỳ, KPI, sự kiện, kiểm chứng và kết xuất. Gắn vào worker theo `mode=business_report` và tái sử dụng vòng đời run, quyền, kết quả và trạng thái chờ duyệt. |
| Dữ liệu và bộ truy xuất | Chuẩn bị nhật ký có ID ổn định, nạp qua pipeline tri thức hiện có và bổ sung khả năng lọc nguồn sự kiện theo ngày, quyền và phạm vi. |
| Frontend | Hoàn thiện `frontend/src/features/reports/`, hợp đồng API và endpoint HTML theo schema. Giữ hành vi của các kỳ đang có, thêm báo cáo tuần và trạng thái thiếu dữ liệu. |
| Skill `weekly-report` | Tạo `skills/weekly-report/SKILL.md` với tên, mô tả, khi nào dùng, đầu vào/ra, trình tự, ràng buộc, ví dụ và bước kiểm tra cuối. Skill làm việc qua công cụ được cấp quyền. |
| Eval | Tạo bộ ca và runner UC-11, sau đó nối vào lệnh eval toàn dự án. Dùng fixture cố định cho kỳ, scope, dữ liệu KPI và ID sự kiện có đáp án. |

### 6.3. Trace riêng của UC-11

Điểm gắn trace nằm trong `agents/business_report/report.py`, tại các bước mà nhánh `mode=business_report` của worker gọi. `worker.py` chỉ cần định tuyến run vào UC-11. Endpoint `api/routes/reports.py` ghi thêm trace khi xử lý tải HTML của một báo cáo UC-11, sau khi kiểm quyền. Dùng lại `safe_trace` và logger `analytics.trace` theo [hợp đồng trace chung](TRACE_SCHEMA.md). Các module SQL, MCP, truy xuất và biểu đồ giữ trace hiện có.

| `stage` | Metadata trong allowlist hiện có |
| --- | --- |
| `uc11.scope` | `run_id`, `duration_ms`, `policy_decision`, `policy_reason_code` |
| `uc11.kpis` | `run_id`, `duration_ms`, `transport` nếu chạy MCP, `error_code` khi lỗi |
| `uc11.events` | `run_id`, `duration_ms`, `row_count` là số sự kiện hợp lệ đưa vào báo cáo. `row_count=0` biểu thị truy xuất thành công và không có sự kiện phù hợp. Lỗi truy xuất ghi `error_code`. |
| `uc11.verify` | `run_id`, `duration_ms`, `output_repairs`, `error_code` khi không đạt |
| `uc11.html` | `run_id`, `duration_ms`, `error_code` khi kết xuất lỗi |

Tên bước và mã lỗi lấy từ các giá trị định sẵn. Trace chỉ ghi metadata đã được cho phép. Frontend tiếp tục dùng các event tiến độ chuẩn nếu cần hiển thị trạng thái báo cáo. Kiểm thử chạy một ca `business_report` và một ca `chat` qua worker, xác nhận chỉ ca báo cáo có `stage=uc11.*` và trace không chứa SQL, kết quả truy vấn hoặc mô tả sự kiện.

## 7. Nghiệm thu

| Ca bắt buộc | Kết quả kiểm tra |
| --- | --- |
| Tuần bình thường | Đúng cửa sổ ba kỳ, đủ KPI đối chiếu được, 2–3 biểu đồ và tải được HTML. |
| Tuần có sự kiện khuyến mãi lớn | Nhận định có ID sự kiện đúng, sự kiện thuộc kỳ và phạm vi báo cáo. |
| Tuần biến động nhưng thiếu sự kiện | Hiển thị biến động có bằng chứng, ghi “chưa rõ nguyên nhân” và không có `event_refs` giả. |
| Tuần dữ liệu chưa đủ ngày | Ghi rõ độ phủ và mốc chốt, so sánh phần kỳ tương đương hoặc hiển thị chưa đủ dữ liệu. |
| Báo cáo theo một miền | KPI, biểu đồ và sự kiện đúng miền. Thử thêm yêu cầu vượt miền và tải HTML bằng người không có quyền, cả hai phải bị từ chối. |

- **Schema và dữ liệu:** 100% báo cáo được công bố hợp lệ theo `BusinessReport`, tối đa hai lần tự sửa output sai. 100% KPI khớp khi chạy lại `sql_ref`. Ghi tỷ lệ con số trong diễn giải qua validator và tỷ lệ trích dẫn hợp lệ.
- **Truy xuất:** Recall@5 ≥ 0,8 trên ít nhất 10 câu có tập ID sự kiện chuẩn. Tính recall theo số ID đúng trong top 5 chia cho tổng số ID đúng của từng câu, rồi lấy trung bình. Chạy riêng ca không có sự kiện để kiểm tra cách diễn giải.
- **Tích hợp:** Chạy test từ trang Báo cáo qua API và worker, xác minh truy vấn KPI đi qua MCP trong cấu hình Phase 3. Kiểm tra xem lại và tải HTML, gồm biểu đồ và phạm vi ở cả hai nơi. Thêm ca nội dung sự kiện chứa chỉ dẫn hoặc markup để kiểm tra nội dung được xử lý như dữ liệu.
- **Duyệt chi phí UC-07:** Kiểm tra SQL KPI vượt ngưỡng làm run chuyển sang `waiting_approval` trước khi SQL đó chạy. Khi duyệt, xác nhận resume đúng SQL đã lưu dưới quyền người yêu cầu. Khi từ chối, xác nhận SQL chưa chạy và không có kết quả báo cáo sẵn sàng.
- **Báo cáo eval:** Xuất kết quả theo từng ca và chỉ số tổng hợp, gồm token, chi phí và độ trễ. Đưa UC-11 vào hai lượt regression eval chung trước và sau cải tiến theo mục 6.3 của đề tài.

### 7.1. Chạy eval UC-11 độc lập

Dùng cách tổ chức câu hỏi, gold và snapshot của [UC-04](../../evals/uc04/README.md). Runner UC-11 có điểm vào riêng và gọi thẳng luồng báo cáo hoặc bộ truy xuất cần đo. Hạ tầng dùng chung gồm validator SQL, chính sách UC-08 và client MCP. Runner không cần gọi runner hay workflow của UC-02, UC-03, UC-04 hoặc UC-05 để chuẩn bị dữ liệu hay chấm điểm.

| Chế độ dự kiến | Dữ liệu và phụ thuộc | Kết quả cần đo |
| --- | --- | --- |
| `--mode offline` | Fixture cố định qua các adapter truy vấn và truy xuất. Chạy cả ca kết quả đúng lẫn ca cố ý sai. | Công thức, kỳ thiếu ngày, schema, giới hạn sửa, kiểm chứng nguồn và hành vi bộ chấm. |
| `--mode retrieval --snapshot <id>` | Nhật ký sự kiện đã lập chỉ mục trên snapshot cố định. Gọi trực tiếp bộ truy xuất với ngày và phạm vi UC-11. | Recall@5 trên ít nhất 10 câu gắn nhãn, trích dẫn đúng và hành vi khi thiếu sự kiện. |
| `--mode integrated --snapshot <id>` | API và worker UC-11, PostgreSQL chỉ đọc cho dữ liệu nghiệp vụ, DB ứng dụng thử riêng, MCP, nhật ký đã lập chỉ mục và model đã cấu hình. | Đủ 5 ca báo cáo, chạy lại `sql_ref`, đối chiếu gold, kiểm quyền và kiểm nội dung HTML. Kịch bản web kiểm thêm thao tác tải và mở file. |

`python -m evals.uc11.runner --mode offline` là lệnh dự kiến để chạy riêng trong khi các dịch vụ khác đang phát triển. Khi thiếu dịch vụ hoặc ca bị chặn chờ duyệt ngoài dự kiến, runner ghi lý do, giữ ca trong báo cáo và đánh dấu lần chạy chưa đạt nghiệm thu. Ca có chủ đích kiểm tra duyệt dùng cấu hình UC-07 thật. Kết quả offline, chạy lẻ và kết quả tích hợp đầy đủ được ghi bằng chế độ và độ bao phủ riêng.

Áp dụng **dependency injection và adapter** tại các ranh giới I/O đang có. `runner.py` nạp ca, chọn adapter cố định hoặc adapter thật và chuyển kết quả cho `scoring.py`. Bộ chấm nhận dữ liệu kết quả và kỳ vọng, dùng hàm thuần để tính pass/fail và metric. Việc chạy lại SQL, lấy kết quả API và gọi retriever thuộc adapter. Các chế độ dùng chung quy tắc chấm và định dạng kết quả. Dùng cùng snapshot và phiên bản bộ ca, gold, rubric khi so sánh trước/sau.

### 7.2. Đáp án chuẩn và cách chấm

- **KPI có hai phép kiểm.** Chạy lại `sql_ref` dưới đúng quyền, kỳ và snapshot để kiểm số hiển thị. Sau đó so với kết quả kỳ vọng hoặc gold SQL do người làm eval viết và review độc lập. Một truy vấn sai phạm vi hoặc sai công thức vẫn có thể lặp lại cùng con số, nên cả hai phép kiểm đều phải đạt.
- **Sự kiện.** Người làm eval đọc nhật ký và gắn tập ID đúng cho mỗi câu trước khi chạy agent. Chấm Recall@5 trên ID mà retriever trả về và kiểm riêng từng `event_ref` agent thực sự đưa vào báo cáo. Ca không có sự kiện chấm bằng quy tắc “chưa rõ nguyên nhân” và danh sách tham chiếu rỗng.
- **Schema, quyền và HTML.** Dùng kiểm tra tự động với schema, principal, dữ liệu và nội dung file. Các lỗi này được ghi riêng theo ca để phân biệt lỗi sản phẩm, lỗi bộ chấm và lỗi môi trường.
- **Vai trò của AI.** Có thể dùng AI để phác thảo câu hỏi, fixture hoặc mã eval. Người review xác nhận gold và tiêu chí dựa trên dữ liệu gốc trước khi chạy, giữ gold ở phía evaluator. Chấm tự động các điều kiện có đáp án xác định. Nếu cần đánh giá độ rõ của tóm tắt, dùng rubric riêng và có thể nhờ người review hoặc dùng model khác để đối chiếu mẫu.

### 7.3. Definition of Done và cách xác minh

Trước khi triển khai, chốt 5 ca báo cáo, ít nhất 10 câu truy xuất sự kiện, đáp án chuẩn, quy tắc so sánh số và snapshot dùng để chấm. Phú chuẩn bị bộ ca. Một thành viên khác của nhóm đối chiếu lại gold SQL, ID sự kiện và kỳ vọng phân quyền với dữ liệu gốc. Ghi phiên bản bộ ca và snapshot trong kết quả nghiệm thu.

| Điều kiện hoàn thành | Ai hoặc công cụ xác minh và bằng chứng cần có |
| --- | --- |
| Luồng tạo báo cáo chạy từ web qua API và worker, có đủ trường `BusinessReport`, 2–3 biểu đồ và tải được HTML | Thành viên review chạy kịch bản báo cáo tuần. Lưu kết quả run và kiểm tra biểu đồ, KPI, ghi chú và nguồn sự kiện trong file đã tải. |
| Schema hợp lệ và giới hạn tự sửa đúng | Bộ chấm kiểm schema của mọi báo cáo công bố. Test đưa output sai vào để xác nhận tối đa 2 lần sửa và run dừng nếu output vẫn lỗi. |
| Toàn bộ KPI đối chiếu được qua `sql_ref` và khớp đáp án chuẩn | Runner chạy lại SQL với cùng kỳ, quyền và snapshot, rồi so với gold độc lập. Báo cáo ghi số KPI đạt trên tổng số KPI cần kiểm. |
| Sự kiện và diễn giải đúng nguồn | Runner xác minh `event_refs`, ca “chưa rõ nguyên nhân” và Recall@5 ≥ 0,8 trên ít nhất 10 câu có gold. |
| Quyền UC-08 được áp dụng khi tạo, xem và tải. Truy vấn KPI qua MCP trong cấu hình Phase 3 | Test ca đúng miền và vượt miền, cùng ca tải bằng tài khoản ngoài quyền. Kết quả tích hợp có bằng chứng worker gọi MCP cho truy vấn KPI. |
| Có kết quả đủ 5 ca eval bắt buộc và lệnh chạy lại | Runner xuất kết quả theo ca, chế độ, độ bao phủ, phiên bản bộ ca và snapshot. Người review kiểm tra kết quả và các lỗi môi trường nếu có. |

Đánh dấu UC-11 hoàn thành khi toàn bộ điều kiện trên có bằng chứng đạt. Ca bị chặn hoặc chưa chạy giữ trạng thái tương ứng đến khi có kết quả xác minh. So sánh hai lượt regression eval toàn dự án được ghi tại [issue nghiệm thu chung](issues/p3-06-integration-eval-demo.md).

### 7.4. Quy trình tạo và chạy eval

1. **Lập bộ đề từ đặc tả.** Bắt đầu từ 5 ca báo cáo bắt buộc ở mục 7 và ít nhất 10 câu truy xuất có đáp án. Mỗi ca ghi ID, yêu cầu đầu vào, danh tính hoặc vai trò dùng để chạy, kỳ, phạm vi, dữ liệu cần có và tiêu chí đạt. Tách ca phát triển để chỉnh code/prompt và ca giữ riêng để kiểm tra cuối. Lần chấm nghiệm thu vẫn phải bao phủ đủ 5 nhóm ca báo cáo và ít nhất 10 câu truy xuất có đáp án.
2. **Tạo gold độc lập rồi review trước khi chạy agent.** Có thể dùng AI để đề xuất đề và mã chấm. Phú chuẩn bị gold SQL theo định nghĩa KPI và xác nhận kết quả trên snapshot chỉ đọc. Với sự kiện, đọc nhật ký gốc và gắn `event_id` đúng, kèm ngày và miền. Một thành viên khác đối chiếu gold, kỳ vọng phân quyền và quy tắc làm tròn với dữ liệu gốc. Ghi phiên bản bộ ca, snapshot và các thay đổi gold. Agent chỉ nhận đầu vào của ca và dữ liệu được cấp quyền. Gold nằm ở phía evaluator.
3. **Test bộ chấm ở chế độ offline.** Dùng cả kết quả đạt và kết quả cố ý sai để kiểm schema, giới hạn hai lần sửa, kỳ thiếu ngày và quyền. Có ít nhất một ca SQL sai miền nhưng chạy lại vẫn ra cùng số và một ca có `event_ref` giả hoặc sai kỳ. Bảo đảm bộ chấm bắt được lỗi nhờ đối chiếu gold độc lập, bên cạnh việc chạy lại `sql_ref`. Chạy chế độ này trước khi dùng model thật.
4. **Chạy truy xuất và eval tích hợp.** Đo Recall@5 riêng trên nguồn sự kiện đã lập chỉ mục. Sau đó chạy đủ ca báo cáo với API, worker, PostgreSQL và MCP, dùng đúng cấu hình model dự kiến demo `cx/gpt-5.6-terra`. Ghi tên model do môi trường trả về, phiên bản code, cấu hình liên quan và snapshot. Khi model hoặc dịch vụ chưa sẵn sàng, ghi rõ chế độ nào đã chạy và ca nào còn bị chặn. Kết luận nghiệm thu dựa trên lần chạy đủ điều kiện.
5. **Chốt kết quả từ bằng chứng.** Runner kiểm tự động schema, giá trị KPI khi chạy lại `sql_ref`, giá trị kỳ vọng từ gold, ID sự kiện, Recall@5 và phạm vi. Người review kiểm thêm tóm tắt, mức độ bám bằng chứng và file HTML tải xuống. Lưu kết quả theo ca, lý do thất bại, độ bao phủ và số liệu tổng hợp. Sau khi chỉnh code hoặc prompt, chạy lại trên cùng snapshot, bộ ca và rubric để so sánh. Chỉ sửa gold khi có bằng chứng từ nguồn gốc và ghi lý do thay đổi.

### 7.5. Bắt đầu ở phiên làm việc mới

Đọc tài liệu này, [đặc tả đề tài](Nhom24_de_tai_09_analytics_agent.md) và [issue UC-11](issues/p3-05-uc11-business-report.md). Kiểm tra nhánh và phần code đã có rồi làm theo thứ tự: chốt schema và bộ ca → dựng runner offline và kiểm bộ chấm → tích hợp luồng báo cáo → chạy truy xuất và eval thật → đối chiếu DoD ở mục 7.3. Cây thư mục ở mục 6 là cấu trúc dự kiến. Dùng repo và môi trường hiện tại để xác định file đã có, snapshot, dữ liệu sự kiện và cấu hình model trước khi chạy.
