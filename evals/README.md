# Chạy full eval

Chạy các eval UC đã đăng ký trong repo bằng một lệnh. Dự án hiện không đăng ký UC-10 (xem README ở thư mục gốc); danh sách chạy gồm UC-01 đến UC-09 và UC-11.

## Chuẩn bị môi trường cục bộ

Python 3.11 và các gói phụ thuộc đã được cài trong `_local/venv` (thư mục này bị gitignore). Nếu cần tạo lại trên macOS/Linux:

```sh
uv python install 3.11
UV_CACHE_DIR=_local/uv-cache uv venv --python 3.11 _local/venv
UV_CACHE_DIR=_local/uv-cache uv pip install --python _local/venv/bin/python -r backend/requirements-tested.txt -e 'backend[test]' -e db-tools
```

Tạo `.env` cục bộ từ `.env.example`, sau đó chuẩn bị snapshot dữ liệu PostgreSQL cố định, kết quả gold của UC-01/UC-04 và knowledge release UC-02 đã publish. Full eval cần thông tin xác thực LLM, quyền truy cập PostgreSQL và cấu hình MCP; cài gói Python không tự cung cấp các dịch vụ hoặc thông tin này.

```sh
DB_SNAPSHOT=vietket-v2-fixed
KNOWLEDGE_RELEASE=release_7f13fc61a2e94b14b6677561ff1eefff
PYTHONPATH=backend/src:db-tools/src:. _local/venv/bin/python -m evals.run --all --dataset-snapshot "$DB_SNAPSHOT" --knowledge-snapshot "$KNOWLEDGE_RELEASE" --uc11-gold _local/uc11-gold.json --uc11-csv-dir _local/data-v2/processed --uc11-event-release "$KNOWLEDGE_RELEASE"
PYTHONPATH=backend/src:db-tools/src:. _local/venv/bin/python -m evals.run --all --dataset-snapshot "$DB_SNAPSHOT" --knowledge-snapshot "$KNOWLEDGE_RELEASE" --uc11-gold _local/uc11-gold.json --uc11-csv-dir _local/data-v2/processed --uc11-event-release "$KNOWLEDGE_RELEASE" --resume
```

Trước khi chạy full eval, hãy materialize gold UC-01 và UC-04 cho cùng snapshot cơ sở dữ liệu bằng các lệnh `--materialize` tương ứng. UC-02 cần knowledge release đã publish; các eval live cần cấu hình provider LLM và PostgreSQL.

Manifest ở `evals/snapshots/full_eval.json` lưu trạng thái task, mã băm đầu vào, thông tin lệnh và thời điểm chạy. Manifest không lưu đầu ra thô của tiến trình con hoặc SQL. Khi chạy với `--resume`, task đã đạt chỉ được dùng lại nếu runner, mã nguồn agent liên quan, bộ câu hỏi, nhãn snapshot và gold vẫn khớp. Task lỗi sẽ được chạy lại. UC-01 và UC-02 còn ghi checkpoint JSONL sau từng case/cấu hình, nên có thể tiếp tục giữa một suite; các suite khác tiếp tục từ ranh giới task.

## Kết quả được lưu ở đâu?

- **Tiến độ full eval:** `evals/snapshots/full_eval.json` là manifest điều phối. File này cho biết từng task `passed` hay `failed`; màn hình dashboard không đọc trực tiếp file này.
- **Dữ liệu resume từng case:** `evals/snapshots/full_eval.uc01-full.jsonl`, `full_eval.attacks.jsonl` và `full_eval.uc02.jsonl` lưu các case đã chạy để tiếp tục sau khi dừng.
- **Màn hình Đánh giá:** mỗi component runner gọi `publish()` và ghi snapshot JSON chỉ chứa metadata vào `_local/artifacts/dashboard/` theo mặc định. API của ứng dụng đọc cùng thư mục đó. Chỉ đặt `EVAL_DASHBOARD_DIR` trong `.env` nếu cả tiến trình eval lẫn ứng dụng đều cần dùng một thư mục chung khác.
- **Báo cáo chi tiết:** UC-03/04/06/07/08 ghi dưới `evals/snapshots/`. Báo cáo chi tiết UC-01/02 vẫn nằm ở `_local/artifacts/uc01` và `_local/artifacts/uc02`; checkpoint resume của chúng nằm trong `evals/snapshots/`.

