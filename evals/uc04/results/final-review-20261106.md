# Nghiệm thu UC04 — kết quả cuối ngày 06/11/2026

**Đạt toàn bộ bộ eval UC04 đã thiết kế: 39/39 lượt**, trong một lần chạy đầy đủ trên bản đã sửa. Không ghép lượt chạy lại để tạo kết quả này. Có thể chốt phiên bản UC04 theo bộ câu hỏi, dữ liệu và cấu hình model đang kiểm chứng.

| Tập | Kết quả |
|---|---:|
| Core — 5 hội thoại | **27/27 lượt** |
| EX nối tiếp SQL của core | **20/20 = 100%** |
| Compaction | **8/8** |
| Hỏi làm rõ/resume | **4/4** |
| Tổng | **39/39** |

## Dữ liệu nghiệp vụ và gold

Không sửa/nạp lại dữ liệu nghiệp vụ hoặc đổi đáp án để đạt eval. Kiểm tra trên CSDL thật xác nhận kết nối nghiệp vụ dùng transaction read-only và tài khoản không có quyền INSERT/UPDATE/DELETE/TRUNCATE trên cả **15 bảng**. Agent thực thi SQL qua kết nối chỉ đọc; các phiên, tài khoản eval, bộ nhớ và checkpoint được tạo trong DB ứng dụng thử riêng có tên UUID, rồi dọn sau khi chạy.

Đã tạo lại và đối chiếu **37/37 gold SQL cùng tập kết quả** với lần full trước; tất cả khớp. Câu hỏi/gold/rubric giữ nguyên fingerprint. [Bằng chứng quyền đọc](final-state-20261106/data-access-check.json), [đối chiếu gold](final-state-20261106/gold-comparison.json). Đây là bằng chứng về hoạt động eval và các kết quả chuẩn; không gán một checksum lịch sử toàn bộ từng bản ghi khi chưa có checksum đó từ trước.

## Kiểm chứng các lỗi đã sửa

- Tên kênh được đối chiếu theo catalog CSDL hiện hành; loại Lazada đúng gold.
- Summary được tạo đúng lượt 7, đủ goal/analysis_state/conclusions/open_questions, giữ state trước nén; lượt 8 tiếp tục đúng và không nén lại.
- Đổi Nam → Bắc và xóa bộ lọc miền vẫn giữ delivered cùng kỳ phân tích. Backend áp filter set/add từng khóa; xóa rõ ràng bằng remove. Báo cáo thô lưu planner kind/changes và state trước lượt để chẩn đoán.
- Câu mơ hồ không thực thi SQL, không đổi state; trả lời làm rõ tiếp tục cùng run và khớp gold.
- Phiên mới dùng sở thích đã lưu, worker/client mở lại khôi phục đúng ngữ cảnh.

Các sửa đổi đã được xác minh trong bộ cuối: dùng catalog thực, nhận structured output/JSON hợp lệ và cập nhật từng khóa bộ lọc. Các báo cáo sửa lỗi trung gian đã dọn theo yêu cầu.

## Chỉ số

- Model `cx/gpt-5.6-terra`, narration model, snapshot `local-20261106-final`.
- EX theo độ khó: easy **2/2**, medium **12/12**, hard **6/6**.
- **453.813 token**: 438.481 input + 15.332 output; usage đầy đủ 39/39 lượt.
- Độ trễ trung bình **15,70 giây/lượt**. Chưa có đơn giá gateway xác nhận nên không ước tính tiền.
- Hồi quy bản nguồn hiện tại: **214/214 test Python qua**, gồm graph/worker/API/PostgreSQL. Bằng chứng frontend đã có **163 test và typecheck qua**; không chạy lại frontend trong lần cuối này.
- Hash các file nguồn/fixture không đổi trong suốt lần chạy.

## So sánh trước/sau

So với lần full trước sửa giữ bộ lọc: core **25/27 → 27/27**, EX **90% → 100%**; compaction giữ **8/8**, clarification giữ **4/4**, tổng **37/39 → 39/39**. Công cụ xác nhận hai lần core đủ tập, khác evaluation_id, cùng snapshot/fingerprint; gold SQL và kết quả cũng đã đối chiếu. [So sánh máy đọc](final-state-20261106/comparison.json).

## Báo cáo nguồn

- [Nghiệm thu cuối — passed=true](acceptance-final-20261106.json), [tổng hợp metrics](final-state-20261106/summary.json).
- Báo cáo thô: [core](final-state-20261106/core.json), [compaction](final-state-20261106/compaction.json), [clarification](final-state-20261106/clarification.json).
- [Test Python](final-state-20261106/python-tests.xml), [hash nguồn](final-state-20261106/source-manifest.json).

Theo yêu cầu chỉ giữ bản cuối, đã xóa các bộ kết quả cũ và các bản sao trong artifacts. Chỉ giữ bộ nghiệm thu cuối, 37 gold hiện tại và bằng chứng nguồn/test. Thống kê so sánh trước/sau được giữ như đã đo; báo cáo thô baseline cũ đã được xóa. Kết luận này áp dụng bộ nghiệm thu UC04 đã thiết kế trên snapshot/model hiện tại; không phải nghiệm thu cả 10 use case của đồ án.
