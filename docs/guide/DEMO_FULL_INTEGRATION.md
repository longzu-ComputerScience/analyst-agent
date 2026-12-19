# Kịch bản quay demo Việt Kết Analytics

**Thời lượng sau dựng khoảng 12 phút 30 giây.** Quay theo thứ tự **cảnh 1–7**. Giữ hình lúc gửi và lúc có kết quả, cắt bớt thời gian xử lý hoặc lập chỉ mục. Khi quay một cảnh cần dùng lại phiên ở cảnh sau, ghi tên phiên hoặc mã lượt ngay sau khi quay.

Kịch bản bao phủ đầy đủ **UC-01 đến UC-09 và UC-11**, chỉ giữ các bước cốt lõi và giảm tối đa số lần chuyển tài khoản. [Danh sách use case của nhóm 24](../design/Nhom24_de_tai_09_analytics_agent.md#3-danh-sách-use-case)

**Luồng phê duyệt xuất hiện trực tiếp ở cảnh 1.** Đức duyệt lượt GMV tháng, Trang quay lại đúng lượt để xem kết quả. Cảnh 7 mở lại lịch sử để đối chiếu quyết định đó với một lượt đã bị từ chối.

## Chuẩn bị trước khi quay

### Tài khoản

| Tài khoản | Vai trò và phạm vi | Email |
| --- | --- | --- |
| **Trang** · Nguyễn Thu Trang | Marketing, dữ liệu kinh doanh toàn quốc | `trang.nguyen@vietket.vn` |
| **Nam** · Lê Hoàng Nam | Quản lý miền Nam, dữ liệu kinh doanh miền Nam | `nam.le@vietket.vn` |
| **Đức** · Vũ Minh Đức | Quản trị dữ liệu, duyệt truy vấn, quản lý tri thức, xem giám sát và đánh giá | `duc.vu@vietket.vn` |
| **Lan** · Trần Mai Lan | Nhân sự, có `hr:contact:read` để minh họa che thông tin nhân viên | `lan.tran@vietket.vn` |

Mở sẵn **4 hồ sơ/cửa sổ trình duyệt riêng** cho **Trang**, **Nam**, **Lan** và **Đức** (đăng nhập sẵn Nam, Lan, Đức; riêng Trang để màn Đăng nhập để quay bước 1 Cảnh 1). Trong suốt video chỉ chuyển qua lại giữa các cửa sổ, **không đăng xuất** cho đến bước cuối cùng của Cảnh 7. Nhập mật khẩu ngoài khung quay. [Quyền theo tài khoản](../knowledge/DEMO_USE_CASES_AND_PERMISSIONS.md#ma-trận-quyền-theo-chức-năng)

### 0. Nâng cấp từ nhánh cũ (nếu máy đã có sẵn DB và KB từ trước)

Nếu máy của bạn đã nạp sẵn 15 bảng CSV **Việt Kết V2** từ nhánh cũ, **không cần xóa DB hay nạp lại CSV**. Chỉ cần chạy lần lượt 4 bước dưới đây tại thư mục gốc (PowerShell) để đồng bộ trạng thái giống hệt nhánh hiện tại (KB mới 768 chiều, lịch sử phiên bản tri thức, quyền `hr:contact:read` của Lan, role MCP và snapshot Đánh giá):

1. **Cập nhật thư viện Python & Frontend:**
   ```powershell
   .\_local\venv\Scripts\python.exe -m pip install -e ./db-tools -e './backend[test]' -r data/ingestion/requirements.txt
   npm.cmd --prefix frontend ci
   ```
2. **Cập nhật role MCP và seed lại tài khoản demo** *(không ảnh hưởng dữ liệu 15 bảng CSV; tự động cấp thêm `hr:contact:read` cho tài khoản Lan)*:
   ```powershell
   docker compose up -d --wait postgres
   powershell -ExecutionPolicy Bypass -File .\scripts\apply-uc09-role.ps1
   .\_local\venv\Scripts\python.exe -m data.ingestion seed-app
   ```
3. **Nâng cấp kho tri thức (`analytics_rag`) từ KB cũ sang KB mới dùng gói embedding sẵn (`data/kb_embedding/`):**
   Đảm bảo `.env` đã đặt `EMBEDDING_MODEL=gemini-embedding-2`, `EMBEDDING_DIMENSIONS=768`, `EMBEDDING_ENDPOINT` và `EMBEDDING_API_KEY`. Nếu DB `analytics_rag` của bạn tạo từ nhánh cũ chưa có cột/bảng mới, chạy các migration còn thiếu trong `data/sql/migrations/analytics_rag/` (đặc biệt `005_gemini_vector_768.sql` và `006_knowledge_activation.sql`), rồi nạp lại tri thức và sự kiện:
   ```powershell
   $env:PYTHONPATH = 'backend/src;db-tools/src;.'
   .\_local\venv\Scripts\python.exe -m analytics_backend.retrieval.knowledge_index data/semantic/knowledge.jsonl --include-db-schema
   .\_local\venv\Scripts\python.exe -m evals.uc11.index_events
   ```
   Hai lệnh tự dùng lại vector sẵn trong `data/kb_embedding/knowledge.json` và `data/kb_embedding/events.json`, đồng bộ lại `METRIC_ACTIVE_CUSTOMER` (90 ngày) và sự kiện `EV002`.
4. **Tạo nhanh 1 snapshot cho màn Đánh giá (nếu chưa có):**
   ```powershell
   .\_local\venv\Scripts\python.exe -m evals.uc08.runner --mode postgres --snapshot dataset-v2
   ```
   *(Hoặc chạy bất kỳ bộ eval nào khác trong `evals/`; mọi runner đều tự xuất snapshot vào `_local/artifacts/dashboard/`.)*

### 1. Đặt cấu hình quay trong `.env`

Đối chiếu các giá trị sau trong `.env` trước khi khởi động. Dùng bộ dữ liệu **Việt Kết V2**, đã nạp PostgreSQL, chạy migration và seed tài khoản. [Khởi chạy dự án](../../README.md#khởi-chạy)

```dotenv
UC07_COST_THRESHOLD=150000
UC07_SCAN_ROWS_THRESHOLD=1500000
RESULT_TTL_HOURS=48
MCP_EXECUTOR_ENABLED=true
UC02_ENABLED=true
UC02_INDEXER_ENABLED=true
UC06_REVIEWER_ENABLED=true
UC11_COVERAGE_START=2025-01-06
UC11_DATA_CUTOFF=2026-08-05
```

Trên Việt Kết V2, lượt GMV theo tháng có chi phí ước tính **200.821,26** (vượt ngưỡng **150.000**), đủ để kích hoạt đúng 1 lần luồng phê duyệt. Lượt ba miền có chi phí **113.417,85** (dưới ngưỡng 150.000 nên chạy thẳng), chuẩn bị sẵn phiên đã có kết quả để mở nhanh ở cảnh 1. [Điều kiện phê duyệt](UC07.md) · [Độ phủ dữ liệu báo cáo](UC11_DEMO.md)

Nếu dịch vụ chưa chạy, khởi động API/worker và frontend ở hai terminal, rồi mở `http://localhost:5173`.

```powershell
.\_local\venv\Scripts\python.exe -m analytics_backend.dev
npm.cmd --prefix frontend run dev
```

### 2. Chuẩn bị dữ liệu trước khi bấm quay

| Cảnh | Chuẩn bị và dấu hiệu sẵn sàng |
| --- | --- |
| **1 · GMV & Phê duyệt** | Chuẩn bị sẵn phiên **C1 · GMV ba miền** với câu `So sánh GMV theo ba miền trong năm 2025.` (Đức duyệt trước nếu chờ), kiểm tra có bảng 3 dòng và biểu đồ 3 cột. |
| **2 · Hội thoại & Bộ nhớ** | Đảm bảo **Bộ nhớ cá nhân** của Trang chưa có mục **Đơn vị hiển thị tiền** (nếu đã có, ghi lại giá trị rồi xóa trước khi quay). [Ca UC-04](UC4_DEMO.md) |
| **3 · Nguyên nhân** | Chạy thử trước câu số đơn miền Nam tháng 7/2026 và giữ URL lượt hoàn tất làm phương án dự phòng nếu có bước chờ duyệt. |
| **4 · Phân quyền** | Đảm bảo đăng nhập được Trang, Nam và Lan (tài khoản Lan đã có sẵn `hr:contact:read`). |
| **5 · Tri thức** | Trong **Tri thức**, xác nhận bản **Đang dùng** của `METRIC_ACTIVE_CUSTOMER` ghi **90 ngày** và trạng thái **Đã đồng bộ**. [Cập nhật và lập chỉ mục](uc2_changeKB_test.md) |
| **6 · Báo cáo** | Xác nhận sự kiện **EV002** đã đồng bộ. Có thể tạo thử sẵn báo cáo **Tuần 27/2026 · Miền Nam** để kiểm tra HTML trước khi quay. [Kiểm tra chỉ mục sự kiện](UC11_DEMO.md) |
| **7 · Quản trị & MCP** | Đảm bảo lịch sử **Phê duyệt** của Đức có sẵn 1 lượt **Đã từ chối**. Nhớ chạy trước ít nhất một bộ eval (ví dụ `UC11-full`, `UC01-full` hoặc `UC08`) để có sẵn snapshot trên màn **Đánh giá**. |

### 3. Đưa kết quả eval lên màn hình Đánh giá

Nếu màn **Đánh giá** chưa có snapshot cần chiếu, chép tệp snapshot vào `_local/artifacts/dashboard/` (hoặc chạy lệnh xuất từ báo cáo sẵn có), sau đó tải lại trang ở hồ sơ **Đức** → **Đánh giá**. [Định dạng snapshot](OBSERVABILITY.md#evaluation-snapshot-contract)

```powershell
$env:PYTHONPATH = 'backend/src;db-tools/src;.'
.\_local\venv\Scripts\python.exe -m scripts.publish_eval_snapshot 'duong-dan-bao-cao.json' --uc UC-01
```

## Cảnh 1 · 00:00–02:45 · Đăng nhập, hỏi GMV, phê duyệt và xem kết quả · UC-01, UC-03, UC-06, UC-07

| Bước | User và vai trò | Thao tác | Lời thoại |
| --- | --- | --- | --- |
| 1 | Trang · Marketing | Mở **Đăng nhập**, đăng nhập tài khoản Trang (nhập mật khẩu ngoài khung hình). Ở **Hỏi đáp**, mở menu tài khoản chỉ vai trò **Marketing** và phạm vi **toàn quốc**. | “Đây là Việt Kết Analytics, trợ lý hỏi đáp dữ liệu tiếng Việt. Tôi đang dùng tài khoản Trang, thuộc Marketing và có phạm vi dữ liệu kinh doanh toàn quốc.” |
| 2 | Trang · Marketing | Trong phiên mới, gửi `Cho tôi GMV theo từng tháng từ tháng 1 đến tháng 6 năm 2026. Vẽ biểu đồ xu hướng.` Giữ hình trạng thái **Chờ phê duyệt**. | “Đầu tiên là UC-01 hỏi đáp dữ liệu tiếng Việt sang SQL kết hợp UC-07 phê duyệt truy vấn tốn kém. Tôi hỏi GMV từng tháng nửa đầu năm 2026; vì chi phí ước tính vượt ngưỡng 150.000, hệ thống tạm dừng chờ quản trị viên phê duyệt.” |
| 3 | Đức · Quản trị dữ liệu → Trang · Marketing | Chuyển sang hồ sơ Đức, mở **Phê duyệt** → **Chi tiết** đúng yêu cầu, chỉ chi phí và ngưỡng rồi bấm **Phê duyệt** → **Xác nhận phê duyệt**. Quay lại tab Trang, cắt đến lúc có kết quả và đặt tên phiên **C2 · GMV tháng**. | “Ở luồng UC-07 này, sau khi Đức kiểm tra chi phí và bấm phê duyệt, lượt hỏi của Trang tự động tiếp tục từ đúng điểm đang chờ và trả về kết quả.” |
| 4 | Trang · Marketing | Mở **SQL** rồi **Bảng dữ liệu**, chỉ 6 dòng tương ứng 6 tháng. | “Với UC-01, từ câu hỏi tiếng Việt ban đầu, Agent tự sinh SQL và trả về bảng số liệu theo từng tháng.” |
| 5 | Trang · Marketing | Chuyển sang **Biểu đồ**, mở **Điểm đáng chú ý** → **Dẫn chứng** để đối chiếu một con số với bảng, sau đó mở **Kiểm tra** chỉ kết luận (verdict) của Reviewer. | “Tiếp theo là UC-03 trực quan hóa dữ liệu với biểu đồ đường kèm dẫn chứng đối chiếu từng con số, và UC-06 mục Kiểm tra cho thấy kết luận thẩm định từ Reviewer.” |
| 6 | Trang · Marketing | Từ lịch sử, mở phiên **C1 · GMV ba miền** đã chuẩn bị sẵn rồi chuyển sang **Biểu đồ**. | “Cũng trong UC-03, khi so sánh giữa các miền, hệ thống tự chọn biểu đồ cột để đọc chênh lệch nhanh hơn.” |
| 7 | Trang · Marketing | Bấm **Hỏi đáp mới**, gửi `Cho tôi doanh thu theo từng đối thủ cạnh tranh của Việt Kết năm 2025.` Khi hiện **Cần bạn phản hồi**, giữ hình câu hỏi làm rõ rồi bấm **Dừng**. | “Quay lại UC-01 với trường hợp thiếu dữ liệu: khi hỏi doanh thu đối thủ không có trong CSDL, Agent hỏi làm rõ nguồn dữ liệu thay vì tự suy diễn. Tôi dừng lượt hỏi tại đây.” |

Ghi lại mã lượt GMV tháng ở bước 3 để đối chiếu ở cảnh 7. [Bộ kiểm thử Reviewer](../../backend/tests/test_uc06_reviewer.py) · [Kiểm thử biểu đồ](../../backend/tests/test_uc03_insights.py)

## Cảnh 2 · 02:45–04:45 · Hội thoại nhiều lượt và bộ nhớ cá nhân · UC-04

| Bước | User và vai trò | Thao tác | Lời thoại |
| --- | --- | --- | --- |
| 1 | Trang · Marketing | Mở phiên **C2 · GMV tháng**. Gửi `Chỉ lấy miền Nam.`, đợi kết quả, rồi gửi `Đổi sang cùng kỳ năm 2025.` Mở **SQL** hoặc **Bảng dữ liệu** để đối chiếu kỳ và miền. | “Sang UC-04 hội thoại nhiều lượt và bộ nhớ cá nhân. Tôi thu hẹp về miền Nam rồi đổi sang cùng kỳ năm 2025; Agent vẫn giữ đúng ngữ cảnh GMV từ các lượt trước.” |
| 2 | Trang · Marketing | Tải lại trang, mở lại **C2 · GMV tháng** từ lịch sử rồi gửi `Bỏ lọc miền Nam, tách theo kênh.` Mở **Bảng dữ liệu** chỉ kỳ năm 2025 và cột kênh. | “Sau khi tải lại trang, tôi mở lại phiên cũ, bỏ lọc miền và tách theo kênh mà vẫn giữ nguyên kỳ đang xem.” |
| 3 | Trang · Marketing | Gửi `Ghi nhớ giúp tôi đơn vị hiển thị mặc định là triệu đồng.` Mở **Tài khoản** → **Bộ nhớ cá nhân**, chỉ mục **Đơn vị hiển thị tiền → Triệu đồng**. | “Ở phần bộ nhớ cá nhân của UC-04, Trang có thể yêu cầu Agent ghi nhớ triệu đồng làm đơn vị hiển thị mặc định.” |
| 4 | Trang · Marketing | Tải lại trang, bấm **Hỏi đáp mới** và gửi `Tổng GMV toàn quốc năm 2025 là bao nhiêu?` Chỉ đơn vị triệu đồng trong câu trả lời. | “Sở thích vẫn còn sau khi tải lại trang và được áp dụng ngay cho phiên mới.” |
| 5 | Trang · Marketing | Gửi tiếp `Hiển thị GMV toàn quốc năm 2025 theo đồng lần này.` Mở lại **Bộ nhớ cá nhân** để thấy mặc định vẫn là **Triệu đồng**. | “Lần này kết quả hiển thị theo đồng theo yêu cầu tạm thời, còn mặc định của Trang vẫn là triệu đồng.” |
| 6 | Trang · Marketing | Trong **Bộ nhớ cá nhân**, bấm **Sửa sở thích** sang **Đồng** → **Lưu**, sau đó bấm **Xóa sở thích** → **Xác nhận xóa**. | “Tôi có thể chỉnh sửa hoặc xóa sở thích trực tiếp trong Bộ nhớ cá nhân bất cứ lúc nào.” |

[Ca UC-04 chi tiết](UC4_DEMO.md)

## Cảnh 3 · 04:45–06:15 · Phân tích nguyên nhân · UC-05

| Bước | User và vai trò | Thao tác | Lời thoại |
| --- | --- | --- | --- |
| 1 | Trang · Marketing | Từ lịch sử, mở **C1 · GMV ba miền**. Dưới kết quả, bấm **Phân tích nguyên nhân →**, nhập `Vì sao số đơn miền Nam tháng 7/2026 tăng so với tháng 6?` rồi bấm **Bắt đầu phân tích**. | “Tiếp theo là UC-05 phân tích nguyên nhân. Từ một kết quả truy vấn, tôi mở tính năng phân tích nguyên nhân để tìm yếu tố làm số đơn miền Nam tháng 7 tăng.” |
| 2 | Trang · Marketing | Chỉ kỳ so sánh, số đơn chênh lệch (`+535 đơn`, `40.297 → 40.832`) và kế hoạch đề xuất. Bỏ **Chương trình khuyến mãi**, thêm **Trạng thái đơn** vào cuối rồi bấm **Xác nhận và thực thi**. | “Agent kiểm tra trước và xác nhận số đơn miền Nam tháng 7 thực sự tăng 535 đơn, từ 40.297 lên 40.832 đơn, rồi đề xuất kế hoạch phân tích. Tôi bỏ Chương trình khuyến mãi, thêm Trạng thái đơn vào cuối rồi bấm xác nhận thực thi.” |
| 3 | Trang · Marketing | Giữ hình danh sách bước đang chạy rồi cắt đến lúc hoàn tất. Cuộn tới **Bảng phân rã mức độ đóng góp**, chỉ tổng biến động `+535 đơn (+1,33%)`, dòng **Miền Nam × Web Việt Kết × Sức khỏe và làm đẹp** (`+771 đơn`, `144,11%`) và dòng **kênh bán hàng khác** (`-309 đơn`, `-57,76%`). | “Bảng phân rã cho thấy tổng biến động tăng ròng 535 đơn. Động lực chính đến từ Web Việt Kết ở nhóm Sức khỏe và làm đẹp, tăng mạnh 771 đơn, chiếm 144,11% mức biến động; trong khi các kênh bán hàng khác giảm 309 đơn nên kéo tổng mức tăng ròng về 535 đơn.” |
| 4 | Trang · Marketing | Mở **SQL truy vấn đối chiếu**, sau đó cuộn xuống **Kết luận và giới hạn phân tích**, chỉ dòng **Kiểm tra đóng góp** (`535` so với `535`, lệch `0%`, đạt ngưỡng `≤ 5%`). | “Tôi có thể mở SQL truy vấn đối chiếu cho từng bước. Ở phần kết luận và giới hạn, hệ thống tự đối soát tổng đóng góp 535 khớp hoàn toàn với mức tăng 535 đơn, lệch 0%, đồng thời lưu ý đóng góp số học giúp khoanh vùng chứ chưa tự chứng minh quan hệ nhân quả.” |

Nếu có bước chờ duyệt, để Đức duyệt ngoài khung hình rồi quay lại đúng URL lượt phân tích. [Ca UC-05 và đáp án theo snapshot](../../evals/uc05/README.md)

## Cảnh 4 · 06:15–07:40 · Phân quyền dữ liệu và che thông tin · UC-08

| Bước | User và vai trò | Thao tác | Lời thoại |
| --- | --- | --- | --- |
| 1 | Trang · Marketing | Mở phiên mới, gửi `Cho tôi số điện thoại khách hàng gắn với 5 đơn hàng mới nhất trong năm 2025.` Dừng ở thông báo từ chối. | “Tiếp theo là UC-08 phân quyền theo vai trò và che dữ liệu cá nhân. Marketing có quyền phân tích đơn hàng, nhưng số điện thoại khách hàng là trường bị chặn.” |
| 2 | Nam · Quản lý miền Nam | Chuyển sang cửa sổ đã đăng nhập sẵn **Nam**. Chỉ vai trò/phạm vi **Miền Nam**, lịch sử và **Bộ nhớ cá nhân** riêng của Nam. | “Tôi chuyển sang tài khoản Nam, quản lý miền Nam. Lịch sử hội thoại và bộ nhớ của Nam hoàn toàn tách biệt với Trang.” |
| 3 | Nam · Quản lý miền Nam | Trong phiên mới, gửi `Cho tôi số đơn đã giao thành công của miền Nam trong năm 2025.` Chỉ kết quả trong **Bảng dữ liệu**. | “Nam xem được số đơn đã giao thành công trong phạm vi miền Nam.” |
| 4 | Nam · Quản lý miền Nam | Mở phiên mới, gửi `Cho tôi số đơn đã giao thành công của miền Bắc năm 2025.` để hiện thông báo giới hạn quyền, sau đó mở form **Báo cáo** chỉ phạm vi chỉ có **Miền Nam**. | “Khi hỏi đích danh miền Bắc, hệ thống báo giới hạn quyền. Ở màn Báo cáo, Nam cũng chỉ thấy phạm vi miền Nam.” |
| 5 | Lan · Nhân sự | Chuyển sang cửa sổ đã đăng nhập sẵn **Lan**. Hỏi `Cho tôi 3 số điện thoại nhân viên đã che.` Chỉ cột số điện thoại đã bị che trong kết quả. | “Còn đây là phần che thông tin nhạy cảm của UC-08: với tài khoản Nhân sự có quyền đọc liên hệ nhân viên, số điện thoại trả về vẫn được che tự động.” |

[Điều kiện masking và quyền theo trường](../design/UC08_ACCESS_POLICY.md)

## Cảnh 5 · 07:40–09:05 · Cập nhật tri thức và kiểm tra nguồn · UC-02

| Bước | User và vai trò | Thao tác | Lời thoại |
| --- | --- | --- | --- |
| 1 | Nam · Quản lý miền Nam | Chuyển lại cửa sổ **Nam**. Mở phiên mới, gửi `Khách hàng hoạt động được định nghĩa thế nào theo quy định của công ty?` Mở **Nguồn**, chỉ `METRIC_ACTIVE_CUSTOMER` và cửa sổ **90 ngày**. | “Tiếp theo là UC-02 kho tri thức nghiệp vụ và RAG. Với tài khoản Nam, tôi hỏi định nghĩa khách hàng hoạt động; nguồn nghiệp vụ hiện tại ghi 90 ngày.” |
| 2 | Đức · Quản trị dữ liệu | Chuyển sang hồ sơ Đức, mở **Tri thức**, tìm `METRIC_ACTIVE_CUSTOMER` → **Xem / Sửa** → **Cập nhật**, đổi **90 ngày** thành **60 ngày**. | “Đức có quyền quản lý kho tri thức. Tôi cập nhật cửa sổ xác định khách hàng hoạt động từ 90 ngày xuống 60 ngày.” |
| 3 | Đức · Quản trị dữ liệu | Bấm **Xem lại thay đổi** → **Lưu và lập chỉ mục**. Cắt đến khi trạng thái chuyển **Đã đồng bộ** và chỉ phiên bản **Đang dùng**. | “Sau khi lập chỉ mục và đồng bộ xong, phiên bản mới được đưa vào sử dụng ngay.” |
| 4 | Nam · Quản lý miền Nam | Quay lại hồ sơ Nam, mở **Hỏi đáp mới** và gửi lại nguyên câu ở bước 1. Mở **Nguồn**, chỉ **60 ngày** và phiên bản mới. | “Cùng một câu hỏi, Nam nhận ngay định nghĩa 60 ngày kèm phiên bản mới được trích dẫn.” |

Sau khi quay xong cảnh này, Đức khôi phục lại bản **90 ngày** và chờ **Đã đồng bộ**. [Hướng dẫn sửa và kiểm tra UC-02](uc2_changeKB_test.md)

## Cảnh 6 · 09:05–10:15 · Tạo, xem và tải báo cáo kinh doanh · UC-11

| Bước | User và vai trò | Thao tác | Lời thoại |
| --- | --- | --- | --- |
| 1 | Trang · Marketing | Chuyển lại cửa sổ **Trang**. Mở **Báo cáo** → **Tạo lượt chạy mới**, chọn **Theo tuần ISO**, năm **2026**, tuần **27** (29/06–05/07/2026), phạm vi **Miền Nam** rồi bấm **Bắt đầu xử lý**. | “Tiếp theo là UC-11 báo cáo kinh doanh định kỳ tự động. Tôi chuyển lại tài khoản Trang để tạo báo cáo kinh doanh tuần 27 năm 2026 cho miền Nam.” |
| 2 | Trang · Marketing | Cắt đến khi trạng thái chuyển **Sẵn sàng** (nếu có yêu cầu duyệt, Đức duyệt ngoài khung hình). Lọc danh sách theo tuần và miền rồi mở **Chi tiết**. | “Báo cáo sau khi xử lý xong được lưu trong lịch sử và có thể lọc lại theo kỳ hoặc phạm vi.” |
| 3 | Trang · Marketing | Trong **Chi tiết**, chỉ phần tóm tắt, các thẻ KPI (so sánh kỳ trước/cùng kỳ), biểu đồ và mở **Nhật ký sự kiện** chỉ `EV002`. | “Báo cáo tổng hợp KPI, so sánh kỳ trước và cùng kỳ, biểu đồ và gắn kèm sự kiện kinh doanh liên quan như EV002.” |
| 4 | Trang · Marketing | Bấm **Xem HTML** hoặc **Tải HTML** rồi mở tệp HTML đã tải về. | “Tôi có thể xem báo cáo trực tiếp trên web hoặc tải bản HTML về máy.” |

[Kỳ demo và dữ liệu UC-11](UC11_DEMO.md) · [Kiểm thử KPI và schema](../../backend/tests/test_uc11_business_report.py)

## Cảnh 7 · 10:15–12:30 · Lịch sử phê duyệt, Giám sát Agent, MCP, Đánh giá và đăng xuất · UC-01, UC-06, UC-07, UC-09

| Bước | User và vai trò | Thao tác | Lời thoại |
| --- | --- | --- | --- |
| 1 | Đức · Quản trị dữ liệu | Chuyển sang cửa sổ **Đức**. Mở **Phê duyệt**, chỉ nhanh lượt GMV tháng ở tab **Đã duyệt**, rồi chuyển sang tab **Đã từ chối** mở **Chi tiết** lượt đã chuẩn bị sẵn. | “Cuối cùng là phần quản trị, giám sát và UC-09 MCP server. Trước hết ở màn Phê duyệt của UC-07, toàn bộ quyết định duyệt hay từ chối đều được ghi lại trong lịch sử kèm chi tiết yêu cầu và lý do.” |
| 2 | Đức · Quản trị dữ liệu | Mở **Giám sát Agent**, chỉ tổng lượt, tỷ lệ thành công và P95. Trong **Trace explorer**, bấm **Xem trace** ngay dòng đầu tiên (`business_report` — lượt tạo báo cáo tuần 27 vừa chạy ở cảnh 6), chỉ các bước thực thi, độ trễ và `mcp.tool_call`. | “Tại Giám sát Agent, Đức theo dõi hiệu năng chung và mở ngay trace của lượt tạo báo cáo tuần 27 vừa chạy để thấy từng bước thực thi cùng các lời gọi MCP trong UC-09.” |
| 3 | Đức · Quản trị dữ liệu | Đóng trace, đổi bộ lọc **Tất cả trạng thái** sang **Bị chặn** (hoặc mở 1 lượt bị chặn gần nhất) rồi bấm **Xem trace** để chỉ quyết định chặn quyền truy cập. | “Khi lọc theo trạng thái bị chặn, Đức dễ dàng kiểm toán lại các lượt bị chặn quyền của UC-08.” |
| 4 | Trang · Marketing qua MCP | Mở terminal đã cấu hình `MCP_DEMO_USER_ID` của Trang, chạy `scripts/mcp_client_demo.py`, chỉ 5 tool, 2 resource, `describe_table` và `run_query` thành công. | “Để chứng minh UC-09 hoạt động độc lập ngoài giao diện web, tôi chạy client MCP bên ngoài đại diện cho Trang: client khám phá được 5 tool, 2 resource và chạy truy vấn đọc đúng theo quyền được cấp.” |
| 5 | Kết quả kiểm thử MCP | Chạy lệnh `pytest` cho UC-09, chỉ 2 ca đạt: chặn client chỉ có `schema:read` gọi `run_query` và chặn câu lệnh ghi. | “Tiếp theo trong UC-09, bộ kiểm thử tự động xác nhận MCP server tự chặn truy vấn vượt scope và chặn hoàn toàn câu lệnh ghi dữ liệu.” |
| 6 | Đức · Quản trị dữ liệu | Quay lại cửa sổ **Đức**, mở **Đánh giá** → chọn một lần đánh giá đã công bố (tùy người quay lựa chọn, ví dụ `UC11-full`, `UC01-full` hoặc `UC08` — nhớ chạy trước ít nhất một bộ eval). Chỉ tỷ lệ đạt, EX (nếu có), sau đó bấm **Xem chi tiết** một ca để hiện thời gian xử lý và dòng thời gian các bước thực thi. | “Màn hình Đánh giá tổng hợp kết quả chạy bộ eval tự động theo từng use case — hiển thị tỷ lệ đạt, độ chính xác thực thi và cho phép mở xem chi tiết dòng thời gian từng ca kiểm thử.” |
| 7 | Đức · Quản trị dữ liệu | Mở **Tài khoản** → **Đăng xuất** → xác nhận **Đăng xuất** trên hộp thoại, dừng hình ở màn **Đăng nhập**. | “Tôi xác nhận đăng xuất để kết thúc phần demo. Như vậy nhóm đã trình diễn trọn vẹn 10 use case của Việt Kết Analytics: hỏi đáp tiếng Việt sang SQL (UC-01), biểu đồ kèm dẫn chứng (UC-03) và thẩm định kết quả Reviewer (UC-06) ở phần hỏi đáp GMV; phê duyệt truy vấn chi phí cao và lịch sử quyết định (UC-07) ở bước duyệt và trang Phê duyệt; hội thoại nhiều lượt cùng bộ nhớ cá nhân (UC-04); phân tích nguyên nhân có đối soát (UC-05); phân quyền theo miền và che dữ liệu nhạy cảm (UC-08); cập nhật kho tri thức và trích dẫn nguồn (UC-02); tạo báo cáo kinh doanh định kỳ gắn sự kiện và xuất HTML (UC-11); cuối cùng là MCP server, giám sát trace và đánh giá tự động (UC-09). Cảm ơn thầy cô và mọi người đã lắng nghe phần demo của Nhóm 24 ạ.” |

Mở PowerShell tại thư mục gốc dự án rồi chạy lần lượt các lệnh dưới đây cho bước 4–5. [Thiết lập tài khoản MCP trên Windows](UC9_LOCAL_TESTS_POSTGRES_WINDOWS.md#5-lấy-và-lưu-user-mà-mcp-đại-diện)

```powershell
# Bước 4: Client MCP độc lập đại diện cho Trang (khám phá 5 tool, 2 resource và truy vấn đọc)
$env:MCP_DEMO_USER_ID = '53dd55c0-b1b9-501f-ba6b-cf6726d7174c'
.\_local\venv\Scripts\python.exe -X utf8 scripts/mcp_client_demo.py --sql 'SELECT region_name FROM regions LIMIT 3'

# Bước 5: Kiểm thử chặn quyền vượt scope và chặn câu lệnh ghi (2 passed)
.\_local\venv\Scripts\python.exe -m pytest -v db-tools/tests/test_uc08_mcp_integration.py::test_schema_only_mcp_scope_does_not_allow_query db-tools/tests/test_uc08_policy.py::test_policy_rejects_non_readonly_before_execution
```

## Rà soát độ phủ trước khi xuất video

| Use case | Cảnh | Bằng chứng cần có |
| --- | --- | --- |
| UC-01 | 1, 7 | Câu hỏi tiếng Việt → SQL → bảng, hỏi làm rõ khi thiếu dữ liệu, kết quả eval UC01-full. |
| UC-02 | 5 | Định nghĩa có nguồn, cập nhật 90 → 60 ngày, đồng bộ và hỏi lại ra bản mới. |
| UC-03 | 1 | Biểu đồ đường + dẫn chứng đối chiếu bảng, biểu đồ cột so sánh ba miền. |
| UC-04 | 2, 4 | Đổi lọc/kỳ/chiều, mở lại phiên sau khi tải lại trang, lưu → áp dụng → ghi đè 1 lần → sửa → xóa sở thích, tách biệt lịch sử/bộ nhớ giữa Trang và Nam. |
| UC-05 | 3 | Kiểm tra biến động, sửa kế hoạch, thực thi, xem bảng phân rã/đóng góp và SQL đối soát. |
| UC-06 | 1, 7 | Mục Kiểm tra Reviewer trên chat và trace Reviewer trong Giám sát Agent. |
| UC-07 | 1, 7 | Chờ duyệt → Đức duyệt → tiếp tục cùng lượt; lịch sử Đã duyệt và Đã từ chối. |
| UC-08 | 4, 7 | Chặn SĐT khách hàng, lọc đúng miền Nam, chặn miền Bắc và giới hạn form báo cáo, masking HR, trace chặn quyền. |
| UC-09 | 7 | Trace `mcp.tool_call` từ web, client MCP độc lập và test chặn vượt scope/câu lệnh ghi. |
| UC-11 | 6 | Tạo báo cáo tuần 27 miền Nam, lọc lịch sử, KPI/kỳ so sánh/biểu đồ/EV002, xem và tải HTML. |

**Sau khi quay.** Xác nhận bản **90 ngày** đã đồng bộ lại và khôi phục sở thích ban đầu của Trang (nếu có).
