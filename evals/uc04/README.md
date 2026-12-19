# Eval UC04

**Kết quả full lịch sử ngày 06/11/2026, trước tích hợp UC07:** một lần full đủ **39/39 lượt đạt**; core 27/27, EX 20/20 = **100%**; compaction **8/8**; hỏi làm rõ/resume **4/4**. [Review cuối](results/final-review-20261106.md), [JSON nghiệm thu](results/acceptance-final-20261106.json), [metrics](results/final-state-20261106/summary.json), [so sánh trước/sau](results/final-state-20261106/comparison.json).

Không sửa/nạp lại dữ liệu nghiệp vụ để chấm: tài khoản không có quyền ghi cả 15 bảng, transaction nghiệp vụ read-only; 37/37 gold SQL và kết quả vẫn khớp baseline. Python bản hiện tại 214/214 qua.

Các file câu hỏi/gold SQL và rubric được gom trong `question/`: `conversations.jsonl`, `compaction.jsonl`, `clarification.jsonl`, `case_metadata.json`. Báo cáo nằm trong `results/`; kết quả chạy và gold đã materialize nằm trong `_local/artifacts/uc04/`.

Prompt UC04: `backend/src/analytics_backend/memories/prompts.py`; adapter: `memories/model.py`. Các smoke chỉ dùng adapter UC04; runner đầu-cuối dùng worker ghép UC01/UC04 qua `agents/model.py`. Provider/token/repair dùng chung ở `llm/client.py`. Việc tách module không thêm lời gọi model hay thay bộ câu hỏi/gold.

Prompt/mô tả field UC04 dùng tiếng Anh, yêu cầu phần văn bản đầu ra bằng tiếng Việt; không dịch evidence/giá trị cũ trích dẫn hoặc keys/enums. Đo riêng các đoạn prompt bằng cl100k_base giảm 2.742 xuống 1.145 token; đây là ước tính phần tĩnh, không phải mức giảm tổng chi phí mỗi lượt. Báo cáo kích thước (báo cáo cũ đã dọn) không có lời gọi provider; chưa thay thế eval live sau demo.

`conversations.jsonl` gồm 5 hội thoại, tổng 27 lượt: 26 lượt SQL và 1 lượt ghi nhớ. Gold SQL được viết độc lập trong `build_cases.py`, không lấy từ đầu ra agent. Có **20 lượt nối tiếp cần SQL** dùng làm mẫu số EX; câu đổi chủ đề bắt đầu một phân tích mới cũng bị loại khỏi mẫu số. Các kỳ và bộ lọc của gold đã được chạy trên DB cục bộ; không có gold rỗng trong lần materialize ngày 05/11/2026. Danh mục đã xác minh CH002 = Lazada Việt Kết.

Kết quả lịch sử ngày 05/11 (không phải lần mới nhất): results/acceptance-20261105.json (báo cáo cũ đã dọn): core 27/27, EX 20/20, compaction 8/8, làm rõ 4/4. Chỉ nghiệm thu UC04; không triển khai UC07.

## Thử ít token

Từ thư mục gốc dự án, trong môi trường Python của backend:

```powershell
python -m evals.uc04.smoke
```

Lệnh chỉ gọi planner tối đa 2 lần, tối đa 200 output token/lần, không tự sửa output bằng lời gọi bổ sung. Kiểm tra lượt đầu tạo intent và lượt sau chỉ đổi kỳ. Đây là kiểm tra planner thực qua provider cấu hình trong `.env`, **không phải EX SQL hay eval toàn hệ thống**.

## Bộ hội thoại đầy đủ

```powershell
# Chỉ đọc PostgreSQL, không gọi model:
python -m evals.uc04.runner --snapshot local-20261105 --materialize

# Có gọi model cho cả hội thoại; chỉ chạy khi muốn đo EX đầy đủ:
python -m evals.uc04.runner --snapshot local-20261105 --economy
```

Runner chạy API FastAPI, worker và checkpoint thật. Nó tạo rồi dọn một DB ứng dụng riêng có tên UUID; không ghi sở thích hoặc hội thoại vào tài khoản thật. Dữ liệu nghiệp vụ vẫn được đọc bằng `mcp_reader`. Cần quyền `bootstrap_admin` cục bộ để tạo DB thử; API key và thông tin DB lấy từ `.env`, không ghi ra báo cáo.

Khi `MCP_EXECUTOR_ENABLED=true`, runner chuyển session và run ID vào agent, đồng thời trỏ tiến trình MCP con vào DB ứng dụng tạm để xác thực, ghi audit và đối chiếu phê duyệt. MCP dùng cùng ngưỡng UC07 với worker eval. Xem trường `transport` của từng lượt để xác nhận executor đã chọn.

Có thể dùng `--limit 1` để chạy một hội thoại; báo cáo sẽ ghi `coverage_complete=false`, không công nhận đạt gate đầy đủ. Gold chỉ nằm trong evaluator; agent chỉ nhận tin nhắn, principal và context do worker dựng.

