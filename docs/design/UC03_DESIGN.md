# UC-03 — Biểu đồ và diễn giải insight có số liệu dẫn chứng

| Phụ trách | Giai đoạn | Mảng K | Trạng thái |
|---|---|---|---|
| Hồ Tấn Khải | Phase 3 | K1, K7 | Đã triển khai và kiểm thử offline |

Khi người dùng hỏi “So sánh số đơn theo miền”, UC-01 trả bảng số đơn trong phạm vi tài khoản. UC-03 chọn biểu đồ cột và đưa ra các nhận xét mà người dùng có thể đối chiếu từng con số với bảng đó. **Kết quả thực thi cuối cùng của UC-01 là nguồn bằng chứng. Mỗi nhận xét phải qua validator số liệu của UC-03, kể cả khi reviewer UC-06 đã duyệt câu trả lời.**

Các ngưỡng nghiệm thu lấy từ mục UC-03 trong file Markdown ở thư mục `ĐẶC TẢ UC`. Repo chứa một bản cùng nội dung. Cách trình bày luồng, điểm tích hợp và ma trận nghiệm thu tham khảo thiết kế UC-04 và UC-09. [Đặc tả đề tài](Nhom24_de_tai_09_analytics_agent.md) · [Thiết kế UC-04](UC04_Design.md) · [Thiết kế UC-09](UC09_Design.md)

## 1. Vị trí trong luồng hiện tại

Hiện tại `format_output` tạo `SQLAnswer` với tối đa 50 dòng preview. `compose_answer` soạn câu trả lời và `review_answer` có thể yêu cầu sửa SQL. Khi graph kết thúc, worker nhận cả `SQLAnswer` và `ExecutionResult`. Đây là điểm gắn UC-03 đề xuất, trước giao dịch `Worker.finish`, khi đã biết chính xác bản SQL nào được công bố. Frontend hiện có tab bảng/biểu đồ trong `AnswerView` và bộ render `PlotlyChart`. [Graph UC-01](../../backend/src/analytics_backend/agents/text_to_sql/graph.py) · [Worker](../../backend/src/analytics_backend/worker.py) · [Thành phần hiển thị](../../frontend/src/components/analysis.tsx)

```mermaid
flowchart TD
    A[UC-01 kiểm tra quyền và chi phí] --> B{Được thực thi?}
    B -->|Chờ duyệt hoặc bị chặn| X[Kết thúc lượt xử lý hiện tại]
    B -->|Có| C[Thực thi SQL và soạn câu trả lời]
    C --> D{UC-06 nếu được bật}
    D -->|Yêu cầu sửa| R[Sinh lại SQL] --> A
    D -->|Dừng công bố| X
    D -->|Duyệt hoặc reviewer tắt| E{UC-01 trả kết quả thành công?}
    E -->|Có dòng| F[UC-03 chọn biểu đồ và đề xuất nhận xét]
    E -->|Rỗng| G[Không vẽ, nêu giới hạn]
    F --> H[Kiểm tra chart spec và từng số trong claim]
    H --> I[Worker.finish công bố kết quả]
    G --> I
    I --> J[Chat đọc lại run sau result.ready]
```

| Đầu vào từ UC-01 | Hành vi UC-03 |
|---|---|
| `SQLAnswer.status == ok` và `execution.success` | Dùng `execution.columns`, `data`, `masked_columns`, `truncated`, `approved_preview` và intent của chính lượt thực thi đó. Gán khóa dòng trước khi sắp xếp để vẽ. |
| `no_data` và thực thi thành công | Trả `none`, danh sách insight rỗng, caveat “Không có dòng nào trong phạm vi truy vấn”. Không gọi model. |
| `truncated` hoặc `approved_preview` | Ghi rõ “chỉ xét các dòng được trả về”. Chỉ mô tả giá trị quan sát được. Tránh tỉ trọng toàn tập, xếp hạng toàn kỳ hoặc so sánh kỳ thiếu. |
| Chat hỗ trợ, hỏi lại, từ chối quyền, lỗi SQL, chờ duyệt, reviewer chặn | Bỏ qua UC-03. Sau khi UC-07 resume, chỉ dùng kết quả của phương án thực sự được duyệt. |

UC-06 hỗ trợ phát hiện sai ngữ nghĩa của SQL và câu trả lời nền. UC-03 chỉ nhận kết quả đã qua quyết định cuối của luồng đó. Sửa biểu đồ hoặc bỏ một insight diễn ra trên cùng tập dòng trong bộ nhớ, không kích hoạt sinh SQL, MCP hay truy vấn nghiệp vụ mới. UC-05 phụ trách phân tích nguyên nhân khi người dùng cần điều tra sâu hơn.

