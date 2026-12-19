# Kế hoạch chỉnh sửa trang Tri thức

Phạm vi thuộc đợt nghiệm thu tích hợp [#44](https://github.com/se373agenticengineering/nhom-24/issues/44), trên nhánh `release/full-integration`. Tài liệu này ghi nhận tình trạng hiện tại, các quyết định đã chốt và các bước kiểm thử dự kiến.

## 1. Căn cứ từ đề tài

- **UC02, mục 3.2:** Hệ thống phải có pipeline nạp, chia đoạn, tạo embedding, lưu vector và truy xuất tri thức. Tiêu chí chấp nhận số 5 yêu cầu sửa định nghĩa một chỉ số, chỉ lập chỉ mục lại tài liệu đã đổi và xác nhận câu trả lời sau đó dùng định nghĩa mới. Đây cũng là một ca eval tối thiểu. Đặc tả không yêu cầu thêm tài liệu qua giao diện.
- **UC11, mục 2.3 và mục 3.2:** Báo cáo truy xuất nhật ký sự kiện kinh doanh. Giải thích gắn với sự kiện phải dẫn đến sự kiện có thật và cùng kỳ báo cáo. Tiêu chí truy xuất là Recall@5 ≥ 0,8 trên ít nhất 10 câu có đáp án. Trang Tri thức sẽ hiển thị nhật ký để tiện đối chiếu khi demo.

Nguồn: [Mô tả đề tài gốc](../Nhom24_de_tai_09_analytics_agent.md).

## 2. Tình trạng trước khi chỉnh sửa

| Hạng mục | Quan sát từ mã nguồn |
| --- | --- |
| Giao diện Tri thức | Có nút **Thêm tài liệu**, nút **Yêu cầu index lại**, thao tác **Xem / Sửa** và bộ lọc **Sự kiện kinh doanh**. |
| Thêm tài liệu | API kiểm tra cú pháp trích dẫn, phát hiện alias trùng trong cùng tài liệu và kiểm tra xung đột theo `source_ref` của tài liệu thêm tay. Tài liệu seed và tài liệu thêm tay có thể có cùng mã trích dẫn dưới hai `source_ref` khác nhau. Chưa có bước rà soát mức phù hợp với nghiệp vụ hoặc mâu thuẫn ngữ nghĩa trên toàn kho. |
| Sửa định nghĩa | API tạo phiên bản mới và đưa job vào hàng đợi. Worker lập chỉ mục phiên bản mới, tái sử dụng vector của các tài liệu khác và kích hoạt phiên bản mới khi xuất bản thành công. Rà soát hiện tại chưa tìm thấy ca nghiệm thu xuyên suốt từ sửa định nghĩa trên hệ thống thật đến câu trả lời dùng bản mới. |
| Sự kiện UC11 | Tab đã có nhưng API danh sách tài liệu loại các nguồn `business_event:`. Lệnh index sự kiện đọc bảng `business_events` và xuất bản vào kho RAG. UC11 đối chiếu kết quả truy xuất với nhật ký nghiệp vụ theo kỳ và phạm vi báo cáo. |
| Embedding khi nạp KB | Lệnh nạp tài liệu và lệnh index sự kiện gọi chung `SemanticLayer.ingest`. Hàm này gọi embedding trước khi kiểm tra hash của tài liệu đang dùng, nên chạy lại cùng nguồn vẫn gọi provider cho nội dung không đổi. Chưa có gói embedding seed để dựng kho tri thức trên DB mới. |

## 3. Quyết định đã chốt

### Bỏ nút “Thêm tài liệu” khỏi giao diện

Bỏ nút và form **Thêm tài liệu** trong bản nghiệm thu. UC02 yêu cầu có đường nạp tri thức và có ca sửa định nghĩa, còn thêm tài liệu qua giao diện là tính năng bổ sung. Mở luồng này cho người dùng sẽ cần kiểm tra nội dung ngoài phạm vi, trùng mã và mâu thuẫn giữa các định nghĩa trước khi xuất bản. Nhóm giữ API tạo tài liệu và lệnh nạp KB hiện tại để bảo toàn đường tích hợp. Tài liệu mới được rà soát qua PR trước khi nạp.

### Giữ thao tác sửa dành cho người có quyền

- **Bảng dữ liệu** và **Cột dữ liệu** chỉ tra cứu nội dung, lịch sử và so sánh phiên bản. Cập nhật mô tả ở nguồn schema rồi nạp lại. Với tài liệu cho phép sửa, hiển thị nội dung thay đổi trước khi xác nhận lưu, giữ mã trích dẫn và đối chiếu phiên bản mới nhất ở backend để tránh ghi đè từ bản cũ.
- Dùng một thao tác **Lưu và lập chỉ mục**. Hiện rõ bản đang dùng, bản đang chờ xử lý và trạng thái lỗi. Chỉ chuyển bản đang dùng sau khi job thành công.
- Bỏ nút **Yêu cầu index lại** ở đầu trang. Khi một job lỗi, hiện **Thử lại lập chỉ mục** ở tài liệu tương ứng. Dùng lại phiên bản đang lỗi và tránh tạo job trùng khi gửi lại yêu cầu. Giữ API lập chỉ mục hiện tại cho vận hành.

### Hiển thị sự kiện UC11 ở chế độ xem

Dùng tab **Sự kiện kinh doanh** để hiển thị tên, ngày, vùng, loại sự kiện và trạng thái lập chỉ mục. Lấy nội dung từ nhật ký `business_events` và đối chiếu với release đang dùng để hiển thị trạng thái index. Chỉ cấp quyền xem theo quyền truy cập phù hợp. Giữ cơ chế báo cáo hiện tại để lọc theo kỳ, phạm vi và đối chiếu `event_refs` với nhật ký.

### Thêm bước tái sử dụng embedding khi nạp KB

- **DB đã có KB:** Giữ lệnh nạp hiện tại. Kiểm tra hash và chỉ mục của tài liệu trước khi gọi provider. Tái sử dụng vector tương thích cho nội dung không đổi, đồng thời giữ cơ chế đồng bộ nguồn và xuất bản release.
- **DB mới:** Hỗ trợ gói embedding seed dựng sẵn từ dữ liệu mẫu của dự án. Chỉ dùng vector khi khớp provider/model, số chiều và hash của đầu vào embedding sau khi chuẩn hóa. Nội dung thiếu vector hoặc đã đổi được tạo embedding bằng cấu hình hiện tại.
- **Khi sử dụng:** Thao tác trên UI và lệnh nạp thông thường giữ nguyên. Gói seed giúp giảm lượt gọi embedding khi dựng KB. Truy xuất ngữ nghĩa vẫn cần embedding cho câu hỏi.

## 4. Thứ tự triển khai và nghiệm thu

| Thứ tự | Việc cần làm | Bằng chứng nghiệm thu |
| --- | --- | --- |
| 1 | Kiểm chứng luồng sửa định nghĩa UC02 trên môi trường demo hoặc test. | Hỏi định nghĩa cũ, sửa một chỉ số, chờ job thành công rồi hỏi lại trong phiên mới. Câu trả lời dùng định nghĩa mới, mã trích dẫn vẫn hợp lệ và chỉ tài liệu đã sửa được lập chỉ mục lại. Giả lập job lỗi để xác nhận bản cũ vẫn được dùng và có thể thử lại. |
| 2 | Dọn giao diện Tri thức và nối tab sự kiện UC11. | Giao diện còn thao tác xem/sửa và hiển thị rõ trạng thái phiên bản. Tab hiển thị sự kiện cùng trạng thái index. Chạy một báo cáo có sự kiện, đối chiếu `event_refs` với sự kiện cùng kỳ và phạm vi trong nhật ký. Chạy thêm ca thiếu sự kiện liên quan để xác nhận báo cáo ghi “chưa rõ nguyên nhân”. |
| 3 | Thêm lớp tái sử dụng embedding và cập nhật hướng dẫn chạy. | Chạy lại cùng bộ seed và xác nhận không gọi provider cho nội dung không đổi. Dựng DB mới từ gói seed tương thích. Sau đó đổi một tài liệu và xác nhận chỉ nội dung thay đổi cần vector mới. Ghi cách dùng gói seed và cách nạp thông thường vào README. |

Demo trang Tri thức tập trung vào hai thao tác. Với UC02, sửa định nghĩa rồi hỏi lại. Với UC11, mở nhật ký để đối chiếu sự kiện được trích trong báo cáo. Ghi kết quả ca sửa định nghĩa vào bộ nghiệm thu UC02.

## 5. Mã nguồn liên quan

- [Trang Tri thức](../../../frontend/src/features/knowledge/KnowledgePage.tsx) và [API tài liệu](../../../backend/src/analytics_backend/api/routes/knowledge.py)
- [Worker lập chỉ mục](../../../backend/src/analytics_backend/retrieval/index_worker.py) và [pipeline nạp, truy xuất tri thức](../../../backend/src/analytics_backend/retrieval/semantic_layer.py)
- [Nguồn và kiểm tra sự kiện trong báo cáo](../../../backend/src/analytics_backend/agents/business_report/events.py) và [lệnh lập chỉ mục sự kiện](../../../evals/uc11/index_events.py)

## 6. Kiểm tra sau khi triển khai

- Giao diện đã bỏ thao tác thêm tài liệu và lập chỉ mục lại toàn kho. Luồng sửa có bước xem lại thay đổi, phân biệt bản đang dùng với bản mới nhất và hỗ trợ thử lại từng tài liệu.
- Tab sự kiện đọc nhật ký nghiệp vụ qua API riêng và hiển thị trạng thái đồng bộ với release RAG đang dùng.
- Hai gói vector đã có trong [data/kb_embedding](../../../data/kb_embedding/README.md). Ca sửa định nghĩa rồi hỏi lại và ca tạo báo cáo có sự kiện đã được chạy thử với backend thật. [Kết quả chạy thử](../../guide/DEMO_FULL_INTEGRATION.md#kết-quả-chạy-thử-ngày-03122026)

## 7. Rà soát tiếp theo về danh mục và lịch sử phiên bản

### Hiện trạng trước đợt cập nhật

- **Trước đợt triển khai này**, **Xem / Sửa** mở bản mới nhất và hiện số phiên bản đang dùng. DB giữ bản cũ nhưng chưa có giao diện lịch sử. Tiêu chí gốc UC02 yêu cầu sửa định nghĩa, chỉ lập chỉ mục lại tài liệu đã đổi và hỏi lại thấy nội dung mới. Xem lịch sử, so sánh và **Dùng lại phiên bản** là phần mở rộng quản trị trong kế hoạch này. [Đề xuất lịch sử](KNOWLEDGE_VERSION_HISTORY_PROPOSAL.md) · [API danh sách](../../../backend/src/analytics_backend/api/routes/knowledge.py#L81) · [Kịch bản demo](../../guide/DEMO_FULL_INTEGRATION.md#đoạn-bổ-sung--dùng-lại-phiên-bản-đã-công-bố)
- **Số 5 là số tài liệu tri thức.** Đối chiếu PostgreSQL local cho thấy có **3 định nghĩa chỉ số**, **2 quy tắc join** và **3 sự kiện kinh doanh**. `/knowledge/documents` loại các nguồn nhật ký `business_event:`. Tab Sự kiện đọc `/knowledge/events` từ bảng nghiệp vụ và đối chiếu tình trạng lập chỉ mục trong RAG. Việc đặt Sự kiện cạnh các bộ lọc loại khiến *Tất cả tài liệu (5)* dễ bị hiểu là đếm toàn bộ trang. [API Tri thức và Sự kiện](../../../backend/src/analytics_backend/api/routes/knowledge.py) · [Bộ lọc giao diện](../../../frontend/src/features/knowledge/KnowledgePage.tsx#L180)
- **Các mục trống là loại dữ liệu được hỗ trợ nhưng chưa có bản ghi tương ứng trên DB demo.** Giao diện hiện vẽ chip từ danh sách loại khai báo sẵn. Lệnh nạp với `--include-db-schema` hiện tạo tài liệu loại `column`, trong đó có đính kèm mô tả bảng. Muốn có tài liệu loại `table`, cần bổ sung nguồn riêng hoặc mở rộng bộ sinh schema. [Bộ sinh tri thức từ PostgreSQL](../../../backend/src/analytics_backend/retrieval/knowledge_sources.py#L131) · [Lệnh nạp](../../../backend/src/analytics_backend/retrieval/knowledge_index.py)

### Phương án giao diện đề xuất

Đặt hai tab cấp chính **Tài liệu tri thức** và **Sự kiện kinh doanh**. Trong **Tài liệu tri thức**, dùng **Tất cả (5)**, **Định nghĩa chỉ số (3)**, **Quy tắc join (2)** cho snapshot hiện tại. Sau khi nạp thêm dữ liệu, các chip có nội dung sẽ xuất hiện theo số đếm thực tế. Tính chip từ danh sách tài liệu trong phạm vi của người dùng trước khi áp từ khóa tìm kiếm để chip còn ở đúng vị trí khi tìm ra 0 kết quả. Khi chưa tải xong, dùng dấu `—` hoặc bỏ số đếm tạm thời.

Ở đầu trang, hiển thị **Tổng mục trong kho**, với chú thích **5 tài liệu · 3 sự kiện** trên snapshot trước khi bổ sung dữ liệu. Nhật ký sự kiện thuộc kho tri thức theo mục 2.3, nên sự kiện được cộng vào tổng này, mỗi sự kiện tính một lần từ API nhật ký. Phiên bản cũ, chunk và embedding của cùng một tài liệu không làm tăng số mục. Hai tab vẫn nên có số đếm riêng để giải thích tổng. Thống kê **Đã đồng bộ** và **Cần đồng bộ** của tài liệu nằm trong tab Tài liệu. Tab Sự kiện hiển thị trạng thái lập chỉ mục của sự kiện. Chờ cả hai nguồn tải thành công trước khi hiển thị tổng, hoặc hiện rõ nguồn nào chưa tải được.

### Chọn nội dung cần bổ sung và mục nên ẩn

Mục 2.3 của đặc tả gốc yêu cầu kho tri thức có định nghĩa của **ít nhất 10 chỉ số nghiệp vụ phân biệt**. Mỗi chỉ số có tên, tên gọi khác, công thức nghiệp vụ, SQL mẫu và lưu ý. Đếm theo chỉ số, kể cả khi nhiều định nghĩa nằm chung một tài liệu. Đặc tả để nhóm quyết định cách đóng gói tài liệu và cách hiển thị số dòng trên web. Từ điển bảng/cột, quy tắc join và ví dụ hỏi–SQL là các nhóm nội dung riêng. Với loại đang trống, ẩn chip trên giao diện cho đến khi nội dung được duyệt và nạp. [Yêu cầu kho tri thức của đề tài](../Nhom24_de_tai_09_analytics_agent.md#23-kho-tri-thức-semantic-layer-cho-rag)

| Mục | Đề xuất | Ví dụ nội dung đầu tiên |
| --- | --- | --- |
| **Định nghĩa chỉ số** | Ưu tiên đạt tối thiểu 10 chỉ số nghiệp vụ có định nghĩa đã rà soát. So lại seed với bản đang công bố trước khi nạp. | GMV, giá trị giao dịch thuần, khách hàng hoạt động, tỷ lệ hủy, AOV, tỷ lệ hoàn, giao trễ hoặc khách quay lại nếu dữ liệu và công thức đã được xác minh. Mỗi mục có alias, công thức, kỳ, trạng thái đơn và SQL mẫu. |
| **Quy tắc join** | Giữ hai quy tắc hiện có. Bổ sung khi có bẫy nghiệp vụ cần hướng dẫn. | Join đơn hàng với dòng hàng và thanh toán, cách tránh cộng trùng tiền hay đếm trùng đơn. |
| **Bảng dữ liệu** | Bổ sung mô tả cho các bảng dùng nhiều trước, rồi mở rộng theo yêu cầu từ điển. | `orders`, `order_items`, `payments`, `channels`, `business_events`. Ghi vai trò của bảng, ý nghĩa một dòng, khóa, quan hệ và hạn chế. |
| **Cột dữ liệu** | Dùng metadata PostgreSQL làm bản nháp, sau đó rà mô tả nghiệp vụ và nhãn nhạy cảm. Quản trị viên có thể duyệt theo nhóm bảng nếu số lượng cột nhiều. | Trạng thái đơn, thời điểm mua, tiền dòng hàng, tiền hoàn, vùng và mã kênh. Ví dụ giá trị chỉ dùng miền giá trị công khai hoặc dữ liệu giả. |
| **Ví dụ truy vấn** | Thêm một nhóm nhỏ ví dụ đã đọc và kiểm tra, dành cho truy xuất nghiệp vụ. | Tính GMV theo tháng hoặc đối chiếu hoàn tiền. Dùng tình huống minh họa riêng với bộ câu hỏi chấm và kiểm tra SQL theo phạm vi truy cập. |
| **Tài liệu khác** | Ẩn khi chưa có tài liệu nội bộ đã được duyệt và thực sự cần truy xuất. | Quy ước dữ liệu hoặc hướng dẫn nghiệp vụ có mã nguồn rõ ràng. |
| **Sự kiện kinh doanh** | Giữ tab tra cứu riêng và dùng dữ liệu đã nạp từ `business_events`. | Dịp khuyến mãi, sự cố giao vận, ngày lễ và tình trạng chỉ mục để đối chiếu nguồn trong báo cáo. |

### Nội dung cụ thể cần bổ sung để khớp mục 2.3

**Chỉ số.** DB demo hiện hiển thị ba định nghĩa là GMV, giá trị giao dịch thuần và khách hàng hoạt động. Seed còn có **tỷ lệ hủy đơn** (`METRIC_CANCEL_RATE`). Kiểm tra vì sao mục đó chưa xuất hiện, rồi đưa bản đã duyệt vào release demo. Rà lại ba định nghĩa đang dùng và tỷ lệ hủy theo đủ trường yêu cầu, gồm cả SQL mẫu và lưu ý. Sau đó bổ sung sáu chỉ số dưới đây để đạt mốc 10. Tử số, mẫu số và cách xử lý dữ liệu thiếu cần được duyệt trước khi xuất bản, nhất là với tỷ lệ hoàn và tỷ lệ khách quay lại. [Seed tri thức](../../../data/semantic/knowledge.jsonl) · [Quy tắc nghiệp vụ hiện có](../../../skills/text-to-sql/SKILL.md) · [Schema nghiệp vụ](../../../data/sql/vietket_analytics.sql)

| Chỉ số đề xuất | Dữ liệu và công thức dự kiến | Điểm cần kiểm tra |
| --- | --- | --- |
| **Giá trị đơn hàng trung bình (AOV)** | GMV chia số đơn phân biệt đủ điều kiện tính GMV, cùng kỳ và phạm vi. | Dùng cùng tập đơn `delivered` hoặc `returned` cho cả tử và mẫu. Mẫu số bằng 0 thì AOV không xác định. |
| **Tỷ lệ hoàn đơn** | Số đơn `returned` chia tổng số đơn đã giao (`delivered` và `returned`) trong cùng kỳ mua và phạm vi. | Chốt mẫu số theo quy ước của nhóm. Phân biệt tỷ lệ theo số đơn với tỷ lệ theo số tiền hoàn. |
| **Tỷ lệ giao hàng trễ** | Số đơn có ngày giao thực tế muộn hơn ngày dự kiến chia số đơn đã giao có đủ hai mốc. | Quy định so theo ngày giao cam kết, cách xử lý thiếu mốc và trạng thái đơn đã hoàn sau giao. |
| **Tỷ lệ khách mua lại trong kỳ** | Số khách có ít nhất hai đơn đủ điều kiện trong kỳ chia số khách có ít nhất một đơn đủ điều kiện. | Chốt tập đơn đủ điều kiện. Dùng `customer_unique_id` để tổng hợp cho vai trò được phép, chỉ trả số liệu tổng hợp. Tên chỉ số ghi rõ *trong kỳ*. |
| **Số đơn đã giao** | Đếm đơn phân biệt đã giao theo tập trạng thái xác định và kỳ mua. | Nếu gồm đơn đã hoàn sau giao, ghi rõ trong định nghĩa. Khi câu hỏi yêu cầu **đã giao và không hoàn**, giới hạn trạng thái phù hợp với yêu cầu đó. |
| **Tổng phí giao hàng của đơn đã giao** | Cộng `order_items.freight_value` trên dòng hàng thuộc tập đơn đã giao, theo kỳ mua và phạm vi. | Cộng theo dòng hàng, tránh nhân dòng khi join thanh toán. Ghi đơn vị VND và quy tắc xử lý trạng thái `returned`. |

**Từ điển dữ liệu.** Đích theo đặc tả là mô tả **từng bảng và cột**. Đợt đầu làm kỹ `orders`, `order_items`, `customers`, `payments`, `channels`, `business_events` vì liên quan trực tiếp tới công thức và demo. Sau đó rà đủ schema **15 bảng**, gồm kiểu dữ liệu, ý nghĩa, ví dụ hợp lệ, khóa và phân loại nhạy cảm. Dùng comment và metadata PostgreSQL để tạo bản nháp. Bổ sung mô tả tiếng Việt đã duyệt và nguồn loại `table` riêng nếu muốn có ngăn **Bảng dữ liệu** đúng nghĩa trên web. Lấy giá trị mẫu của cột nhạy cảm từ dữ liệu giả hoặc mẫu đã che. [Schema dữ liệu](../SCHEMA_dataset.md) · [Nguồn sinh metadata](../../../backend/src/analytics_backend/retrieval/knowledge_sources.py#L131)

**Quan hệ join.** Giữ hai quy tắc `orders → order_items` và `orders → payments`. Bổ sung quan hệ `orders → customers` để tính khách duy nhất, đường `orders → channels/regions` để gắn đúng phạm vi bán hàng, và `orders → order_promotions → promotions` để ghi rõ quan hệ nhiều–nhiều. Mỗi quy tắc nêu khóa, số dòng có thể nhân lên, cách tổng hợp an toàn và trường hợp dùng. [Schema nghiệp vụ](../../../data/sql/vietket_analytics.sql)

**Ví dụ hỏi–SQL.** Chuẩn bị trước ba ví dụ độc lập với tập chấm. Có thể chọn AOV theo kênh trong một kỳ, tỷ lệ giao trễ với đủ mốc giao, và giá trị giao dịch thuần sau khi tổng hợp dòng hàng về cấp đơn. Mỗi ví dụ gồm câu hỏi, SQL chỉ đọc, chỉ số/cột tham chiếu và lưu ý về quyền hoặc đếm trùng. Số ba là phạm vi đề xuất cho đợt đầu. [Yêu cầu few-shot](../Nhom24_de_tai_09_analytics_agent.md#23-kho-tri-thức-semantic-layer-cho-rag)

**Nhật ký sự kiện.** Đưa ba bản ghi nghiệp vụ hiện có vào tổng kho và đối chiếu trạng thái đã lập chỉ mục. CSV mẫu đã có **vận hành**, **khuyến mãi** và **sự cố giao vận**. Có thể bổ sung **sự kiện ngày lễ** nếu có tình huống phù hợp với dữ liệu mô phỏng và kỳ báo cáo. Mỗi sự kiện có mã, ngày, mô tả ngắn, loại và vùng/kênh khi có. Chỉ gắn nhận xét báo cáo với sự kiện thật trong nhật ký đúng kỳ và phạm vi. Mục 2.3 mô tả nội dung nhật ký và không đặt số lượng sự kiện tối thiểu. [CSV sự kiện](../../../data/uc11_event/vietket_business_events.csv) · [Kịch bản báo cáo](../../guide/UC11_DEMO.md)

### Thứ tự thực hiện

| Ưu tiên | Phạm vi | Kiểm tra trước khi chốt |
| --- | --- | --- |
| 1 | Làm rõ tổng kho, hai tab và số đếm. Ẩn chip thiếu dữ liệu. | Snapshot này hiển thị **8 mục = 5 tài liệu + 3 sự kiện** và có số đếm ở đúng tab. Thử tìm ra 0 kết quả, lỗi tải và tải chậm để số đếm vẫn dễ hiểu. |
| 2 | Duyệt và nạp thêm tri thức. Xác minh tỷ lệ hủy, làm đủ 10 chỉ số, bổ sung bảng/cột, quy tắc join, few-shot và đối chiếu nhật ký sự kiện. | Kiểm tra mã trích dẫn, alias, nội dung trùng, quyền xem và chỉ mục trên DB kiểm chứng. Kiểm kê theo nhóm, đối chiếu đủ 10 chỉ số có định nghĩa và kiểm tra từ điển theo từng bảng/cột. Hỏi một chỉ số mới, một chỉ số đã chỉnh tay và kiểm tra sự kiện được dẫn trong báo cáo. |
| 3 | Bổ sung lịch sử chỉ đọc, mở bản đang dùng/bản mới nhất và so sánh. | Mở lịch sử **Khách hàng hoạt động**, xem v1–v5 và đối chiếu v2 với v5. Kiểm tra quyền ở API như trang Tri thức. |
| 4 | Thêm **Dùng lại phiên bản** và nhật ký kích hoạt theo thiết kế. | Chuyển v5 → v2 và thấy **Bản mới nhất v5 · Đang dùng v2**. Kiểm tra nguồn trong chat, trường hợp công bố lỗi và chuyển lại v5, đồng thời đối chiếu một tài liệu khác vẫn dùng đúng phiên bản. |

Khi chuẩn bị thêm tài liệu, nạp thử trên bản sao trước. `--include-db-schema` và `--seed-only` là hai chế độ khác nhau. Đối chiếu thay đổi với các định nghĩa đã sửa trên web trước khi nạp lại seed trên DB demo, rồi mới cập nhật gói embedding cho tài liệu đã duyệt. [Lệnh nạp tri thức](../../../backend/src/analytics_backend/retrieval/knowledge_index.py) · [Gói embedding seed](../../../data/kb_embedding/README.md)

### Kết quả triển khai

- PostgreSQL local đã công bố **124 tài liệu và 3 sự kiện**. Tài liệu gồm 10 định nghĩa chỉ số, 15 bảng, 91 cột, 5 quy tắc join và 3 ví dụ hỏi–SQL. Đã kiểm tra cả 13 SQL mẫu bằng `EXPLAIN` và xác minh truy xuất alias tiếng Việt của các chỉ số mới. Nhật ký UC-11 giữ ba sự kiện hiện có.
- Giao diện đã có hai tab, tổng chung, bộ lọc theo loại có nội dung và **Lịch sử phiên bản**. Đã mở lịch sử và hộp xác nhận trên trình duyệt. Kiểm thử PostgreSQL xác minh **Dùng lại** đổi bản đang dùng, giữ số bản mới nhất, giữ các tài liệu khác và có thể sửa tiếp từ bản đang dùng thành phiên bản mới.
- Bổ sung bộ ca UC-02 cho tri thức mới, giữ bộ hồi quy cũ ở chế độ mặc định. Có thể chạy bộ bổ sung với `--cases evals/uc02/questions/knowledge_extension.jsonl`. Bộ UC-11 giữ nguyên dữ liệu ca và đáp án chuẩn. [Eval UC-02](../../../evals/uc02/README.md)
