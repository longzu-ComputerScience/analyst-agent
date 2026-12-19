# Hướng dẫn viết issue

Viết ngắn gọn để người nhận biết **cần làm gì** và **khi nào hoàn thành**. Dùng [mẫu issue](ISSUE_TEMPLATE.md) và tham khảo [mô tả đề tài](Nhom24_de_tai_09_analytics_agent.md) khi cần chi tiết use case.

## 1. Đặt tên

```text
[Phase 1] Tên chức năng
```

Ví dụ:

- `[Phase 1] Chat & Analytics`
- `[Phase 1] Session Management`
- `[Phase 1] Query Approval`
- `[Phase 2] Chat API Integration`

Dùng **Phase 1** cho giao diện và mô phỏng bằng dữ liệu mẫu, **Phase 2** cho kết nối backend/API thật. Đây là cách chia đơn giản để nhóm áp dụng; có thể điều chỉnh theo kế hoạch thực tế.

Không bắt buộc thêm mã UC, FE/BE, Feature hay Sub-issue vào tiêu đề. Nếu cần tham chiếu UC hoặc issue liên quan, ghi một dòng trong Notes.

## 2. Nội dung gồm 4 mục

| Mục | Cách viết |
| --- | --- |
| Overview | 1–2 câu mô tả mục tiêu và dùng mock hay API thật. |
| Scope | 3–5 gạch đầu dòng về màn hình, thao tác hoặc phần việc cần làm. |
| Acceptance Criteria | 3–5 checkbox về kết quả có thể kiểm tra trực tiếp. |
| Notes | Ghi giới hạn hoặc tài liệu liên quan; 1–2 dòng là đủ. |

Mỗi issue tập trung vào một nhóm chức năng. Scope ghi việc cần làm, Acceptance Criteria ghi kết quả để nghiệm thu. Không cần chia issue cha/con nếu công việc vẫn dễ theo dõi.

Với Phase 1, chỉ cần kiểm tra giao diện, thao tác bằng dữ liệu mẫu và khả năng hiển thị trên các kích thước màn hình. Các yêu cầu tích hợp, bảo mật và chỉ số eval của đề tài được thực hiện ở issue tương ứng khi triển khai phần thật.

## 3. Ví dụ cho dự án

**Title:** `[Phase 1] Chat & Analytics`

```markdown
## Overview
Xây dựng giao diện hỏi đáp và hiển thị kết quả phân tích bằng dữ liệu mẫu. Người dùng có thể nhập câu hỏi, xem bảng, biểu đồ và SQL minh họa.

## Scope (Phase 1 - UI + Offline)
- **Khung hỏi đáp**: Nhập câu hỏi và hiển thị hội thoại mẫu.
- **Bảng kết quả**: Hiển thị dữ liệu phân tích mẫu.
- **Biểu đồ**: Hiển thị biểu đồ từ dữ liệu có sẵn.
- **Xem SQL**: Mở/đóng phần SQL minh họa.
- **Trạng thái giao diện**: Hiển thị đang xử lý, chưa có dữ liệu và lỗi giả lập.

## Acceptance Criteria
- [ ] Gửi câu hỏi và nhận câu trả lời mẫu.
- [ ] Bảng và biểu đồ hiển thị đúng dữ liệu mẫu.
- [ ] Có thể mở/đóng phần xem SQL.
- [ ] Hiển thị được trạng thái đang xử lý, trống và lỗi giả lập.
- [ ] Giao diện sử dụng được trên máy tính và điện thoại.

## Notes
Chỉ làm giao diện và mô phỏng trong trình duyệt. Không gọi AI, API backend hoặc chạy SQL thật. Tham chiếu UC-01 và UC-03.
```

## 4. Cách dùng mẫu

Mở [ISSUE_TEMPLATE.md](ISSUE_TEMPLATE.md), điền tiêu đề và nội dung, xóa phần không dùng. Khi tạo issue thủ công, nhập tiêu đề vào ô Title và dán từ `## Overview` trở xuống vào nội dung; không dán phần YAML đầu file.

Mẫu trong `docs/design/` dùng để sao chép, chưa tự xuất hiện trong màn hình chọn template của GitHub. Trước khi tạo issue, chỉ cần kiểm tra: **tên rõ ràng, phạm vi vừa đủ, tiêu chí kiểm tra được và ghi rõ mock/API thật**.