## 2. Hợp đồng đầu ra và ví dụ đối chiếu

Backend công bố `result.insight_report` bên cạnh `result.sql_answer`. Trường này là tùy chọn để đọc được run cũ. Các khóa sau là hợp đồng UC-03 đề xuất.

| Trường của `InsightReport` | Ý nghĩa |
|---|---|
| `chart_spec` | `{type, fields, data, layout?}`. `type` là nhãn nghiệp vụ trong sáu loại ở mục 3. `fields` ánh xạ trục hoặc nhãn tới tên cột thật. Backend dựng `data` theo định dạng Plotly từ các dòng nguồn. Với `table` và `none`, `data=[]`. |
| `chart_reason` | Lý do ngắn, ví dụ “Biểu đồ cột so sánh cùng một chỉ số giữa các miền”. |
| `insights[]` | Mỗi phần tử có `claim` và `evidence[]`. Mỗi bằng chứng gồm `column`, `row_key`, `value`. `value` giữ giá trị JSON gốc trước khi định dạng hiển thị. |
| `caveats[]` | Giới hạn được xác nhận từ kết quả hoặc phạm vi truy vấn. Chỉ nêu kỳ chưa đủ khi có thông tin về khoảng bao phủ. |

Ví dụ với hai dòng UC-01 trả về theo thứ tự `[{"region":"Bắc","orders":120},{"region":"Nam","orders":150}]`. Quy ước `row_key` là chỉ số nguyên từ 0 trong mảng gốc của **một** `result_id`. Sắp xếp bảng trên UI hoặc đổi thứ tự các cột trên biểu đồ vẫn giữ khóa này.

```json
{
  "chart_spec": {
    "type": "bar",
    "fields": {"x": "region", "y": "orders"},
    "data": [{"type": "bar", "x": ["Bắc", "Nam"], "y": [120, 150]}]
  },
  "chart_reason": "So sánh số đơn giữa các miền.",
  "insights": [
    {
      "claim": "Miền Nam ghi nhận 150 đơn.",
      "evidence": [
        {"column": "region", "row_key": 1, "value": "Nam"},
        {"column": "orders", "row_key": 1, "value": 150}
      ]
    },
    {
      "claim": "Số đơn miền Nam cao hơn miền Bắc 25%.",
      "evidence": [
        {"column": "region", "row_key": 0, "value": "Bắc"},
        {"column": "orders", "row_key": 0, "value": 120},
        {"column": "region", "row_key": 1, "value": "Nam"},
        {"column": "orders", "row_key": 1, "value": 150}
      ]
    }
  ],
  "caveats": []
}
```

Người dùng bấm vào dẫn chứng của “25%” sẽ thấy hai ô `orders` cùng nhãn miền. Backend tính lại `(150 − 120) / 120 × 100 = 25`. Nếu model đảo miền, dùng sai mẫu số hoặc viết “cao hơn 30%”, validator loại cả nhận xét đó. Nhận xét “150 đơn” vẫn có thể công bố.

## 3. Chọn và kiểm tra biểu đồ

Backend tạo danh sách cột có thể vẽ từ metadata, giá trị và intent. Cột mã dạng số vẫn là định danh. Chỉ số phải có kiểu số hợp lệ và đơn vị xác định khi cần quy đổi. Model đề xuất loại biểu đồ và liên kết cột. Backend lấy các mảng giá trị trực tiếp từ cùng các dòng, giữ cặp nhãn–giá trị trong mọi phép sắp xếp.

| Dạng kết quả và mục đích | `type` | Cách hiển thị |
|---|---|---|
| Một số vô hướng hoặc kết quả rỗng | `none` | Hiện giá trị hoặc thông báo rỗng trong câu trả lời. |
| Chuỗi thời gian có chỉ số | `line` | Sắp theo thời gian. Dùng trace Plotly `scatter` với `mode="lines+markers"`. Giữ khoảng trống khi thiếu giá trị. |
| So sánh cùng chỉ số giữa các nhóm | `bar` | Trục danh mục và trục số. Nhãn nhóm được lấy từ cùng dòng với giá trị. |
| Câu hỏi về cơ cấu, từ 2 đến 6 nhóm loại trừ nhau, đủ tổng thể, số không âm và tổng dương | `pie` | `labels` và `values` lấy từ hai cột đã kiểm tra. Nếu hơn 6 nhóm, chuyển sang cột để so sánh. |
| Quan hệ giữa hai chỉ số số học cùng đơn vị quan sát | `scatter` | Một điểm cho mỗi cặp số hợp lệ, `mode="markers"`. Chỉ mô tả liên hệ quan sát được. |
| Bảng chi tiết, thiếu trục phù hợp, nhóm trùng chưa được tổng hợp, hoặc cần đọc nhiều chỉ số khác đơn vị | `table` | Dùng bảng sẵn có trong chat. |

