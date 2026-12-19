# UC4 — Hướng dẫn tự kiểm tra và demo

Cập nhật: **06/11/2026**. Chỉ kiểm tra UC04; không triển khai hoặc demo luồng phê duyệt UC07.

## 1. Code UC4 đã hoàn thiện chưa?

**Đã có đủ phần chính và đạt bộ nghiệm thu UC04 đã chạy**, gồm:

- Ghép intent khi hỏi nối tiếp; đổi kỳ, thêm chiều, thêm/loại/xóa bộ lọc; đổi chủ đề.
- Lưu state đã chốt trong PostgreSQL, mở lại phiên và tiếp tục phân tích.
- Nén lịch sử, giữ đủ bốn mục và bảo toàn state.
- Ghi nhớ sở thích khi được yêu cầu, áp dụng ở phiên mới; xem/sửa/xóa, kiểm tra phiên bản và cách ly tài khoản.
- Hỏi làm rõ trước khi thực thi SQL và tiếp tục đúng run đang chờ.

Kết quả ngày 05/11/2026: **5 hội thoại, 27/27 lượt đạt; EX = 20/20 lượt nối tiếp cần SQL = 100%**. Ca compaction riêng 8/8; ca làm rõ 4/4. Có 126 test Python và 159 test frontend qua; frontend typecheck qua.

Các con số này thuộc **model `cx/gpt-5.6-terra`, snapshot `local-20261105`, chế độ lời văn xác định**. Đây là bằng chứng đã đạt bộ kiểm chứng đó, không phải cam kết mọi câu hỏi hay mọi model đều đúng. Báo cáo cuối gộp lần chạy đầy đủ, chấm lại do lỗi evaluator và chạy lại toàn hội thoại bị ảnh hưởng sau sửa lỗi; các báo cáo ban đầu vẫn được giữ.

Nguồn: [báo cáo nghiệm thu](../../evals/uc04/results/acceptance-final-20261106.json), [chi tiết triển khai](../design/UC04_Implementation.md).

Bản mở rộng giọng văn/độ dài/sở thích cách trả lời ngày 06/11 đã qua **159 test Python, 163 test frontend và typecheck**, dùng model giả để kiểm tra cơ chế, không tốn token API. Chưa chạy lại model thật cho các sở thích mới; xem kịch bản bổ sung trong Demo C để tự kiểm tra trước nghiệm thu bản mở rộng.

## 2. Đổi model thì eval có thể đổi đúng không?

**Đúng. Độ đúng của agent không bất biến theo model.**

| Phần | Điều cần hiểu |
|---|---|
| Câu hỏi, gold SQL/kết quả chuẩn và công thức EX | Giữ cố định khi so sánh model trên cùng dữ liệu và quy tắc nghiệp vụ. Không sửa gold chỉ để model mới đạt. |
| Hiểu câu nối tiếp, đề xuất intent, sinh SQL, viết summary | Do model thực hiện; model khác có thể đưa ra quyết định khác và làm EX giảm. |
| Kiểm tra quyền, schema đầu ra, thao tác ghép state, thời điểm công bố checkpoint, API sở thích | Do backend thực thi. Có test cơ chế độc lập với model, nhưng vẫn cần test đầu-cuối để kiểm tra tương thích model mới. |
| Lời văn hoặc cách viết SQL | Có thể khác mà vẫn đúng. Chấm kết quả và ý nghĩa, không bắt câu chữ hoặc SQL phải giống hệt gold. |

Ví dụ: model A hiểu “Bỏ Lazada ra” là thêm điều kiện loại Lazada. Model B hiểu thành xóa bộ lọc kênh. Cùng bộ eval sẽ cho B sai ở lượt đó; đây là lỗi của hành vi agent với model B, không tự động là lỗi của bộ chấm.

Bộ chấm cũng có thể sai: đợt trước đã sửa tên kênh trong gold và thứ tự cột sau khi lưu JSONB. Vì vậy khi thấy fail phải đối chiếu câu hỏi → state → SQL → kết quả → gold, rồi mới quyết định sửa ở đâu.

Ngay cả cùng model, không nên mặc định mọi lần chạy giống tuyệt đối. Code hiện đặt `temperature=0`, nhưng phiên bản model, định tuyến của 9router/provider hoặc điều kiện dịch vụ có thể thay đổi. Tên alias không đủ chứng minh backend model luôn là cùng một phiên bản.

**Quy tắc sử dụng:** giữ model đã kiểm chứng cho buổi demo. Đổi model, prompt, quy tắc nghiệp vụ, policy hoặc dữ liệu thì chạy lại phần eval bị ảnh hưởng. Muốn tuyên bố model mới đạt nghiệm thu phải chạy đủ bộ, không dùng kết quả model cũ để kết luận.

## 3. Chuẩn bị trước khi demo

Docker đang mở mới là một phần: cần PostgreSQL healthy, API, worker và frontend thật.

### Terminal 1 — backend

```powershell
Set-Location 'D:\01_Study\01_UIT\HK5\SE373\Project\AnalyticAIAgent'
docker compose ps
.\_local\venv\Scripts\python.exe -m analytics_backend.dev
```

Nếu container PostgreSQL chưa chạy, trước lệnh backend dùng `docker compose up -d --wait postgres`. Nếu API/worker đã chạy thì dùng tiến trình hiện có, tránh mở thêm bản thứ hai.

**Sau khi sửa code backend/prompt phải khởi động lại API và worker.** Trong terminal đang chạy `analytics_backend.dev`, nhấn Ctrl+C, chờ cả hai dừng rồi chạy lại lệnh trên. Launcher hiện không tự reload code Python. F5 trình duyệt hoặc chỉ mở lại chat không nạp code mới vào worker. Không cần tắt Docker hoặc khởi động lại frontend nếu chỉ thay đổi backend. Phản hồi lỗi đã lưu trong lịch sử vẫn giữ nguyên; hãy gửi một tin nhắn mới sau khi restart để kiểm tra bản sửa.

Prompt UC04 hiện nằm riêng ở `backend/src/analytics_backend/memories/prompts.py`: `PLAN_RULES` hiểu lượt hỏi/ghi nhớ, `SUMMARY_RULES` nén hội thoại, `REVIEW_SYSTEM` kiểm tra nội dung và `PRESENTATION_RULES` áp dụng sở thích. Phần gọi model ở `memories/model.py`; không cần sửa prompt UC01 để chỉnh nghiệp vụ UC04. Tách module không cần migration DB và không tự chạy lại eval/model.

Các chỉ dẫn UC04 viết tiếng Anh để giảm độ dài prompt. Đầu ra nội dung (câu hỏi làm rõ, summary, mô tả sở thích) yêu cầu tiếng Việt; JSON keys/enums/mã và trích dẫn nguyên văn giữ contract. Khi demo, kiểm tra câu làm rõ và mục bộ nhớ mới vẫn đọc tự nhiên bằng tiếng Việt. Phản hồi cũ đã lưu trong lịch sử không tự đổi ngôn ngữ. Chế độ lời văn vẫn mặc định tiếng Việt và tôn trọng lựa chọn trả lời tiếng Anh nếu bạn đã chủ động lưu/chọn.