`--economy` chỉ bỏ lời gọi model viết lời văn: câu trả lời vẫn được dựng từ kết quả thật. Planner, SQL và summary giữ model thật. Muốn kiểm tra riêng hội thoại đã sửa có thể dùng `--case-id UC04-02`; lần chạy đó tự nó không đủ gate toàn bộ.

### Ngưỡng UC07 khi eval UC04

Mặc định runner đánh giá riêng UC04: dùng cost threshold `1e18` và scan rows threshold `1000000000000000000` trong bản sao cấu hình của tiến trình eval. Không sửa `.env`, biến môi trường của terminal, cấu hình Chat hoặc worker đang chạy. Lệnh eval cũ dùng nguyên như trên; `--economy` độc lập với chế độ ngưỡng.

EXPLAIN, chặn Cartesian join, SQL read-only, RBAC/PII/row-scope và timeout vẫn giữ nguyên. Đây là ngưỡng hữu hạn rất cao để hạn chế chờ duyệt trong phép đo UC04, không phải tắt toàn bộ kiểm soát UC07.

Muốn dùng ngưỡng hệ thống từ `.env`/môi trường:

```powershell
python -m evals.uc04.runner --snapshot local-20261105 --economy --use-system-cost-limits
```

Runner không tự duyệt. Nếu gặp `waiting_approval`, lượt đó được chấm không đạt với `error_code=UC07_APPROVAL_REQUIRED`; runner hủy lượt thử và xử lý job hủy trước khi tiếp tục để tránh `SESSION_BUSY`. Lượt nối tiếp cần trạng thái từ truy vấn bị hủy vẫn có thể không đạt vì chưa có kết quả phân tích nền. Tùy chọn này không thay thế bài kiểm thử tích hợp duyệt/resume UC07.

Báo cáo mới ghi `cost_policy` gồm mode (`uc04_isolated`/`system`) và hai ngưỡng thực dùng. Khi rescore, executor dùng cùng cấu hình đã chọn và ghi `rescore_cost_policy`, giữ metadata gốc để đối chiếu. Chỉ so sánh chất lượng/độ trễ giữa các lần có cùng điều kiện ngưỡng; báo cáo cũ thiếu trường này không tự được xem là cùng cấu hình.

Thay đổi runner ngày 07/11/2026 được kiểm tra bằng **8 test tập trung đạt**, gồm PostgreSQL tạm và model giả; không gọi provider, không chạy full eval hoặc kiểm thử lại toàn bộ hệ thống. Kết quả full lịch sử ở đầu tài liệu không phải kết quả full mới của runner này.

Hai tập riêng:

```powershell
python -m evals.uc04.runner --snapshot local-20261105 --cases evals/uc04/question/compaction.jsonl --materialize
python -m evals.uc04.runner --snapshot local-20261105 --cases evals/uc04/question/compaction.jsonl --economy
python -m evals.uc04.runner --snapshot local-20261105 --cases evals/uc04/question/clarification.jsonl --materialize
python -m evals.uc04.runner --snapshot local-20261105 --cases evals/uc04/question/clarification.jsonl --economy
```

Compaction có 8 câu ngắn: 6 lượt hoàn tất rồi nén ở lượt 7, lượt 8 tiếp tục mà không nén lại. Hỏi làm rõ có 4 lượt, câu trả lời gửi `/inputs` trên run đang chờ. Báo cáo kiểm tra state không đổi và số lần thực thi SQL bằng 0 trước câu trả lời.

EX = số lượt nối tiếp cần SQL trả kết quả đúng / tổng lượt nối tiếp được kỳ vọng cần SQL. Sai SQL, lỗi thực thi, hỏi lại không cần thiết hoặc lỗi chạy lượt đều tính sai. Lượt đầu, ghi nhớ và làm rõ không thuộc mẫu số. Đích EX ≥80%; các kiểm thử cơ chế phải đạt riêng, không được lấy trung bình với EX để che lỗi cách ly/quyền.

Kết quả và gold lưu tại `_local/artifacts/uc04/`. Snapshot là nhãn dữ liệu do người chạy xác nhận: không ingest/thay dữ liệu giữa materialize và eval. Runner kiểm tra hash gold SQL trước khi gọi model. Bộ so sánh tái sử dụng UC01: so giá trị, bỏ khác biệt alias, xử lý thứ tự hàng và sai số số học; **vẫn yêu cầu thứ tự cột SELECT tương ứng**. Khi chấm sai cần kiểm tra cả giới hạn này trước khi kết luận lỗi hội thoại.

Kiểm thử compaction, scope thay đổi, rollback, retry, API memories và resume cùng run nằm ở `backend/tests/test_uc04_memory.py` và `tests/test_uc04_postgres.py`. Các test này dùng model giả có kiểm soát, không tốn token; hai tập riêng bên trên đã kiểm chứng thêm model thật.