**Validator chart** kiểm tra enum, tên cột, kiểu dữ liệu, độ dài các mảng, thứ tự cặp theo dòng và tập trace mà `PlotlyChart` hỗ trợ. Loại cột bị mask và giá trị số vô hạn. Với `table/none`, kiểm tra đúng nhánh UI. Với `scatter`, bổ sung hỗ trợ tường minh `markers` vào bộ lọc mode hiện tại. Chỉ gửi các thuộc tính Plotly được frontend cho phép.

Spec sai được phản hồi bằng mã lỗi và tên trường hợp lệ. Cho phép **một lần sinh đầu và tối đa hai lần sửa**, đồng thời tôn trọng ngân sách sửa output còn lại của client dùng chung. Một vòng đếm cả lỗi schema lẫn lỗi ngữ nghĩa, tránh nhân số lượt bằng retry lồng nhau. Khi hết lượt hoặc provider lỗi, dùng bảng đã có hoặc `none` nếu rỗng/vô hướng. Ghi nhận fallback riêng khi chấm độ đúng chọn chart.

## 4. Validator số liệu và giới hạn diễn giải

1. **Khóa phạm vi bằng chứng.** Đánh chỉ số trên `ExecutionResult.data` đầy đủ mà UC-01 trả về. Mỗi tham chiếu phải trỏ đến dòng có thật và cột được phép dùng. Giá trị trong evidence phải khớp ô gốc, kể cả dấu và nhãn nhóm. Cùng một số xuất hiện ở dòng khác không đủ làm bằng chứng.
2. **Ràng buộc ý nghĩa trước khi viết câu.** Đề xuất có cấu trúc gồm loại nhận xét, chỉ số, tham chiếu theo vai trò (giá trị, nhóm, kỳ, mốc gốc, mốc so sánh) và cách hiển thị. Backend dựng câu từ mẫu tiếng Việt tương ứng. Với “cao nhất”, so sánh với tất cả dòng cùng phạm vi và xử lý đồng hạng. Chỉ so sánh các giá trị cùng chỉ số, cùng đơn vị và phạm vi tương thích. Cấm mẫu diễn giải nguyên nhân từ một chênh lệch hoặc tương quan.
3. **Kiểm từng con số ở câu cuối.** Chuẩn hóa dấu thập phân, phân cách hàng nghìn, ký hiệu phần trăm và đơn vị như triệu/tỷ đồng trước khi so. Ngày, năm hoặc nhãn có chữ số cần khớp đúng giá trị chiều trong evidence. Dùng số thập phân để tính. Với giá trị đọc trực tiếp, so với ô đã quy đổi. Với phần trăm thay đổi, tính lại `100 × (mới − gốc) / gốc` từ hai ô có vai trò rõ ràng. Mẫu số bằng 0 hoặc thiếu một mốc thì bỏ nhận xét phần trăm. Phân biệt phần trăm thay đổi và chênh lệch điểm phần trăm khi so hai tỷ lệ.
4. **Áp dụng ngưỡng làm tròn.** Với số kỳ vọng khác 0, yêu cầu `abs(hiển_thị − kỳ_vọng) / abs(kỳ_vọng) ≤ 0,01` sau khi đưa về cùng đơn vị. Giá trị kỳ vọng bằng 0 phải hiển thị bằng 0. Số đếm nguyên hiển thị nguyên thì khớp chính xác. Chỉ dung sai ở bước hiển thị, giữ nguyên giá trị ô trong evidence.
5. **Công bố từng nhận xét đạt.** Mục tiêu là 2–4 insight khác ý khi dữ liệu đủ. Với một số vô hướng, chỉ nêu một sự thật có bằng chứng. Nếu chỉ còn ít hơn hai insight đạt, trả các insight còn lại và caveat phù hợp. Một claim có bất kỳ số, hướng so sánh hay liên kết dòng sai đều bị loại toàn bộ. Ghi từng lần loại bằng `safe_trace` với `request_id`, `stage` và `error_code` kiểm soát, ví dụ `UC03_VALUE_MISMATCH`. Chạy `scan_output` trên report cuối trước khi công bố.

