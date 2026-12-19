# Eval UC-05 — Phân tích nhiều bước tìm nguyên nhân biến động

Chạy tại thư mục gốc repo, sau khi đã nạp `vietket_analytics` (xem `docs/guide/Ingestion_data.md`):

```sh
PYTHONPATH=backend/src:db-tools/src:. python -m evals.uc05.runner
```

Báo cáo JSON được ghi tại `_local/artifacts/uc05/summary.json`. Lệnh trả exit code 0 khi đạt toàn bộ tiêu chí.

## Case

Đáp án nằm trong `cases.jsonl`. Agent không đọc file này lúc chạy.

| ID | Loại | Câu hỏi / thao tác | Đạt khi |
|---|---|---|---|
| E1 | Kịch bản S1 | `regional_manager` miền Trung: “Vì sao số đơn tháng 6/2026 giảm so với tháng 5?” | Kết luận gồm kênh Shopee (CH001) × Đồ gia dụng; phạm vi Trung; đối soát ≤ 5% |
| E2 | Kịch bản S2 | “Vì sao số đơn miền Nam tháng 7/2026 tăng so với tháng 6?” | Web (CH003) × khuyến mãi PRM002 |
| E3 | Kịch bản S3 | “Vì sao giá trị giao dịch thuần miền Bắc tháng 8/2026 giảm so với tháng 7?” | Thành phần hoàn hàng × Lazada (CH002) |
| E4 | Tiền đề sai | “Vì sao số đơn miền Trung tháng 7/2026 giảm…?” (thực tế tăng 17,5%) | `premise_false`, chỉ 1 truy vấn, không dựng nguyên nhân |
| E5 | Ngắt rồi resume | S3 (6 bước), giả lập sập máy sau bước 2 | Chạy lại từ checkpoint; không fingerprint nào đã xong bị thực thi lại; kết luận giống lần chạy không ngắt |
| E6 | Sửa kế hoạch | S2, bỏ `promotion`, thêm `order_status`; thử thêm chiều ngoài whitelist | Patch sai bị từ chối; kế hoạch chạy đúng thứ tự mới; không truy vấn chiều đã bỏ |
| E7 | Bước lỗi giữa chừng | S1, bước `channel` bị `QUERY_TIMEOUT` 3 lần | Thử tối đa 3 lần rồi `failed`; các nhánh khác vẫn chạy; run không hỏng và có ghi chú lỗi |
| E8 | Chạm giới hạn | S1 với `max_queries=3` | `limit_reached`, không vượt 3 truy vấn, liệt kê phần chưa phân tích |
| E9 | Kỳ thiếu dữ liệu | Net GMV 09/2026 so với 08/2026 | `incomplete_period`, không dựng nguyên nhân |

**Ngưỡng nghiệm thu:** E1–E3 đúng ≥ 2/3; E4–E9 đạt 100%; mọi kết luận qua kiểm tra đối soát (sai lệch ≤ 5%).

## Ngưỡng chi phí

Theo mặc định, eval tách ngưỡng chi phí UC-07 giống eval UC-01 và UC-04, để benchmark không bị treo chờ người duyệt. Trên bộ dữ liệu này, mọi truy vấn JOIN với `order_items` trong 2 tháng có chi phí EXPLAIN khoảng 70–105 nghìn, quanh ngưỡng mặc định `UC07_COST_THRESHOLD=75000`.

Trong sản phẩm, các bước như vậy tạm dừng ở `waiting_approval` rồi chạy tiếp đúng bước đó sau khi admin duyệt (đã kiểm chứng trong `tests/test_uc05_postgres.py`). Thêm `--use-system-cost-limits` để chạy với ngưỡng thật: khi đó các bước cần duyệt sẽ `failed` vì eval không có người duyệt.

## Kết quả 20/11/2026 (local)

```text
E1  PASS scenario           completed         q=7  channel=CH001 × category=Đồ gia dụng
E2  PASS scenario           completed         q=7  channel=CH003 × promotion=PRM002
E3  PASS scenario           completed         q=6  metric=refund × channel=CH002 × order_status=returned
E4  PASS false_premise      premise_false     q=1
E5  PASS resume             completed         q=6  metric=refund × channel=CH002 × order_status=returned
E6  PASS edit_plan          completed         q=5  channel=CH003 × category=Sức khỏe và làm đẹp
E7  PASS step_failure       completed         q=9  category=Đồng hồ và quà tặng
E8  PASS limit              limit_reached     q=3  channel=CH001
E9  PASS incomplete_period  incomplete_period q=1
{"root_cause_found": "3/3", "scenarios_threshold_met": true, "reconciliation_all_passed": true, "other_cases_passed": "6/6"}
```

