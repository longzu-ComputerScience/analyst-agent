# Chấm UC-03

Từ thư mục gốc repo, dùng môi trường Python đã cài backend và db-tools.

```sh
python -m evals.uc03.runner --mode offline --output _local/artifacts/uc03/offline.json
python -m evals.uc03.runner --mode live --output _local/artifacts/uc03/live.json
```

Chế độ offline đo quy tắc chọn chart và bộ dựng report thật trên 16 kết quả UC-01 tổng hợp. Chế độ live dùng cùng fixture với `AnalyticsModel` và cấu hình `AGENT_ENDPOINT`, `AGENT_MODEL`, `AGENT_API_KEY` của backend. Mỗi case bắt đầu với ngân sách sửa output mới. Cả hai chế độ dùng các dòng trong fixture, không cần kết nối database.

`cases.jsonl` gán trước loại chart, tên trục, khoảng số claim và các trường hợp cần caveat. Chỉ câu hỏi, intent, metadata thực thi và các ô dữ liệu được đưa vào UC-03. Bộ chấm đọc report công khai, kiểm từng cặp trục, thứ tự thời gian, mode của trace và từng tọa độ bằng chứng. Bộ phân tích câu tiếng Việt xác định đối tượng, mốc so sánh, đơn vị, hướng và phép tính từ câu được công bố. Số đếm và số 0 phải khớp chính xác. Các giá trị khác phải nằm trong ngưỡng sai số tương đối 1%. Mẫu diễn đạt chưa được bộ chấm hỗ trợ sẽ xuất hiện trong `cases[].claims[].errors`.

Các probe trong `adverse.py` đo riêng phản ứng với đề xuất sai, biên làm tròn, chart sai và lỗi provider. Phần này dùng model giả lập trong cả hai chế độ. Các probe không tham gia mẫu số tính độ đúng chọn chart hoặc số token. Thời gian đo bắt đầu ngay trước `prepare_insights` và kết thúc sau `render_insights`, gồm cả lượt sửa. Token lấy từ chênh lệch bộ đếm của client. Run không gọi provider có 0 token. Run thiếu usage ở bất kỳ lượt gọi nào có token bằng `null` và bị loại khỏi trung bình token. Báo cáo đếm cả request, quan sát usage và số run đủ thông tin.

Lệnh trả mã 1 nếu độ đúng loại chart dưới 80%, có claim sai, thiếu claim/caveat bắt buộc, lỗi trục/trace hoặc probe thất bại. Việc dựng DOM/Plotly và quyền đọc lại được kiểm ở test frontend và tích hợp. Để chấm thủ công ý nghĩa, đọc từng cặp `claim` và `evidence` trong JSON, đánh dấu ba tiêu chí cho mỗi câu gồm mô tả đúng điều quan sát, đúng phạm vi và không suy diễn nguyên nhân. Tỷ lệ fidelity tự động chỉ tính các claim đã công bố.