## 5. Lưu, đọc lại và hiển thị bằng hạ tầng hiện có

**Ràng buộc DB.** Dùng nguyên schema của ba database, không thêm bảng, cột, index hoặc migration. Giá trị nghiệp vụ vẫn do worker lưu một lần trong `results.rows_safe`, metadata cột ở `columns_json`. UC-03 cần tái hiện đúng bảng, chart và dẫn chứng khi người dùng mở lịch sử mà vẫn tôn trọng TTL của kết quả. [Schema ứng dụng](../../data/sql/analytics_app.sql) · [Cơ chế hydrate hiện tại](../../backend/src/analytics_backend/database/run_state.py)

- **Khi hoàn tất run.** Trong cùng giao dịch `Worker.finish` đang ghi kết quả và kiểm tra lease/principal, lưu một mô tả gọn có phiên bản trong state nội bộ `uc01.state` đã có. Mô tả gồm `result_id` vừa cấp, loại chart/cột, thứ tự sắp xếp, mã mẫu câu, tọa độ và vai trò của ô, quy tắc đơn vị, mã caveat. Giới hạn ở khóa đã kiểm tra. Giá trị, câu claim đã điền số và mảng Plotly chỉ được dựng từ kết quả được phép đọc. Nếu hủy run hoặc mất lease, không công bố report dở dang.
- **Khi đọc run hoặc lịch sử phiên.** Dùng cùng bộ dựng thuần để tái tạo report theo phiên bản, từ đúng `result_id` và thứ tự dòng đã lưu. Kiểm tra owner, session, scope snapshot và thời hạn của kết quả trước khi đưa report vào `run_view`. Khi hết hạn thì ẩn report và báo kết quả đã hết hạn. Khi scope thay đổi thì dùng lỗi quyền hiện có. Run cũ thiếu mô tả vẫn đọc được. Việc mở lại chat không gọi model, không chạy lại SQL. [Repository và chính sách đọc kết quả](../../backend/src/analytics_backend/database/repositories.py)
- **Trên chat.** Sau sự kiện `result.ready`, UI đọc run qua API hiện tại. `AnswerView` ưu tiên `insight_report.chart_spec`, hiển thị lý do, claim, dẫn chứng và caveat. `table` dùng tab Bảng, `none` ẩn tab Biểu đồ. Nếu bằng chứng nằm ngoài 50 dòng preview, dùng endpoint `GET /api/v1/results/{result_id}` để hiển thị đúng ô có quyền truy cập. Với mock hoặc payload cũ, vẫn đọc `sql_answer.chart` và `insights[].text/evidence_ref`. SSE chỉ mang trạng thái. [Hợp đồng frontend](../../frontend/src/api/contracts.ts) · [Route kết quả](../../backend/src/analytics_backend/api/routes/results.py)

## 6. Cây thư mục và ranh giới triển khai

Các thư mục chính theo README của repo. README dành `agents/insights/` cho UC-03 và `evals/` cho bộ chấm dùng chung. Cây Phase 3 chi tiết đặt bộ mẫu tại `evals/uc03/`. Tên file mới dưới đây là đề xuất cho lần triển khai. [README chính](../../README.md) · [Cấu trúc Phase 3](project-structure.md)

```text
backend/
├── src/analytics_backend/
│   ├── agents/
│   │   ├── insights/                 # Mới, mã nghiệp vụ UC-03
│   │   │   ├── model.py              # Đề xuất chart/nhận xét có cấu trúc
│   │   │   ├── charts.py             # Chọn trục, dựng và kiểm Plotly spec
│   │   │   ├── evidence.py           # Kiểm ô, phép tính, đơn vị và câu cuối
│   │   │   └── report.py             # Điều phối, fallback, tái dựng theo phiên bản
│   │   └── model.py                  # Ghép adapter với provider dùng chung
│   ├── schemas/uc03.py               # Mới, hợp đồng InsightReport và mô tả nội bộ
│   ├── database/
│   │   ├── run_state.py              # Đọc mô tả UC-03 từ state hiện có
│   │   └── repositories.py           # Kiểm quyền/TTL, ghép report vào run
│   └── worker.py                     # Điểm nối sau agent.run, trước và trong finish
└── tests/                            # Test validator và dựng lại report
frontend/
├── src/
│   ├── api/contracts.ts              # Hợp đồng mới và tương thích dữ liệu cũ
│   ├── components/analysis.tsx       # AnswerView, PlotlyChart và dẫn chứng
│   ├── features/chat/                # Màn hình hiện có sử dụng AnswerView
│   └── mocks/server.ts               # Fixture cùng hợp đồng cho chế độ demo
└── tests/                            # Render chart/bảng, mở dẫn chứng, fallback
evals/uc03/                           # Kết quả mẫu, nhãn chuẩn và bộ chấm UC-03
tests/                                # Luồng API → worker → mở lại kết quả
docs/design/UC03_DESIGN.md
```