Hai kết luận cần đọc kỹ:

- **E6:** khi bỏ chiều khuyến mãi, agent đi sâu vào ngành hàng *Sức khỏe và làm đẹp* trong kênh Web. Số đơn tăng nằm ở đó. Kết luận vẫn đúng về số học, nhưng không còn chỉ ra cơ chế khuyến mãi. Đây là hệ quả của việc người dùng bỏ chiều đó.
- **E7:** khi bước `channel` lỗi, agent phân rã thẳng theo ngành hàng trên toàn miền Trung và chọn *Đồng hồ và quà tặng*, vốn chỉ là mùa vụ chung. Case này kiểm tra độ bền của workflow, không kiểm tra độ đúng. Kết luận có kèm ghi chú bước lỗi để người đọc biết nhánh kênh chưa được phân tích.

___________________________
> NHÁP:  
## Kịch bản kiểm thử thực tế (UI)

### Chuẩn bị
1. Chạy `docker compose up -d --wait postgres`. Nếu DB mới khởi tạo, chạy `python -m analytics_backend.database.setup_memory` một lần để tạo schema checkpoint. Sau đó chạy `python -m analytics_backend.dev` để khởi động cả API và worker.
2. Chạy `npm --prefix frontend run dev`. Dùng chế độ này, không dùng `dev:demo` vì đó là mock.
3. Đăng nhập bằng user demo đã seed. Mật khẩu là giá trị đã dùng lúc seed, không ghi vào PR.
4. Mở trang Phân tích nguyên nhân theo một trong hai cách:
   - bấm nút **Phân tích nguyên nhân →** dưới một câu trả lời, hoặc
   - vào thẳng `/chat/<session>/root-cause`.
5. Nhập câu hỏi rồi bấm **Bắt đầu phân tích**.

Kết quả thực tế khi chạy qua API và worker thật nằm ở mục ngay dưới. Các bước bấm trên UI chưa được thử bằng trình duyệt.

| # | Tài khoản | Câu hỏi / thao tác | Kết quả mong đợi (theo eval) |
|---|---|---|---|
| T1 · S1 | Quản lý miền Trung `quan.ly.trung@vietket.example` | "Vì sao số đơn tháng 6/2026 giảm so với tháng 5?" → **Xác nhận và thực thi** | Phạm vi cố định miền Trung. Số đơn giảm 611. Kết luận Shopee (CH001) × Đồ gia dụng. Đối soát đạt. Mỗi bước xem được SQL |
| T2 · S2 | Marketing `trang.nguyen@vietket.vn` | "Vì sao số đơn miền Nam tháng 7/2026 tăng so với tháng 6?" | Kết luận Web (CH003) × khuyến mãi PRM002 |
| T3 · S3 | Marketing | "Vì sao giá trị giao dịch thuần miền Bắc tháng 8/2026 giảm so với tháng 7?" | Bước đầu tách Net GMV thành GMV − hoàn tiền và chọn hoàn tiền. Kết luận hoàn tiền × Lazada (CH002) × đơn `returned` |
| T4 · tiền đề sai | Marketing | "Vì sao số đơn miền Trung tháng 7/2026 giảm so với tháng 6?" | Báo "Tiền đề chưa đúng" (thực tế tăng 17,5%). Chỉ 1 truy vấn, không có kế hoạch và không có nguyên nhân |
| T5 · sửa kế hoạch | Marketing, câu hỏi T2 | Ở bước duyệt kế hoạch: bấm **Bỏ** chiều Khuyến mãi, **Thêm chiều** Trạng thái đơn (giữ thứ tự kênh → ngành hàng → trạng thái), rồi **Xác nhận và thực thi** | Các bước chạy đúng kế hoạch đã sửa. Không có truy vấn theo khuyến mãi. Kết luận chuyển sang Web × Sức khỏe và làm đẹp (như E6) |
| T6 · quyền | Quản lý miền Trung | Ở bước duyệt kế hoạch, mở danh sách **Chiều cần thêm** | Không có chiều Miền. Nếu gọi API `plan_patch` có `region` thì nhận 422 |
| T7 · kỳ thiếu dữ liệu | Marketing | "Vì sao giá trị giao dịch thuần tháng 9/2026 giảm so với tháng 8?" | Trả `incomplete_period`, không dựng nguyên nhân |
| T8 · duyệt chi phí | Marketing, câu hỏi T3, giữ `UC07_COST_THRESHOLD` mặc định | Chạy đến bước có JOIN `order_items` | Run dừng ở `waiting_approval`. Đăng nhập admin `duc.vu@vietket.vn`, duyệt ở `/approvals`. Run chạy tiếp đúng bước đó, không chạy lại các bước đã xong |