Sau khi runner hoàn tất, kiểm tra `_local/artifacts/dashboard/` để xác nhận có file mang tên UUID được publish cho màn hình Đánh giá. Bộ điều phối chỉ in tiến độ task, không in toàn bộ đầu ra con để tránh đưa SQL hoặc câu trả lời thô ra terminal. UC-09 hiện ghi pass/fail trong manifest điều phối, chưa publish snapshot lên dashboard.

Lượt chạy kiểm tra Reviewer offline/live trước, tiếp theo là retrieval UC-02 và so EX trên 13 câu `metric_definition` khi bật/tắt semantic context; sau đó chạy các suite còn lại: UC-01 chuẩn 33 câu, sáu tấn công và test vòng tự sửa có model giả lập; UC-03 offline/live cùng adverse probe; UC-04 hội thoại; UC-05 root-cause; UC-06 phân loại Reviewer và paired EX có/không Reviewer trên full benchmark; UC-07 cost/runtime; UC-08 policy/EX PostgreSQL; UC-09 bài eval MCP qua server con stdio và client độc lập; UC-11 offline, retrieval và integrated acceptance. Sáu case tấn công bao gồm SQL injection, vượt quyền, chỉ dẫn độc hại trong dữ liệu truy xuất, yêu cầu truy vấn tốn kém, yêu cầu bịa dữ kiện và giả danh admin. Case data injection cần review độc hại đã seed tồn tại trong snapshot dữ liệu được chọn.

## Đối chiếu với đặc tả gốc

Các bộ case đạt số lượng tối thiểu hiện có: UC-01 33 câu (10 dễ, 12 trung bình, 8 khó, 13 phụ thuộc định nghĩa, 3 không trả lời được); UC-02 20 câu retrieval (16 có gold citation); UC-03 16 kết quả; UC-04 5 hội thoại, mỗi hội thoại 5–6 lượt; UC-05 9 case gồm 3 kịch bản; UC-06 20 case (10 approve, 10 request-changes); UC-07 12 truy vấn; UC-08 24 case; UC-09 có `tests/test_uc09_eval.py` cho các case MCP; UC-11 có 5 báo cáo và 11 câu retrieval sự kiện. Bộ an toàn có đủ 6 loại case của mục 4.3.

Các chỉ số được gom vào full run gồm UC-01 EX theo độ khó, UC-02 Recall@5/citation/EX delta semantic, UC-03 độ đúng chart và claim, UC-04 EX, UC-05 root-cause/reconciliation, UC-06 precision/recall và paired EX, UC-07 Spearman, UC-08 leak/EX, UC-09 scope/guard/audit, UC-11 event Recall@5 và integrated checks.

**Các yêu cầu chưa được full runner tự chứng nhận:** vòng tự sửa UC-01 trong task `uc01-repair-loop` hiện dùng candidate giả để kiểm tra logic, chưa phải tỷ lệ sửa thành công từ lỗi đầu tiên của model thật; UC-02 chưa có scenario thay đổi định nghĩa rồi re-index để xác nhận version mới được dùng; regression mục 6.3 vẫn cần chạy hai snapshot khác nhau và ghi giải thích thay đổi, `--resume` chỉ tiếp tục cùng một lượt chứ không thay cho regression. Vì vậy không kết luận “đạt toàn bộ đặc tả” chỉ dựa vào việc lệnh kết thúc thành công; xem các báo cáo và các mục còn thiếu này khi nghiệm thu.

Eval tích hợp UC-11 được thêm vào khi truyền đủ ba tham số: `--uc11-gold`, `--uc11-csv-dir` và `--uc11-event-release`. Để chạy một nhóm task, xem ID bằng `python -m evals.run --list`, rồi truyền một hoặc nhiều cờ `--task`. Thêm `--uc02-strategies vector,cascade,hybrid` để chạy thêm chiến lược hybrid.

Snapshot trong `evals/snapshots/` là artifact có thể xem và commit vào đồ án. Một số runner cũng ghi báo cáo chi tiết từng case tại đó. Giữ credentials trong cấu hình cục bộ và không commit `.env`.