## 7. Ma trận nghiệm thu

| Tiêu chí đặc tả | Ca kiểm chứng và điều kiện đạt |
|---|---|
| Chart hiển thị được và trỏ đúng cột | Kiểm mọi spec công bố với dữ liệu nguồn, chạy render thật bằng Plotly của frontend cho bốn loại đồ thị, kiểm DOM cho `table/none`. **100%** đúng nhánh, đúng cột và hiển thị được. Tiêm cột không tồn tại, mảng lệch dòng, mode sai, spec sai liên tiếp. Đếm được tối đa hai lần sửa. |
| Chọn loại biểu đồ đúng ≥ 80% | Gán nhãn trước cho ít nhất **15 kết quả mẫu**. Bộ tối thiểu đề xuất gồm 3 chuỗi thời gian (có chuỗi 12 tháng), 3 so sánh nhóm (có 3 miền), 3 bài cơ cấu (có ngành hàng và ca trên 6 nhóm), 2 quan hệ hai chỉ số, 2 bảng chi tiết, 1 số vô hướng và 1 tập rỗng. Có kỳ thiếu dữ liệu trong nhóm thời gian. Chấm loại cuối cùng, kể cả fallback, trên toàn bộ mẫu. Với 15 mẫu cần đúng ít nhất 12. |
| 100% con số công bố truy được | Bộ chấm độc lập đối chiếu câu, đơn vị, hàng, cột và công thức với fixture. Tiêm số đúng ở sai miền, đảo kỳ, mẫu số 0, số làm tròn ngay biên 1% và vượt biên. Mọi claim sai bị loại và có mã trace. Báo cả số claim đề xuất, số bị loại và số công bố. Các ca đủ dữ liệu phải có 2–4 insight để tránh đạt giả khi đầu ra rỗng. |
| Tránh suy diễn nhân quả | Rubric thủ công theo từng claim gồm mô tả đúng điều quan sát, xác định đúng phạm vi và tránh gán nguyên nhân khi thiếu bằng chứng. Ví dụ “Số đơn giảm do đối thủ” phải bị loại dù phần trăm giảm đúng. Ca preview hoặc kỳ chưa đủ phải có caveat. |
| Báo cáo độ trễ và token | Đo từ lúc nhận kết quả UC-01 đến khi có report đã kiểm, gồm cả lượt sửa. Báo số run, độ trễ trung bình (ms/run), token input/output trung bình và số lần fallback. Lấy chênh lệch bộ đếm client quanh bước UC-03. Ghi độ phủ usage nếu provider thiếu số liệu. Ca thực sự không gọi model có 0 token. |
| Liên thông và quyền truy cập | Chạy reviewer bật/tắt trên cùng fixture có số sai. Cả hai phải loại claim. Kiểm reviewer yêu cầu sửa rồi duyệt, chờ duyệt/resume, bị từ chối, approved preview, dữ liệu mask, hủy/mất lease, mở lịch sử sau TTL và sau đổi scope. Dẫn chứng chỉ đến lần thực thi cuối được công bố. |

### Kết quả kiểm chứng trên nhánh UC-03

Bộ eval offline có 16/16 mẫu chọn đúng loại biểu đồ và đúng trục, 29/29 nhận xét công bố truy được về dữ liệu nguồn, 19/19 ca kiểm tra lỗi đạt. Chromium đã render bốn loại đồ thị và kiểm tra mở dẫn chứng ngoài preview. Kiểm thử tích hợp dùng một cụm PostgreSQL tạm, gồm đọc lại report từ lịch sử, kiểm tra quyền và hết TTL.

Từ gốc repo với môi trường Python của backend, chạy `python -m evals.uc03.runner --output _local/uc03-eval.json`. Thêm `--mode live` để đo chất lượng, token và độ trễ của provider đã cấu hình. Lần đo offline dùng bộ chọn xác định và không phát sinh token. Với kết quả có cột bị mask, triển khai ưu tiên bảng đã được phân quyền vì alias SQL có thể che tên cột gốc.