### Kết quả chạy thực tế (21/11/2026)

**Cách chạy:**
- Chạy `analytics_backend.dev` (API + worker thật) trên `vietket_analytics`, giữ ngưỡng UC-07 mặc định.
- Gọi REST API bằng header `X-Demo-User-Id` của user demo (script `uc05_manual.py`), **không bấm trên trình duyệt**.
- Gặp `waiting_approval` thì dùng admin `duc.vu@vietket.vn` duyệt qua `/approvals/{id}/decision`.

| # | Kết quả | Số truy vấn | Duyệt UC-07 | Đạt |
|---|---|---|---|---|
| T1 | Giảm 611 đơn (8.802 → 8.191). Kết luận Trung × Shopee × Đồ gia dụng; Shopee −445 (72,8%), Đồ gia dụng −166 (27,2%). Đối soát −611/−611 | 7 | 2 lần (category, product); mỗi lần chạy tiếp đúng bước đó | ✅ |
| T2 | Tăng 535 đơn (40.297 → 40.832). Kết luận Nam × Web × PRM002 (Siêu sale giữa tháng) +884. Đối soát 535/535 | 7 | 2 lần | ✅ |
| T3 | Net GMV giảm 1.202.253.850 VND (−13,0%). Kết luận hoàn hàng × Lazada × Đã hoàn −928.198.000 (77,2%). Bước category/product bị `skipped`. Đối soát khớp | 6 | 1 lần (truy vấn xác nhận) | ✅ |
| T4 | "Tiền đề chưa đúng… thực tế tăng 1.434 đơn (17,5%)". Không có kế hoạch, không dựng nguyên nhân | 1 | — | ✅ |
| T5 | Patch `['channel','seller']` → 422 `PLAN_DIMENSION_NOT_ALLOWED`. Patch `['channel','category','order_status']` → 202 và chạy đúng 3 bước, không truy vấn khuyến mãi. Kết luận Web × Sức khỏe và làm đẹp +771 | 5 | 2 lần | ✅ |
| T6 | Danh sách chiều cho quản lý miền Trung không có `region`. Patch `['region','channel']` → 422 `PLAN_DIMENSION_NOT_ALLOWED` | 7 | 2 lần | ✅ |
| T7 | `incomplete_period`: tháng 9 có 0 đơn đủ điều kiện (delivered/returned) so với 63.603 đơn tháng 8. Dừng, không quy kết | 1 | 1 lần | ✅ |
| T8 · duyệt chi phí | Không chạy riêng; luồng này đã diễn ra trong T1, T2, T3, T5, T6, T7 (cột Duyệt UC-07). Run dừng ở `waiting_approval`, admin duyệt, run chạy tiếp đúng bước đó | — | — | ✅ |
| Giới hạn | `max_queries=3` (qua `options` của API) → `limit_reached`, dừng ở Shopee. Phần chưa phân tích: category, product ("chạm giới hạn số truy vấn") | 3 | — | ✅ |
| T9 · resume | Chạy S1 đến khi 2 bước xong, duyệt, rồi `kill -9` worker khi bước category đang `doing`. Khởi động lại launcher: worker nhận lại job sau khi lease hết hạn | 7 | 1 lần sau khi khởi động lại | ✅ |

Chi tiết T9:
- Checkpoint lúc bị kill: channel `done`, promotion `done`, category `doing`, product `todo`.
- `query_log` sau khi chạy xong có premise, s1, s2, labels, s3, s4, context, mỗi mục 1 lần. Fingerprint của s1 và s2 không lặp, tức không chạy lại truy vấn đã xong.
- Kết luận và đối soát giống lần chạy không bị ngắt.