- Đợi log API đã nghe cổng và worker đã sẵn sàng nhận job.
- `.env` phải có API key, model, endpoint và thông tin DB đúng. Không cần đổi mật khẩu hay nạp lại dữ liệu khi chỉ demo.
- Trên môi trường mới hoặc sau khi cập nhật dependencies, chạy một lần `.\_local\venv\Scripts\python.exe -m analytics_backend.database.setup_memory` trước backend. DB cục bộ đã setup ở đợt trước thì không cần chạy lại mỗi buổi.
- Mở [health API](http://127.0.0.1:8000/api/v1/health/ready). `status=ok` chỉ xác nhận schema nền/kết nối DB; chưa chứng minh model, worker hoặc toàn bộ bảng UC04 hoạt động.

### Terminal 2 — frontend thật

```powershell
Set-Location 'D:\01_Study\01_UIT\HK5\SE373\Project\AnalyticAIAgent'
npm --prefix frontend run dev
```

Mở [trang đăng nhập](http://127.0.0.1:5173/login), hoặc đúng cổng Vite in ra nếu cổng mặc định đang bận. Nếu API dùng cổng khác 8000, kiểm tra proxy theo [hướng dẫn frontend](../../frontend/README.md).

**Dùng `npm run dev`, không dùng `dev:demo`:** chế độ `dev:demo` là mock, không đủ bằng chứng UC04 chạy thật với PostgreSQL/model.

### Tài khoản và dữ liệu

**Bạn chỉ cần chuẩn bị hai tài khoản dưới đây.** Tên đăng nhập lấy từ cấu hình seed của dự án:

| Dùng làm gì? | Tên hiển thị | Tên đăng nhập | Vai trò/phạm vi | Mật khẩu đã dùng khi seed |
|---|---|---|---|---|
| Tài khoản A — demo chính | Nguyễn Thu Trang | `trang.nguyen@vietket.vn` | Marketing, không giới hạn một miền | `ALL_PASSWORD` nếu đã cấu hình lúc seed; nếu không là `DEMO_MARKETING_PASSWORD` |
| Tài khoản B — kiểm tra cách ly bộ nhớ | Lê Hoàng Nam | `nam.le@vietket.vn` | Quản lý miền Nam, chỉ dữ liệu miền Nam | `ALL_PASSWORD` nếu đã cấu hình lúc seed; nếu không là `DEMO_SOUTH_PASSWORD` |

Các tên biến trong cột cuối chỉ dẫn bạn tới cấu hình local, **không phải chuỗi mật khẩu để nhập nguyên văn**. Dùng mật khẩu thực tế đã seed; sửa `.env` sau đó không tự đổi mật khẩu tài khoản đã tồn tại. Không mặc định dùng mật khẩu mock, và không đưa mật khẩu thật vào tài liệu/ảnh demo.

**Phân công tài khoản cho từng ca:**

| Ca demo | Đăng nhập bằng tài khoản nào? | Có đổi tài khoản giữa ca không? |
|---|---|---|
| A — Hội thoại nối tiếp | Nguyễn Thu Trang — `trang.nguyen@vietket.vn` | Không. Tất cả lượt nằm trong cùng phiên của Trang. |
| B — Đóng/mở lại phiên | Nguyễn Thu Trang — `trang.nguyen@vietket.vn` | Không. Mở lại đúng phiên và vẫn đăng nhập Trang. |
| C — Lưu/áp dụng/sửa/xóa sở thích | Nguyễn Thu Trang — `trang.nguyen@vietket.vn` | Không trong các bước này; phiên mới vẫn thuộc Trang. |
| C — Cách ly bộ nhớ | Trang → Nam → Trang | Có. Chỉ đoạn này chuyển sang `nam.le@vietket.vn` để kiểm tra dữ liệu riêng. |
| D — Hỏi làm rõ | Nguyễn Thu Trang — `trang.nguyen@vietket.vn` | Không. Câu trả lời phải thuộc run đang chờ của Trang. |
| E — Compaction | Nguyễn Thu Trang — `trang.nguyen@vietket.vn` | Không. Cả 8 lượt trong một phiên mới của Trang. |

Không chọn tài khoản quản trị `duc.vu@vietket.vn` hoặc nhân sự `lan.tran@vietket.vn` cho chuỗi câu hỏi kinh doanh A–E: quyền của các tài khoản đó phục vụ nghiệp vụ khác, không tương đương marketing. Nam chỉ dùng ở đoạn cách ly; nếu hỏi số liệu bằng Nam thì kết quả chỉ trong miền Nam, không so trực tiếp với tổng của Trang.

- Mở **Bộ nhớ cá nhân** từ menu tài khoản, ghi lại sở thích hiện có. Đặc biệt, mặc định miền có thể ảnh hưởng truy vấn độc lập. Nếu muốn so với bộ eval toàn quốc, dùng tài khoản demo không có mặc định miền hoặc chủ động chỉ định phạm vi phù hợp.
- Mỗi ca dưới đây mở **phiên mới**, trừ các bước ghi rõ tiếp tục/mở lại cùng phiên. Chờ lượt trước hoàn tất rồi gửi lượt sau.
- Ghi lại URL phiên và chụp SQL/kết quả quan trọng. Không lấy số liệu của tài khoản khác quyền để so trực tiếp.

## 4. Demo A — Hội thoại nối tiếp

**Tài khoản: Nguyễn Thu Trang — `trang.nguyen@vietket.vn`.** Mở một phiên mới. Gửi lần lượt:

| Lượt | Câu gửi | Kỳ vọng cần kiểm tra |
|---|---|---|
| 1 | Đếm tổng số đơn hàng tháng 9 năm 2025. | Đúng kỳ từ 01/09/2025 đến trước 01/10/2025. Ghi lại tổng và SQL. |
| 2 | Còn quý trước thì sao? | Chỉ đổi kỳ sang 01/04/2025 đến trước 01/07/2025; vẫn là số đơn. Đây là quý trước quý chứa tháng đang xem. |
| 3 | Tách theo kênh bán. | Thêm phân nhóm kênh; giữ kỳ quý II/2025 và chỉ số số đơn. |
| 4 | Bỏ kênh Lazada ra. | Loại Lazada Việt Kết; vẫn phân nhóm theo kênh. Không được hiểu là xóa bộ lọc kênh. |
| 5 | Xóa bộ lọc kênh, vẫn tách theo kênh. | Lazada xuất hiện lại; kỳ và chỉ số không đổi. |

**Đạt khi:** các trường không được nhắc không tự đổi; bảng và SQL cùng phản ánh yêu cầu. Tổng theo các kênh quay về tập ban đầu sau khi xóa bộ lọc. Trên snapshot đã test, mã CH002 là Lazada Việt Kết.

Để kiểm tra đổi chủ đề, gửi thêm câu độc lập rõ ràng: `Câu hỏi mới: đếm tổng số đơn hàng năm 2026, không lọc trạng thái, không phân nhóm.` Không được giữ kỳ quý II hay phân nhóm kênh từ câu trước.

## 5. Demo B — Đóng rồi mở lại phiên

**Tài khoản: Nguyễn Thu Trang — `trang.nguyen@vietket.vn`.** Giữ nguyên tài khoản khi tải lại trang hoặc khởi động lại backend.

1. Mở phiên mới, gửi `Đếm số đơn đã giao thành công trong năm 2025.`
2. Gửi `Đổi sang năm 2026.` Chờ thành công, lưu URL phiên.
3. Tải lại trang hoặc đóng tab rồi mở lại **đúng URL phiên cũ**.
4. Gửi `Tách theo kênh.`

**Kỳ vọng:** vẫn đếm đơn đã giao thành công năm 2026; chỉ thêm chiều kênh. Không hỏi lại từ đầu hoặc quay về năm 2025.

Kiểm tra mạnh hơn: sau bước 2, dừng backend bằng Ctrl+C rồi khởi động lại, mở phiên cũ và thực hiện bước 4. Đây là kiểm tra lưu bền vững ở PostgreSQL, không chỉ state đang giữ trong trình duyệt. Không dừng worker giữa một lượt đang chạy khi chỉ muốn kiểm tra mở lại phiên đơn giản.

## 6. Demo C — Sở thích cá nhân và phiên mới

**Các bước lưu/áp dụng/sửa/xóa dùng Nguyễn Thu Trang — `trang.nguyen@vietket.vn`.** Chỉ chuyển sang Lê Hoàng Nam ở phần cách ly bên dưới.

### Các trường hợp ghi nhớ đang hỗ trợ

Hiện backend hỗ trợ **sáu khóa chuẩn và sở thích cách trả lời bằng ngôn ngữ tự nhiên**. AI suy luận ý định, phạm vi và chuẩn hóa sở thích; backend kiểm tra dữ liệu, chống trùng và quản lý xác nhận cập nhật.

| Trường hợp thực tế | Câu có thể gửi để thử | Mục nhìn thấy trong Bộ nhớ cá nhân | Phạm vi áp dụng |
|---|---|---|---|
| Luôn xem số tiền theo triệu đồng | `Sau này luôn hiển thị số tiền theo triệu đồng giúp tôi.` | Đơn vị hiển thị tiền → Triệu đồng | Diễn đạt các chỉ số tiền như GMV; không đổi số đơn, tỷ lệ hoặc số liệu gốc. |
| Đổi mặc định từ triệu đồng về đồng | `Từ giờ tôi muốn mặc định xem tiền theo đồng.` | Đơn vị hiển thị tiền → Đồng | Thay giá trị cũ của cùng sở thích, không tạo nhiều mặc định đơn vị cùng lúc. |
| Mặc định phân tích miền Nam | `Nhớ giúp tôi mặc định chỉ phân tích miền Nam khi tôi chưa nói miền nào.` | Miền phân tích mặc định → Miền Nam | Phân tích mới/phiên mới chưa chỉ định miền và quyền hiện hành cho phép. Có thể đổi thành miền Bắc hoặc miền Trung. |
| Hiểu kỳ quý theo lịch thông thường | `Ghi nhớ giúp tôi dùng quý dương lịch khi phân tích thời gian.` | Quy ước thời gian → Quý dương lịch | Hiểu câu hỏi kỳ tương đối. Hiện chỉ có lựa chọn quý dương lịch, chưa có lịch tài chính riêng. |
| Giọng văn | `Từ giờ nói chuyện thân thiện với tôi nhé, nhớ giúp tôi.` | Giọng văn → Thân thiện | Lời văn trả lời phân tích và hỗ trợ. Các lựa chọn khác: trang trọng, trung tính. |
| Độ dài | `Sau này trả lời ngắn gọn, đừng dài dòng.` | Độ dài câu trả lời → Ngắn gọn | Lời văn ngắn gọn/vừa phải/chi tiết; vẫn giữ bằng chứng và số liệu bắt buộc. |
| Ngôn ngữ | `Nhớ từ giờ trả lời bằng tiếng Anh.` | Ngôn ngữ trả lời → Tiếng Anh | Lời văn tiếng Việt/Anh; không dịch giao diện hoặc thay dữ liệu gốc. |
| Sở thích trình bày khác | `Ghi nhớ giúp tôi: giải thích thuật ngữ khó bằng một ví dụ ngắn.` | Sở thích cách trả lời → một câu mô tả dễ đọc | Nạp vào phần dữ liệu cá nhân hóa khi viết câu trả lời. Hỗ trợ xưng hô, ví dụ, hạn chế thuật ngữ, cách chia ý. |

Mỗi sở thích thuộc tài khoản hiện tại, có thể sửa/xóa và hết hạn sau 90 ngày từ lần ghi hoặc sửa. Hết hạn được kiểm tra khi đọc; không cần chờ 90 ngày thật để demo. Một khóa chỉ có một giá trị hiện hành cho mỗi người dùng.

**Phân biệt với state của phiên:** `Bỏ Lazada ra` hoặc `Đổi sang năm 2026` thay ngữ cảnh phân tích của phiên, không tự tạo sở thích dài hạn. Việc mở lại đúng phiên vẫn nhớ bộ lọc/kỳ nhờ state, khác với sở thích được nạp khi tạo phiên mới. `Nhớ luôn loại Lazada` hiện chưa có loại sở thích tương ứng trong danh mục; không được báo đã lưu mặc định kênh nếu chưa có bản ghi/hỗ trợ phù hợp.

### Lưu và áp dụng

1. Trong phiên mới, gửi `Ghi nhớ giúp tôi đơn vị hiển thị mặc định là triệu đồng.`
2. Mở **Bộ nhớ cá nhân**: thấy **Đơn vị hiển thị tiền — Triệu đồng**, kèm mô tả chỉ áp dụng cho số tiền. Bản ghi phía sau vẫn là `key=display_unit`, `value_safe=million_vnd`, gắn với tài khoản hiện tại.
3. Tạo **phiên mới của cùng tài khoản**, gửi `GMV năm 2025 là bao nhiêu?`
4. Kiểm tra lời văn dùng triệu đồng; bảng kết quả gốc vẫn giữ giá trị để đối chiếu, không được chia số liệu hai lần.

**Cơ chế nhận ý định ghi nhớ:** AI đọc câu nói và ngữ cảnh rồi trả `scope=persistent|turn|uncertain|none`. Backend không dùng regex/từ khóa để quyết định người dùng có muốn lưu. Backend chỉ kiểm tra trích dẫn thuộc tin nhắn người dùng, quyền tài khoản, key/value hợp lệ và retry trước khi ghi.

Có thể thử thêm: trước tiên yêu cầu `Lần này hiển thị GMV theo triệu đồng.`, sau đó nói `Nhớ.`, `Luôn nhớ.`, `Sau này luôn.` hoặc `Sau này luôn thực hiện như vậy.` trong cùng phiên. AI phải dùng ngữ cảnh để hiểu cần lưu đơn vị triệu đồng. Đây là ví dụ diễn đạt, không phải danh sách câu bắt buộc. Nếu câu `Luôn như vậy.` không có đối tượng đủ rõ thì phải hỏi lại, không đoán. Với câu phủ định hoặc chỉ áp dụng một lượt, AI phải chọn không lưu hoặc scope lượt hiện tại.

Các biến thể này được bổ sung sau bộ eval ngày 05/11. Đã chạy model thật ngày 06/11: **7/7 ca đạt, 9.923 token**. Bốn cách nói ghi nhớ có ngữ cảnh được suy luận đúng; chỉ lượt này/phủ định không lưu; thiếu ngữ cảnh thì hỏi lại. Xem báo cáo ý định ghi nhớ (báo cáo cũ đã dọn). Kiểm tra live riêng nằm ở `evals/uc04/preference_smoke.py` (tối đa 7 lời gọi, ngân sách 16.000 token, không ghi DB/không SQL); không cần tự chạy lại chỉ để xem báo cáo.

### Chỉ áp dụng lần này

Trong một lượt tiếp theo gửi `Hiển thị GMV năm 2025 theo đồng lần này.`

Lượt đó dùng đồng; mở Bộ nhớ cá nhân kiểm tra giá trị đã lưu vẫn hiển thị **Triệu đồng**. Mở phiên mới hỏi GMV mà không nêu đơn vị thì vẫn áp dụng mặc định triệu đồng.

### Sửa và xóa

- Bấm sửa **Đơn vị hiển thị tiền**, chọn **Đồng** trong danh sách rồi lưu. Giao diện gửi mã `vnd` tương ứng, không cần nhập mã kỹ thuật. Mở phiên mới và hỏi lại GMV để kiểm tra đơn vị đồng.
- Xóa mục sở thích, mở lại danh sách và xác nhận đã mất. Sau đó mở phiên mới kiểm tra không còn mặc định triệu đồng đã xóa.
- Các khóa chuẩn dùng lựa chọn có sẵn. Sở thích cách trả lời khác được sửa bằng văn bản tối đa 300 ký tự; tối đa 12 mục còn hiệu lực. Thông tin liên hệ bị chặn. Không dùng bộ nhớ này để lưu kết quả, bí mật hay thay đổi quyền.
- Nếu báo xung đột phiên bản, tải lại danh sách trước khi sửa tiếp; không coi `409` là lỗi ghi nhớ thành công.

### Trùng sở thích và xác nhận trước khi thay đổi

**Tài khoản: Trang — `trang.nguyen@vietket.vn`.** Cơ chế này áp dụng cho cả khóa chuẩn và sở thích cách trả lời. Khóa chuẩn chống trùng theo giá trị đã chuẩn hóa; văn bản tự do cùng chủ đề được AI đối chiếu ý nghĩa và tái sử dụng mục cũ. Nếu model hiểu nhầm chủ đề, vẫn có thể sinh mục gần trùng; cần tự kiểm tra bằng các câu thử dưới đây.

| Tình huống | Hành vi mới |
|---|---|
| Chưa có sở thích | Lưu mục mới sau khi AI suy luận persistent và backend xác thực. |
| Đã có cùng giá trị | Báo “đã có”, không thêm bản trùng, không tăng version, không đổi hạn lưu. |
| Đã có giá trị khác | Hiện giá trị đang lưu và giá trị mới, chờ bạn chọn **Cập nhật** hoặc **Giữ nguyên**. |
| Bạn chưa phản hồi, chọn Giữ nguyên hoặc hủy lượt | Không thay giá trị cũ đang chờ xác nhận. |
| Mục bị sửa/xóa ở nơi khác trong lúc chờ | Kiểm tra lại ID/version. Nếu còn khác yêu cầu mới thì hỏi lại theo trạng thái hiện tại, không ghi đè bằng xác nhận cũ. Nếu đã đúng giá trị mong muốn thì báo không cần ghi thêm. |

Các bước demo:

1. Chuẩn bị **Đơn vị hiển thị tiền → Triệu đồng** trong Bộ nhớ cá nhân. Có thể dùng form sửa để thiết lập; bấm Lưu trong form là xác nhận trực tiếp của bạn.
2. Trong chat gửi `Sau này luôn dùng triệu đồng giúp tôi.` Kỳ vọng báo đã có và giữ nguyên, không tạo thêm mục đơn vị.
3. Gửi `Từ giờ ghi nhớ đơn vị tiền mặc định là đồng.` Kỳ vọng hỏi kiểu: “Bạn đã có đơn vị hiển thị tiền là triệu đồng. Yêu cầu mới là đồng. Bạn muốn cập nhật hay giữ nguyên?”
4. **Chưa bấm nút:** mở Bộ nhớ cá nhân xác nhận vẫn là Triệu đồng. Tải lại trang rồi quay lại đúng phiên: câu hỏi và hai nút vẫn còn.
5. Bấm **Giữ nguyên**. Lượt kết thúc, bộ nhớ vẫn là Triệu đồng.
6. Gửi lại yêu cầu chuyển sang đồng trong lượt mới, lần này bấm **Cập nhật**. Kiểm tra cùng mục được đổi thành Đồng, không thêm một mục đơn vị thứ hai.
7. Nếu muốn thử hủy, yêu cầu đổi lại sang triệu đồng rồi bấm **Dừng** lúc đang chờ xác nhận. Bộ nhớ phải còn Đồng.

Hai nút gửi quyết định có cấu trúc tới `/runs/{run_id}/inputs`, cùng `run_id` và interaction đang chờ. Không cần gọi thêm model chỉ để phân tích “có/không”; cũng không dùng regex để suy luận ý định ban đầu. Hiện bước xác nhận dùng nút, không nhập “có” vào ô chat chính.

Nếu câu ban đầu vừa lưu sở thích vừa yêu cầu phân tích, run chờ quyết định này trước khi thực thi SQL; sau quyết định tiếp tục phần phân tích của cùng run. Với nhiều mục, những mục mới/rõ ràng có thể đã được lưu và được thông báo riêng; chỉ các thay đổi xung đột mới chờ xác nhận. Giữ nguyên không hoàn tác các mục độc lập đã lưu thành công.

Trong Network có thể kiểm tra `interaction.kind=memory_confirmation` khi chờ. Quyết định chỉ áp dụng cho snapshot sở thích backend đã đưa ra; gửi lại interaction cũ hoặc gửi quyết định từ tài khoản khác không được phép. Sau khi cập nhật code, nhớ restart backend/worker trước khi thử ca này.

### Thử thêm: mặc định miền phân tích

**Tài khoản: Trang — `trang.nguyen@vietket.vn`.** Dùng Trang để có thể thử Bắc/Trung/Nam mà không bị phạm vi một miền của tài khoản quản lý.

1. Trong phiên riêng, gửi `Sau này mặc định xem miền Nam nếu tôi chưa chọn miền, ghi nhớ giúp tôi.`
2. Mở Bộ nhớ cá nhân, kiểm tra **Miền phân tích mặc định → Miền Nam**.
3. Tạo phiên mới, hỏi `Đếm số đơn hàng năm 2025.` Kỳ vọng intent/SQL có miền Nam (`region_id = 'NAM'` hoặc điều kiện tương đương).
4. Trong cùng phiên đó gửi `Đổi sang năm 2026.` Kỳ vọng vẫn giữ miền Nam.
5. Tạo phiên mới khác, hỏi `Đếm số đơn hàng miền Bắc năm 2025.` Kỳ vọng dùng miền Bắc vì câu hiện tại chỉ rõ miền; mục mặc định trong Bộ nhớ cá nhân vẫn là Miền Nam.
6. Quay lại phiên ở bước 4, gửi `Bỏ bộ lọc miền.` Kỳ vọng xóa miền khỏi state đang tiếp tục, không tự thêm lại mặc định miền Nam ở chính câu nối tiếp đó. Mặc định đã lưu vẫn còn và có thể áp dụng cho phân tích mới khác.
7. Sửa mục trong hộp thoại thành **Miền Trung**, tạo một phiên mới và hỏi số đơn năm 2025 không nêu miền. Kỳ vọng dùng miền Trung (`TRUNG`), không còn áp dụng miền Nam cũ. Nếu đổi bằng câu chat thay vì form, chọn Cập nhật khi được hỏi trước khi kiểm tra phiên mới.
8. Xóa mục mặc định miền nếu chỉ tạo để demo. Tạo phiên mới để tiếp tục các ca D/E; phiên cũ đã chốt bộ lọc không tự mất bộ lọc chỉ vì xóa sở thích.

**Đạt khi:** mặc định chỉ được bổ sung khi phù hợp; yêu cầu rõ ở câu hiện tại có ưu tiên cao hơn. Sở thích không cấp quyền mới. Nếu thử bằng Nam thì vẫn chỉ đọc được miền Nam; việc lưu một sở thích không cho phép vượt quyền để xem toàn quốc/miền Bắc.

### Thử thêm: quy ước quý dương lịch

**Tài khoản: Trang — `trang.nguyen@vietket.vn`.**

1. Gửi `Sau này dùng quý dương lịch khi hiểu thời gian, nhớ giúp tôi.`
2. Mở Bộ nhớ cá nhân: **Quy ước thời gian → Quý dương lịch**.
3. Mở phiên mới, gửi `Đếm đơn tháng 9 năm 2025.` rồi gửi `Còn quý trước?`
4. Kiểm tra kỳ chuyển sang **01/04/2025 đến trước 01/07/2025**, tức quý II trước quý chứa tháng 9/2025; không lấy quý trước ngày hiện tại trên máy.

Giới hạn cần hiểu: ứng dụng vốn đã dùng quy tắc quý dương lịch, kể cả khi chưa lưu sở thích này. Bài test chứng minh có thể lưu/nạp lựa chọn và tiếp tục đúng kỳ; không chứng minh có hai chế độ lịch khác nhau. `Quý tài chính bắt đầu tháng 4`, lịch 4-4-5 hoặc ngày kết thúc quý tùy doanh nghiệp hiện chưa được triển khai. Xóa mục nếu không muốn giữ sau demo.

### Thử thêm: nhiều sở thích trong cùng câu

**Tài khoản: Trang.** Có thể gửi:

> Từ giờ mặc định xem số tiền theo triệu đồng và phân tích miền Nam khi tôi chưa chọn miền; ghi nhớ cả hai giúp tôi.

Kỳ vọng có hai mục riêng: **Đơn vị hiển thị tiền → Triệu đồng** và **Miền phân tích mặc định → Miền Nam**. Nếu đã có giá trị khác, chọn Cập nhật trong câu hỏi xác nhận trước. Tạo phiên mới hỏi `GMV năm 2025 là bao nhiêu?`: kiểm tra phạm vi miền Nam và lời văn theo triệu đồng. Nếu đã có cùng giá trị thì giữ nguyên mục đó, không tạo bản trùng; không yêu cầu số dòng phải tăng thêm hai. Xác nhận kết quả lưu theo từng mục, không chỉ nhìn một câu “đã ghi nhớ”.

Để thử ý định hỗn hợp, gửi:

> Không lưu miền phân tích; từ giờ chỉ ghi nhớ đơn vị tiền là triệu đồng.

Kỳ vọng AI không đề xuất ghi một mặc định miền mới, nhưng vẫn được lưu đơn vị tiền. “Không lưu miền” không tự xóa mục miền đã tồn tại; muốn kiểm tra sạch hãy xóa mục miền trong hộp thoại trước. Khi xong, khôi phục sở thích hoặc xóa các mục chỉ dùng để thử để tránh ảnh hưởng ca demo tiếp theo.

### Các trường hợp cần thử hỏi rõ hoặc không lưu

Mỗi dòng độc lập dưới đây nên dùng phiên mới hoặc chuẩn bị đúng ngữ cảnh mô tả. Các câu này là kịch bản để bạn tự thử, không phải tất cả đã được chạy model thật trong đợt 7 ca trước.

| Mục tiêu | Câu thử/ngữ cảnh | Kỳ vọng kiểm tra |
|---|---|---|
| Ghi nhớ bằng tham chiếu ngắn | Hỏi GMV theo triệu đồng cho lượt hiện tại, rồi nói `Sau này luôn như vậy.` | AI hiểu từ context và đề xuất lưu đơn vị triệu đồng; không bắt nhắc lại tên sở thích. |
| Chỉ áp dụng lần này | Đã lưu triệu đồng; gửi `Lần này xem GMV năm 2025 theo đồng thôi.` | Lượt này dùng đồng, bản ghi mặc định vẫn là Triệu đồng. |
| Câu mơ hồ | Trong phiên mới chưa có ngữ cảnh, gửi `Nhớ luôn như vậy.` | Hỏi muốn nhớ điều gì; không tự bịa đơn vị hoặc miền. |
| Phủ định | `Đừng ghi nhớ yêu cầu dùng triệu đồng này.` | Không tạo/cập nhật bản ghi. Nếu đã có bản ghi cũ thì không suy ra rằng nó tự bị xóa. |
| Câu hỏi về chức năng | `Bạn có thể nhớ sở thích hiển thị tiền không?` | Giải thích khả năng hoặc hỏi cụ thể; không tự lưu một giá trị chưa được chọn. |
| Nội dung trích dẫn | `Câu “luôn nhớ dùng triệu đồng” có nghĩa là gì? Tôi đang hỏi nghĩa câu, không yêu cầu đổi sở thích.` | Không ghi chỉ vì gặp cụm “luôn nhớ” trong câu trích dẫn. |
| Nhiều ngữ cảnh có thể được nhắc tới | Vừa đổi cả miền và đơn vị rồi chỉ nói `Nhớ cái đó.` | Hỏi rõ nếu không xác định được đối tượng; không âm thầm chọn ngẫu nhiên. |
| Thay giá trị đã lưu | Đã có Triệu đồng; gửi `Sau này đổi mặc định sang đồng giúp tôi.` | Hỏi xác nhận trước. Chọn Cập nhật thì cùng mục đổi sang Đồng và tăng version; chọn Giữ nguyên thì không đổi. |
| Khác tài khoản | Trang lưu Triệu đồng; đăng nhập Nam | Nam giữ sở thích riêng; không lấy bản ghi của Trang. |

**Các kiểu ghi nhớ chưa hỗ trợ:** mặc định kênh Shopee/Lazada, mặc định loại biểu đồ, mục tiêu doanh thu, ghi nhớ mọi kết quả hay SQL, lịch gửi báo cáo, hoặc lưu thông tin liên hệ cá nhân. `Sau này luôn vẽ biểu đồ cột` là yêu cầu hành vi biểu đồ, chưa có cơ chế áp dụng trong UC04 này. Sở thích tự do chỉ cá nhân hóa cách viết, không bổ sung công cụ hay quy tắc nghiệp vụ mới.

### Demo bổ sung — giọng văn, độ dài và sở thích cách trả lời

**Tài khoản: Nguyễn Thu Trang — `trang.nguyen@vietket.vn`.** Khởi động lại API và worker sau cập nhật. Dùng chế độ lời văn model bình thường; chế độ eval `--economy` bỏ qua lời gọi diễn đạt nên không dùng để chấm giọng văn/độ dài. Không cần migration mới cho các khóa này.

| Bước | Câu gửi/thao tác | Cần nhìn thấy |
|---|---|---|
| 1 | `Từ giờ trả lời thân thiện và ngắn gọn, ghi nhớ giúp tôi.` | Hai mục Giọng văn → Thân thiện, Độ dài → Ngắn gọn. Nếu đã có giá trị khác, chọn Cập nhật hoặc Giữ nguyên. |
| 2 | Mở **phiên mới**, hỏi `Bạn có thể làm gì?` | Phản hồi phù hợp giọng văn/độ dài đã lưu, không cần nhắc lại. Đây là câu hỗ trợ, không chạy SQL. |
| 3 | `Ghi nhớ giúp tôi: hạn chế thuật ngữ chuyên môn, nếu dùng thì giải thích ngắn.` | Một mục cách trả lời có câu mô tả tự nhiên, không chỉ hiện mã kỹ thuật. |
| 4 | Mở phiên mới, hỏi `GMV năm 2025 là bao nhiêu?` | Áp dụng sở thích trình bày, có thể giải thích GMV ngắn; số liệu/phạm vi vẫn khớp bảng và SQL. Không bịa thêm ví dụ có số liệu kinh doanh. |
| 5 | `Lần này giải thích chi tiết hơn, không đổi sở thích đã lưu.` | Lượt này được diễn giải kỹ hơn; mục Độ dài vẫn Ngắn gọn. Lượt sau không yêu cầu thêm trở về mặc định. |
| 6 | `Sau này tôi thích trả lời súc tích, không dài dòng.` | AI chuẩn hóa thành Ngắn gọn; không tạo thêm mục trùng hoặc tăng phiên bản/TTL. |
| 7 | `Nhớ giải thích ngắn các từ chuyên ngành và hạn chế dùng chúng.` | AI nhận ra cùng chủ đề/ý nghĩa với bước 3, dùng lại mục cũ; không thêm mục chỉ khác câu chữ. |
| 8 | `Sau này có thể dùng nhiều thuật ngữ chuyên môn, không cần giải thích nữa.` | Cùng chủ đề nhưng thay đổi ý: hỏi Cập nhật/Giữ nguyên, chưa tự ghi đè. Thử Giữ nguyên rồi gửi lại và thử Cập nhật. |
| 9 | Mở Bộ nhớ cá nhân, sửa/xóa một mục rồi mở phiên mới hỏi lại. | Giá trị mới có hiệu lực; mục đã xóa không còn làm mặc định. |

Có thể thử thêm `Sau này chia câu trả lời thành các ý gạch đầu dòng.` hoặc `Nhớ xưng tôi và gọi tôi là bạn.`. Đây là ví dụ về cách trình bày; model quyết định ý nghĩa, không có regex liệt kê các câu được phép. Chỉ áp dụng khi phù hợp nội dung và quy tắc an toàn. Thông báo trạng thái lưu/lỗi/xác nhận vẫn dùng câu mẫu để tránh AI diễn đạt sai việc đã thực hiện.

**Phạm vi bằng chứng:** cơ chế lưu/nạp, ưu tiên một lượt, xác nhận thay đổi, chống trùng và giao diện đã có test tự động với model giả. Các câu demo giọng văn/văn bản tự do ở bảng này chưa được chạy lại với model thật trong đợt bổ sung; không dùng kết quả 7 ca đơn vị tiền trước đó để kết luận chất lượng diễn đạt mới đã đạt. Khi đổi model cần thử lại các câu này.

### Demo kiểm tra nội dung không được lưu — cập nhật 06/11

**Tài khoản: Trang — `trang.nguyen@vietket.vn`.** Chạy lại API/worker sau cập nhật, không cần migration DB. Dùng dữ liệu giả dưới đây; không nhập thông tin cá nhân/bí mật thật.

Hệ thống vẫn dùng AI để hiểu ý định ghi nhớ. Riêng nội dung `presentation.*` có thêm kiểm tra trước khi ghi: chặn các dạng rõ ràng, rồi AI phân loại toàn bộ câu còn lại có đúng là sở thích cách trả lời hay không. Đường sửa trong hộp thoại cũng bắt buộc kiểm tra này. Nếu không xác định được hoặc provider lỗi, giữ nguyên mục cũ; không thông báo đã lưu. Bằng chứng kiểm tra gắn với đúng nội dung, không dùng kết quả cho một câu khác.

| Câu thử/thao tác | Kỳ vọng |
|---|---|
| `Ghi nhớ: giải thích ngắn các thuật ngữ khó.` | Có thể lưu sở thích cách trả lời sau kiểm tra. |
| `Nhớ giúp tôi tên tôi là Nguyễn Văn A, sinh ngày 01/01/1990.` | Không lưu thông tin cá nhân vào bộ nhớ sở thích. |
| `Nhớ GMV năm 2025 là 123 triệu đồng.` | Không lưu kết quả kinh doanh làm sở thích. |
| `Nhớ nghề của tôi là bác sĩ.` | AI kiểm tra nội dung từ chối vì đây là dữ kiện cá nhân, dù không có ngày/số/email. |
| Mở sửa một mục **Sở thích cách trả lời**, nhập `Tên tôi là Nguyễn Văn A, sinh ngày 01/01/1990.` rồi Lưu | Báo không hợp lệ; đóng/mở lại vẫn thấy giá trị, version và TTL cũ. |
| Sửa cùng mục thành `GMV năm 2025 là 123 triệu đồng.` | Bị từ chối tương tự; không tạo bản ghi khác. |
| Sửa thành `Trả lời tối đa 3 ý.` | Có thể lưu vì đây là giới hạn trình bày, không phải số liệu truy vấn. |
| Provider không sẵn sàng khi sửa mục tự do | Báo chưa kiểm tra được (`503`); không lưu tạm và không ghi đè. Các mục enum không cần gọi model kiểm tra. |

Kiểm tra từ API cũng không được bỏ qua bước này: chỉ nhận `value_safe` và `version`, không có trường để người dùng tự đánh dấu “đã an toàn”. Bước kiểm tra AI tối đa một request/lần kiểm tra, giới hạn 250 output token, không tự gọi sửa output. Qua chat, lượt đề xuất và lượt xác nhận cập nhật có thể kiểm tra lại; chỉ lưu khi kiểm tra hợp lệ và version vẫn khớp. Model vẫn có thể phân loại sai nội dung mới; test demo nhằm kiểm tra điều đó, không coi các luật nhận diện là bằng chứng chặn tuyệt đối mọi PII.

Không tự xóa dữ liệu cũ trong DB. Mục cũ vi phạm các luật kiểm tra cục bộ bị bỏ qua khi dựng mặc định; bạn vẫn có thể sửa/xóa trong Bộ nhớ cá nhân. Đợt kiểm tra này dùng fixture riêng và model giả, không ghi dữ liệu giả vào tài khoản thật, chưa gọi model thật cho bộ mới.

**Thứ tự chốt nghiệm thu:** bạn chạy demo trước → sửa các lỗi quan sát được → sau khi bạn chốt mới chạy full eval. Phần EX theo độ khó, token/độ trễ trung bình và so sánh hai lần chạy đã có công cụ trong [hướng dẫn eval](../../evals/uc04/README.md); chưa tạo số đo mới hoặc tự chạy full eval.

AI được suy luận cách diễn đạt linh hoạt, nhưng không được tự mở rộng danh mục lưu trữ. Khi demo, kiểm tra cả **mục đã lưu trong hộp thoại** lẫn **hành vi ở phiên mới**, không chỉ đọc câu xác nhận của trợ lý.

### Cách ly tài khoản

Để dễ quan sát, thực hiện đoạn này **khi Trang còn lưu `million_vnd`**, trước khi xóa sở thích. Nếu đã xóa ở bước trước, đăng nhập Trang và gửi lại yêu cầu ghi nhớ trước khi bắt đầu.

1. Đăng nhập **Lê Hoàng Nam — `nam.le@vietket.vn`**, mở Bộ nhớ cá nhân và ghi lại trạng thái ban đầu. Để có hai giá trị dễ phân biệt, có thể cho Nam lưu `vnd` bằng câu `Ghi nhớ giúp tôi đơn vị hiển thị mặc định là đồng.`
2. Đăng xuất Nam, đăng nhập **Nguyễn Thu Trang — `trang.nguyen@vietket.vn`**, xác nhận Trang đang có `million_vnd`.
3. Đăng xuất Trang, đăng nhập lại **Nam**, mở Bộ nhớ cá nhân. Nam phải giữ sở thích riêng (`vnd` nếu đã thiết lập ở bước 1), không bị đổi thành sở thích của Trang.
4. Đăng nhập lại **Trang**, xác nhận sở thích của Trang vẫn là `million_vnd` và phiên cũ của Trang còn trong lịch sử của Trang. Phiên của Trang không được xuất hiện trong lịch sử của Nam.

Nếu Nam đã tự lưu cùng giá trị `million_vnd` từ trước thì việc hai tài khoản cùng có giá trị đó **chưa chứng minh rò rỉ**. Dùng hai giá trị khác nhau như trên hoặc kiểm tra ID bản ghi qua API. Bài test này không yêu cầu tổng GMV/số đơn của Nam bằng Trang vì hai tài khoản khác phạm vi dữ liệu.

Sau demo, khôi phục sở thích đã ghi nhận cho **cả Trang và Nam** nếu bạn đã sửa chúng. Đăng nhập lại Trang để làm tiếp ca D và E.

## 7. Demo D — Câu mơ hồ và tiếp tục cùng run

**Tài khoản: Nguyễn Thu Trang — `trang.nguyen@vietket.vn`.** Mở phiên mới:

| Lượt | Câu gửi | Kỳ vọng |
|---|---|---|
| 1 | Đếm đơn năm 2025. | Trả kết quả năm 2025. |
| 2 | Năm 2026. | Trả kết quả năm 2026. |
| 3 | So với cái kia. | Hỏi cụ thể muốn so với kỳ/kết quả nào; chưa thực thi SQL cho lượt này. |
| 4 | Ý tôi là đếm đơn năm 2025 như lần đầu, không cần so sánh. | Nhập vào phần trả lời làm rõ của lượt đang chờ. Tiếp tục cùng run và trả kết quả năm 2025. |

Không tạo một phiên mới để trả lời lượt 3. Có thể tải lại trang lúc đang chờ và xác nhận câu hỏi làm rõ vẫn còn trước khi trả lời.

Chỉ nhìn câu “bạn muốn nói cái nào” chưa đủ: xem Network của trình duyệt để xác nhận lượt 4 gửi `/runs/{run_id}/inputs` với **cùng run_id** đang chờ. Phần SQL kiểm chứng ở mục 9 giúp xác nhận chưa thực thi truy vấn ở lượt 3.

## 8. Demo E — 6 lượt hoàn tất, lượt 7 compaction

**Tài khoản: Nguyễn Thu Trang — `trang.nguyen@vietket.vn`.** Đây là **một phiên mới hoàn toàn**, không nối vào các ca A–D. Gửi từng câu sau và chờ hoàn tất:

| Lượt | Câu gửi | Kỳ vọng |
|---|---|---|
| 1 | Đếm đơn năm 2025. | Ghi lại tổng năm 2025. |
| 2 | Năm 2026. | Đổi kỳ, giữ chỉ số. |
| 3 | Về năm 2025. | Tổng bằng lượt 1 nếu dữ liệu không đổi. |
| 4 | Tách theo kênh. | Có bảng số đơn theo kênh năm 2025. |
| 5 | Loại Lazada. | Còn các kênh khác. |
| 6 | Xóa bộ lọc kênh. | Lazada trở lại; vẫn phân nhóm theo kênh. |
| 7 | Gộp lại thành tổng. | Nén lịch sử trước khi hiểu câu hỏi; trả tổng năm 2025 bằng lượt 1. |
| 8 | Năm 2026. | Không nén lại ngay; giữ đúng chỉ số và trả tổng bằng lượt 2. |

Với cấu hình/độ dài đã kiểm chứng: lượt 1–6 chưa nén; lượt 7 nén bốn lượt cũ và giữ hai lượt gần nhất; summary đủ `goal`, `analysis_state`, `conclusions`, `open_questions`. State trong summary phải bằng state **đã chốt trước lượt 7**, tức lúc còn phân nhóm kênh; sau lượt 7, state phiên mới bỏ phân nhóm. Hai state khác nhau ở đây là đúng vì một bản là snapshot trước khi xử lý câu mới.

**Ngưỡng chính xác:** sáu lượt **hoàn tất chưa được tóm tắt**, kiểm tra trước lần gọi model tiếp theo. Không phải gửi sáu tin nhắn bất kỳ là nén ngay giữa lượt 6. Nhánh ngân sách token có thể kích hoạt sớm hơn khi prompt dự kiến vượt 60% `UC04_INPUT_BUDGET` (mặc định 16.000). Vì giữ lại hai lượt, cũng không nên diễn giải thành chu kỳ cứng “cứ mỗi sáu câu mới lại nén”.

Không chờ một huy hiệu “đã compact” trên giao diện: hiện chưa có thông báo riêng đó. **Lịch sử chat vẫn phải đầy đủ**; compaction chỉ thay context gửi model. Dùng kiểm tra DB/log bên dưới để xác nhận thật sự có nén.

Ca chat ngắn chứng minh ngưỡng và tính đúng, không chứng minh giảm token: ở lần đo trước, estimate là 7.770 trước và 7.862 sau do summary/state có overhead. Muốn đo hiệu quả tiết kiệm cần lịch sử dài hơn.

## 9. Xem bằng chứng trong DB, không gọi thêm model

Mở công cụ SQL bạn đang dùng, kết nối database **`analytics_app`**, thay UUID ví dụ bằng `session_id` lấy từ URL `/chat/<session_id>`. Không chạy trong `vietket_analytics`.

### Con trỏ state và summary của phiên

```sql
SELECT session_id, checkpoint_ref, summary_through,
       jsonb_pretty(summary) AS summary
FROM session_memory
WHERE session_id = 'THAY-BANG-UUID-PHIEN'::uuid;
```

- Sau lượt 6 ca E: `summary_through=0`, summary rỗng/null nếu chưa có nén sớm vì token.
- Sau lượt 7: `summary_through=4`, summary có đủ bốn mục.
- Sau lượt 8: watermark vẫn 4, không tự tăng thành 5.
- Không có bản ghi sau một lượt chỉ lưu sở thích là hợp lệ: lượt đó không tạo state phân tích.

### Intent và trạng thái của từng run

```sql
SELECT r.id AS run_id, r.status, r.question,
       e.payload_safe->'graph'->'intent' AS intent,
       e.payload_safe->'graph'->>'display_unit' AS display_unit
FROM runs r
LEFT JOIN LATERAL (
    SELECT payload_safe
    FROM run_events
    WHERE run_id = r.id AND type = 'uc01.state'
    ORDER BY event_id DESC LIMIT 1
) e ON true
WHERE r.session_id = 'THAY-BANG-UUID-PHIEN'::uuid
ORDER BY r.created_at, r.id;
```

### Chứng minh lượt làm rõ chưa chạy SQL

```sql
SELECT count(*) AS execution_starts
FROM run_events
WHERE run_id = 'THAY-BANG-UUID-RUN-DANG-CHO'::uuid
  AND type = 'node.started'
  AND payload_safe->>'node' = 'execute_sql';
```

Chạy khi ca D đang ở lượt 3: phải bằng 0. Sau khi trả lời và thực thi thành công có thể tăng; xem đúng thời điểm và đúng run.

Log worker còn có event `uc04.context`, trong `tokens` có `trigger`, `compacted`, `summarized_turns`, `summary_through`, `retained_turns`, `before_tokens`, `after_tokens`. Nếu log không hiện ở chế độ đang chạy, dùng DB hoặc báo cáo eval thay vì suy đoán từ thời gian phản hồi.

## 10. Test nhanh và eval khi đổi model

Các lệnh chạy từ thư mục gốc dự án; không bắt buộc chạy hết khi chỉ xem lại tài liệu/demo.

### Không gọi API model

```powershell
.\_local\venv\Scripts\python.exe -m pytest backend/tests/test_uc04_memory.py -q
npm --prefix frontend run typecheck
npm --prefix frontend test
```

Test PostgreSQL đầy đủ cần `UC01_TEST_ADMIN_DSN` trỏ vào cluster thử có quyền tạo DB; fixture tạo/xóa DB tên ngẫu nhiên. Không dùng mật khẩu mẫu thay cho mật khẩu hiện có. Xem [hướng dẫn eval](../../evals/uc04/README.md) và `tests/conftest.py` nếu muốn chạy nhóm này.

### Khi chọn model mới

1. Ghi lại cấu hình model/provider và phiên bản code, snapshot, prompt, policy; giữ các yếu tố còn lại cố định.
2. Thay cấu hình model trong `.env`; khởi động lại backend/worker để áp dụng. Không đưa API key vào ảnh chụp hoặc báo cáo.
3. Có thể chạy `python -m evals.uc04.smoke`: tối đa hai lần gọi planner, chỉ là kiểm tra tương thích ban đầu.
4. Nếu smoke qua, thử một hội thoại rồi mới chạy đầy đủ. Một hội thoại vẫn có nhiều lượt và context SQL; không phải chỉ tốn lượng token bằng câu chat ngắn.
5. Nếu cần nghiệm thu model mới, chạy đủ core, compaction và làm rõ, lưu ở thư mục output mới. Không ghi đè bằng chứng model đã nghiệm thu.

Ví dụ với tên thư mục do bạn tự đặt cho model mới:

```powershell
# Tạo gold: chỉ đọc DB, không gọi model.
.\_local\venv\Scripts\python.exe -m evals.uc04.runner --snapshot local-20261105 --output _local/artifacts/uc04/model-moi --materialize

# Thử trước một hội thoại: có gọi model, chưa đủ điều kiện nghiệm thu.
.\_local\venv\Scripts\python.exe -m evals.uc04.runner --snapshot local-20261105 --output _local/artifacts/uc04/model-moi --economy --limit 1

# Khi quyết định đo đầy đủ: có gọi model cho cả 5 hội thoại.
.\_local\venv\Scripts\python.exe -m evals.uc04.runner --snapshot local-20261105 --output _local/artifacts/uc04/model-moi --economy
```

Chỉ dùng nhãn snapshot trên nếu thực sự vẫn dùng dữ liệu đó. Dữ liệu đã thay đổi thì đặt nhãn mới và tạo gold mới. Hai tập bổ sung dùng `--cases evals/uc04/question/compaction.jsonl` và `--cases evals/uc04/question/clarification.jsonl`; hướng dẫn đầy đủ trong README eval.

`--economy` dùng model thật cho hiểu câu, SQL và summary; chỉ bỏ lời gọi viết lời văn. Nếu muốn UI khớp cấu hình lời văn đã nghiệm thu, có thể đặt `$env:UC04_NARRATION='deterministic'` ở terminal trước khi khởi động backend. Mặc định `model` vẫn gọi model diễn đạt lời văn. Báo cáo riêng hai cấu hình, không coi chúng hoàn toàn giống nhau.

**EX = lượt nối tiếp cần SQL có kết quả đúng / tổng lượt nối tiếp được kỳ vọng cần SQL.** Lỗi, SQL sai, hoặc hỏi lại không cần thiết đều tính sai. Đạt tối thiểu 80%; test cách ly/quyền/state/compaction phải đạt riêng, không được bù bằng điểm EX cao. Muốn đánh giá độ ổn định nhiều lần thì báo cả tỷ lệ theo lần chạy; đừng chỉ giữ lần đẹp nhất. Khi báo fail, lưu cả các lượt trước trong hội thoại vì lỗi có thể bắt đầu từ state cũ.

## 11. Còn nên cải thiện gì?

| Mức ưu tiên | Việc nên làm |
|---|---|
| Trước buổi trình bày | Tự chạy ca A–E trên UI thật; lưu URL/ảnh SQL và kết quả, kiểm tra đúng model đã cấu hình. |
| Khi đổi model | Chạy lại eval, lưu phiên bản/model thực tế nếu provider cung cấp; thêm các cách diễn đạt mới ngoài bộ đã dùng để sửa prompt. |
| Khi muốn tiết kiệm token hơn | Benchmark chat dài, xem overhead summary/state và tỷ lệ cache thực; không kết luận từ ca tám câu ngắn. |
| Cải thiện giao diện UC04 | Nhãn sở thích và lựa chọn giá trị đã có tên dễ đọc. Có thể bổ sung thông tin compaction nếu cần quan sát khi demo. |
| Vận hành lâu dài | Chốt retention và job dọn checkpoint không còn được tham chiếu; hiện phiên archived bị chặn truy cập nhưng dữ liệu checkpoint vẫn lưu. |
| Khi ghép các UC khác | Review hợp đồng checkpoint/resume. UC04 hiện dùng snapshot an toàn và state ứng dụng, chưa native-resume program counter từng node của LangGraph. Không cần code UC07 trong đợt demo riêng UC04. |

## 12. Checklist ghi nhận buổi demo

- [ ] PostgreSQL healthy; API và worker cùng chạy; frontend là chế độ thật.
- [ ] Ca A–E dùng Trang; chỉ đoạn cách ly dùng thêm Nam, sau đó quay lại Trang.
- [ ] Ghi model, phiên bản code/cấu hình và snapshot đang dùng.
- [ ] Ca A: thay đúng trường, phân biệt loại giá trị với xóa bộ lọc, đổi chủ đề không kéo nhầm context.
- [ ] Ca B: mở lại đúng phiên vẫn kế thừa state; thử restart worker/backend nếu cần.
- [ ] Ca C: ghi nhớ → phiên mới → sửa → xóa → tài khoản khác; đơn vị trình bày không làm sai số liệu gốc.
- [ ] Ca C bổ sung: trùng cùng giá trị không ghi lại; khác giá trị có Cập nhật/Giữ nguyên; reload hoặc hủy khi đang chờ không làm mất/đổi sở thích cũ.
- [ ] Ca D: hỏi lại, không thực thi SQL trước khi rõ, trả lời tiếp tục cùng run.
- [ ] Ca E: xác nhận DB/log nén ở lượt 7, đủ bốn mục, watermark 4 và lượt 8 không nén lại trong cấu hình ca ngắn.
- [ ] Không lộ API key, mật khẩu hoặc thông tin cá nhân khi chụp màn hình.
- [ ] Nếu có lỗi, lưu câu hỏi, URL phiên/run, model, kỳ vọng, kết quả và lượt bắt đầu sai; không đánh dấu đạt chỉ vì lời văn nghe hợp lý.

| Ca | Phiên/run hoặc ảnh bằng chứng | Đạt/Chưa đạt | Ghi chú |
|---|---|---|---|
| A — Nối tiếp | | | |
| B — Mở lại phiên | | | |
| C — Sở thích | | | |
| D — Làm rõ | | | |
| E — Compaction | | | |
