# Thuật ngữ phân tích dữ liệu trong Việt Kết Analytics

## Chỉ số kinh doanh

| Thuật ngữ | Ý nghĩa và cách hiểu trong đồ án |
| --- | --- |
| **Metric** (chỉ số) | Đại lượng đo được, có công thức và phạm vi rõ ràng. Ví dụ số đơn, tổng giá trị hàng hóa hoặc tỷ lệ hủy đơn. |
| **KPI** (*Key Performance Indicator*) | Chỉ số hiệu suất chính được chọn để theo dõi. UC11 hiển thị GMV, giá trị giao dịch thuần và tỷ lệ hủy. |
| **GMV** (*Gross Merchandise Value*) | Tổng giá trị hàng hóa của các đơn đã giao, kể cả đơn chuyển sang trạng thái trả hàng sau khi giao. Việt Kết cộng giá từng dòng hàng (`order_items.price`), tính theo ngày mua và bỏ phí vận chuyển. Chỉ số thể hiện quy mô giao dịch hàng hóa. |
| **Giá trị giao dịch thuần** (*Net GMV*) | GMV trừ tiền hoàn của chính tập đơn đã tính vào GMV. Khoản hoàn được trừ một lần theo đơn. Chỉ số thể hiện giá trị giao dịch sau hoàn tiền. |
| **Số đơn** (*Order count*) | Số đơn hàng trong kỳ và phạm vi đã chọn. Một đơn có thể chứa nhiều dòng hàng nhưng chỉ được đếm một lần. |
| **Tỷ lệ hủy đơn** (*Cancellation rate*) | Số đơn hủy chia cho tổng số đơn trong cùng kỳ và phạm vi, rồi nhân 100. Ví dụ 8 đơn hủy trên 1.000 đơn tương ứng 0,8%. Khi không có đơn, tỷ lệ không xác định. |

Ví dụ một đơn đã giao có hai dòng hàng giá 600.000 ₫ và 400.000 ₫, sau đó được hoàn 200.000 ₫. Đơn này đóng góp **1.000.000 ₫ GMV** và **800.000 ₫ giá trị giao dịch thuần**. Cả hai giá trị được gắn với kỳ mua của đơn.

## Kỳ báo cáo và so sánh

| Thuật ngữ | Cách đọc trên báo cáo |
| --- | --- |
| **Kỳ báo cáo** (*Reporting period*) | Khoảng thời gian được chọn để tổng hợp số liệu. UC11 hỗ trợ tuần ISO, tháng, quý và năm. |
| **Tuần ISO** | Theo ISO 8601, tuần bắt đầu vào thứ Hai và kết thúc vào Chủ nhật. Tuần 01 là tuần chứa ngày 4 tháng 1. Một năm ISO có 52 hoặc 53 tuần. Ngày đầu tháng 1 hoặc cuối tháng 12 có thể thuộc năm ISO liền kề. |
| **Kỳ trước** | Kỳ liền trước có cùng loại kỳ. Với tuần ISO 27/2026, kỳ trước là tuần 26/2026, từ 22/06 đến 28/06/2026. |
| **Cùng kỳ năm trước** (*YoY*, *Year over Year*) | Kỳ tương ứng của năm trước. Với tuần ISO, UC11 dùng cùng số tuần của năm ISO trước. Tuần 27/2026 từ 29/06 đến 05/07/2026, còn tuần 27/2025 từ 30/06 đến 06/07/2025. |
| **Biến động tương đối (%)** | `(Kỳ này − kỳ trước) / kỳ trước × 100`. Cột phần trăm trong UC11 dùng kỳ trước làm mốc. Ô hiện dấu gạch khi thiếu giá trị đối chiếu hoặc giá trị kỳ trước bằng 0. |
| **Điểm phần trăm** (*Percentage point*, pp) | Chênh lệch trực tiếp giữa hai tỷ lệ. Ví dụ tỷ lệ hủy từ 0,60% lên 0,80% là tăng **0,20 điểm phần trăm**, tương ứng mức tăng tương đối **33,33%**. |
| **Ngày chốt dữ liệu** (*Data cutoff*) | Ngày cuối trong khoảng dữ liệu mà báo cáo dùng để xác định độ phủ. Nếu ngày chốt rơi giữa kỳ, UC11 so sánh cùng số ngày đầu kỳ khi dữ liệu đối chiếu đủ. |

## Thuật ngữ khi đọc biểu đồ và kết quả

| Thuật ngữ | Ý nghĩa |
| --- | --- |
| **Chiều phân tích** (*Dimension*) | Thuộc tính dùng để chia số liệu thành nhóm, ví dụ thời gian, miền, kênh bán hoặc danh mục hàng. |
| **Bộ lọc** (*Filter*) | Điều kiện chọn dữ liệu trước khi tính. Với báo cáo Miền Nam, KPI được tính trên các đơn thuộc miền Nam. |
| **Độ chi tiết** (*Granularity*) | Đơn vị của từng điểm dữ liệu. UC11 hiển thị xu hướng theo ngày cho báo cáo tuần hoặc tháng, theo tháng cho báo cáo quý hoặc năm. |
| **Tổng hợp** (*Aggregation*) | Gộp nhiều bản ghi thành số liệu, ví dụ cộng GMV theo ngày. Tỷ lệ hủy của cả tuần được tính từ tổng đơn hủy chia tổng đơn của tuần. |
| **Xu hướng** (*Trend*) | Diễn biến của chỉ số qua thời gian. Biểu đồ đường giúp thấy chuỗi ngày tăng, giảm hoặc thay đổi thất thường. |
| **Mốc so sánh** (*Baseline*) | Giá trị tham chiếu để đọc biến động, ví dụ GMV tuần liền trước hoặc GMV của cùng tuần năm ngoái. |
| **Dữ liệu thiếu** (*Missing data*) | Chưa có đủ dữ liệu để tính một giá trị. UC11 dùng dấu `—` cho giá trị chưa xác định. Số `0` biểu thị giá trị đã tính được bằng 0. |
| **Ngữ cảnh và nguyên nhân** | Nhật ký sự kiện cung cấp bối cảnh cho biến động. Khuyến mãi diễn ra trong cùng tuần với biến động GMV là một quan sát. Kết luận khuyến mãi gây ra biến động cần thêm bằng chứng. |

Xem [định nghĩa nghiệp vụ trong lớp tri thức](../../data/semantic/knowledge.jsonl) và [hướng dẫn demo UC11](../guide/UC11_DEMO.md).