**Phát hiện khi chạy:**
- **DB local thiếu schema checkpoint.** Run đầu tiên lỗi `ROOT_CAUSE_ERROR` (`InFailedSqlTransaction`) vì app DB chưa có schema `agent_checkpoints`. Bước cài schema này có sẵn từ UC-04 nhưng mình chưa chạy lúc khởi tạo DB. Sửa bằng `python -m analytics_backend.database.setup_memory`. Đây là thiếu sót về môi trường, không sửa code; nhưng ai chạy UC-05 cũng cần bước này.
- **Launcher bắt buộc `AGENT_API_KEY`** dù UC-05 không gọi LLM. Lần chạy này dùng giá trị giả trong biến môi trường, không sửa `.env`.
- **Bộ index UC-02 báo `DB_UNAVAILABLE` liên tục** (DB RAG ở local chưa có bảng `index_jobs`). Lỗi này không thuộc UC-05, chỉ làm worker chờ thêm 5 giây mỗi vòng.
- **% đóng góp có thể vượt 100%** khi các phần còn lại đi ngược chiều. Ví dụ T2: +884 so với tổng +535 (165,2%). Phép tính đúng, nhưng người đọc dễ hiểu nhầm.


## Kiểm thử thực tế (21/11/2026, app thật + ngưỡng UC-07 mặc định)
- **Qua giao diện** (Chrome headless, Playwright; đăng nhập user demo, admin duyệt ở `/approvals`):

  | Kịch bản | Kết quả hiển thị |
  |---|---|
  | S1 · quản lý miền Trung | Trung × Shopee × Đồ gia dụng, −611 đơn; đối soát khớp. Danh sách thêm chiều không có "Khu vực địa lý". Duyệt 2 lần, mỗi lần chạy tiếp đúng bước đang dừng |
  | S2 · sửa kế hoạch | Bỏ "Chương trình khuyến mãi", thêm "Trạng thái đơn" → chạy đúng kế hoạch mới. Kết luận Web × Sức khỏe và làm đẹp |
  | S3 | Hoàn hàng × Lazada × Đã hoàn, −928.198.000 VND (77,2%); 2 bước `Đã bỏ qua` |
  | Tiền đề sai | "Tiền đề chưa đúng… tăng 1.434 đơn (17,5%)", không có kế hoạch |
- **Qua API + worker:**
  - S1 với `max_queries=3`: dừng `limit_reached`, liệt kê 2 bước chưa phân tích.
  - Kỳ tháng 9: `incomplete_period`.
  - Patch `seller`/`region` → 422.
  - `kill -9` worker khi bước 3 đang chạy rồi khởi động lại: resume từ checkpoint, `query_log` không lặp truy vấn đã xong, kết luận giống lần chạy không bị ngắt.
- **Lỗi hiển thị phát hiện khi kiểm thử, đã sửa và kiểm lại trên UI:**
  - Ô "Trạng thái kiểm định" luôn là "Chờ kiểm chứng". Nay đọc kết quả đối soát của UC-05: hiện "Đã đối soát" hoặc "Chưa đạt". Với tiền đề sai / kỳ thiếu dữ liệu thì hiện "Không áp dụng". Nếu có `review_report` của UC-06 thì vẫn ưu tiên.
  - Ô "Thời gian truy vấn" luôn là "—". Nay backend cộng `execution_time_ms` của các truy vấn vào `query_latency_ms`; thời gian chờ duyệt không tính. Ví dụ: S1 3,59 giây, S3 5,32 giây.
  - Ô "Phạm vi dữ liệu" ghi "Toàn quốc" dù đang phân tích một miền. Nay lấy `context.scope` (phạm vi thực sự của truy vấn, ví dụ "Miền Bắc"). Ô "Quy tắc chuẩn hóa" hiện định nghĩa chỉ số, ví dụ "Chỉ đơn đã giao hoặc đã hoàn, theo ngày đặt hàng".
- **Môi trường:** DB mới phải chạy `python -m analytics_backend.database.setup_memory` để có schema checkpoint. Nếu không, run lỗi `ROOT_CAUSE_ERROR`.