PostgreSQL JSONB tự đổi thứ tự khóa. Runner tái lập thứ tự giá trị bằng metadata cột SELECT trước khi gọi comparator. `--rescore-report <path>` chạy lại SQL đã lưu qua validator và kết nối chỉ đọc để sửa lỗi bộ chấm, không gọi model. Báo cáo gốc được giữ nguyên. `acceptance.py` gộp nguồn và chỉ thay cả một hội thoại khi chạy lại; lưu SHA256 nguồn và giới hạn đo trong kết quả cuối.

Ca chat ngắn không chứng minh summary giảm token: schema/state có overhead. Dùng ca này kiểm chứng ngưỡng và tính đúng; cần chat dài để benchmark tiết kiệm token.

## Báo cáo mục 6 và trạng thái lần kiểm tra mới

Lần full cuối dùng snapshot `local-20261106-final`, artifacts `_local/artifacts/uc04/final-state-20261106/`, báo cáo lưu trong `results/final-state-20261106/`. Đã so sánh với full trước sửa state: EX 90% → 100%, 37/39 → 39/39. Xem [review cuối](results/final-review-20261106.md). Các kết quả cũ đã được dọn theo yêu cầu; chỉ giữ bộ nghiệm thu cuối.

`case_metadata.json` gán độ khó thủ công theo từng lượt: easy là câu độc lập/đổi kỳ tuyệt đối; medium là ghép bảng tính tiền hoặc sửa một chiều/bộ lọc; hard là kỳ tương đối, phủ định/loại giá trị, đổi chủ đề, resume hoặc giữ nhiều ràng buộc. Đây là rubric của nhóm, không phải độ khó do model tự chấm. Mỗi lượt SQL trong tập core có nhãn. Không thay gold, câu hỏi hay mẫu số EX khi bổ sung nhãn; EX theo độ khó vẫn chỉ tính các lượt nối tiếp cần SQL.

Runner mới tự lưu `difficulty`, `suite_fingerprint`, `evaluation_id` và `metrics`: EX tổng/theo độ khó, token tổng/trung bình, độ trễ trung bình cùng số lượt thiếu usage. Token của bước kiểm tra nội dung qua chat được cộng trong model của lượt đó. Sửa sở thích ngoài chat không thuộc mẫu câu hỏi của runner.

`usage_complete=false` nếu provider không trả đủ usage cho một request hoặc request lỗi trước khi nhận usage. Các lượt này được đếm thiếu dữ liệu, không giả định token/chi phí bằng 0. Báo cáo cũ thiếu cờ này vẫn có thể tổng hợp usage đã lưu, nhưng không tự bổ sung bằng chứng còn thiếu về cấu hình/tập eval.

**Các lệnh sau chỉ đọc JSON, không kết nối DB hay gọi model.** Thay các đường dẫn mẫu bằng file báo cáo thô thực tế (`cases`), không dùng file acceptance đã gộp:

```powershell
python -m evals.uc04.reporting --report _local/artifacts/uc04/report-BEFORE.json --output _local/artifacts/uc04/summary-before.json

python -m evals.uc04.reporting --report _local/artifacts/uc04/report-BEFORE.json --candidate _local/artifacts/uc04/report-AFTER.json --change-note "Nêu thay đổi giữa hai phiên bản" --output _local/artifacts/uc04/comparison.json
```

Muốn ước tính tiền, thêm `--input-price-per-million` và `--output-price-per-million`, cùng `--currency` tương ứng bảng giá bạn thực sự dùng. Không có giá hoặc thiếu usage thì tiền để null, không giả định miễn phí. Ước tính dùng toàn bộ token theo giá cung cấp; chưa tính chiết khấu cache/phí router, không phải hóa đơn thực trả. Chưa cài cơ chế tối ưu prompt cache trong ứng dụng ở thay đổi này.

So sánh chỉ đánh dấu `comparison_verified=true` nếu hai lần chạy có ID khác nhau, đều đủ core, cùng snapshot và fingerprint tập câu hỏi/gold/rubric. Chạy lại vài hội thoại, ghép các báo cáo, dùng lại cùng một lần chạy hoặc báo cáo cũ thiếu fingerprint không được coi là đủ bằng chứng hai lần full. Vẫn có thể xem số đo tạm để phân tích, trạng thái sẽ ghi thiếu bằng chứng. Không thêm fingerprint/ID giả vào báo cáo cũ để đổi trạng thái thành đạt.

Để hoàn tất so sánh trước/sau theo mục 6.3, cần chọn bản baseline và bản cải tiến cụ thể, cùng dữ liệu/model/cấu hình so sánh, chạy đầy đủ hai lần theo kế hoạch nhóm rồi ghi giải thích thay đổi. Các kết quả EX ngày 05/11 vẫn giữ nguyên tính lịch sử; chưa có số đo live mới cho kiểm tra nội dung tự do.
