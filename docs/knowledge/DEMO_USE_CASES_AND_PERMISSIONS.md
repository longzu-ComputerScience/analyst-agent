# Chức năng demo, sơ đồ use case và phân quyền

Danh mục này dùng để vẽ sơ đồ use case của **Việt Kết Analytics** và đối chiếu với những thao tác đang có trên web. Đồ án đăng ký **UC-01 đến UC-09 và UC-11**. Đăng nhập, quản lý phiên, giám sát và xem kết quả đánh giá là các chức năng giao diện hỗ trợ. [Đặc tả gốc](../design/Nhom24_de_tai_09_analytics_agent.md) · [Kịch bản quay](../guide/DEMO_FULL_INTEGRATION.md)

## Chức năng theo màn hình

| Màn hình | Chức năng trên giao diện | Use case liên quan |
| --- | --- | --- |
| **Đăng nhập** `/login` | Chọn tài khoản có sẵn hoặc nhập tài khoản, nhập và bật/tắt hiển thị mật khẩu, đăng nhập, xem thông báo lỗi. Nút quên mật khẩu hướng dẫn liên hệ quản trị viên. | Xác lập danh tính để áp dụng UC-08 |
| **Điều hướng và tài khoản** | Mở/thu gọn thanh điều hướng, xem trạng thái hệ thống, xem tên/vai trò/phạm vi, chuyển tài khoản, mở Bộ nhớ cá nhân, đăng xuất. Menu quản trị xuất hiện theo quyền. | UC-04, UC-08 |
| **Hỏi đáp và lịch sử** `/chat` | Tạo phiên, chọn câu gợi ý hoặc hỏi trợ giúp, nhập câu hỏi, theo dõi tiến trình, dừng lượt, trả lời yêu cầu làm rõ. Tìm/mở lại phiên, tải thêm, ghim/bỏ ghim, đổi tên, xóa phiên. Dùng thanh mốc bên cạnh chat để nhảy đến câu cũ và **Về tin mới nhất** để trở về cuối. | UC-01, UC-04 |
| **Kết quả hỏi đáp** | Đọc câu trả lời, đổi giữa bảng và biểu đồ nếu có, xem SQL và sao chép, xem chi tiết dẫn chứng của insight, mở **Nguồn** để xem trích dẫn và phiên bản, mở **Kiểm tra** để xem Reviewer, xem kết quả đã lưu khi có. Có thể mở **Phân tích nguyên nhân** từ kết quả phù hợp. Lượt vượt ngưỡng hiển thị trạng thái chờ duyệt và thông tin chi phí. | UC-01, UC-02, UC-03, UC-05, UC-06, UC-07, UC-08 |
| **Bộ nhớ cá nhân** | Yêu cầu lưu sở thích bằng chat, xác nhận **Cập nhật** hoặc **Giữ nguyên** khi đổi giá trị đã lưu. Mở danh sách sở thích từ menu tài khoản, xem giá trị và hạn lưu, sửa, xóa một mục hoặc xóa toàn bộ sau xác nhận. Hỏi ở phiên mới để kiểm tra sở thích, hoặc chỉ định một giá trị cho một lượt. | UC-04 |
| **Phân tích nguyên nhân** `/chat/:sessionId/root-cause` | Nhập hiện tượng và kỳ so sánh, xem kế hoạch, thêm/bỏ/đổi thứ tự chiều, xác nhận thực thi. Theo dõi trạng thái và mở chi tiết từng bước, xem bảng đóng góp, SQL theo bước, đối soát và kết luận. Làm mới trạng thái, tạo lượt mới, xuất HTML phân tích nguyên nhân khi có kết quả. | UC-05, UC-07, UC-08 |
| **Báo cáo** `/reports` | Tạo báo cáo theo tuần ISO, tháng, quý hoặc năm và chọn vùng trong phạm vi được phép. Theo dõi trạng thái, làm mới, tìm báo cáo hoặc người tạo, lọc theo kỳ/phạm vi/trạng thái và tải thêm lịch sử. Mở tóm tắt, KPI so với kỳ trước/cùng kỳ, biểu đồ, nhận xét, nhật ký sự kiện, nguồn và định nghĩa. **Xem HTML** hoặc **Tải HTML** khi báo cáo sẵn sàng. | UC-11, UC-07, UC-08 |
| **Tri thức** `/knowledge` | Xem tổng số tài liệu và mức đồng bộ, tìm và sắp xếp theo tên/thời gian, lọc theo loại. Xem phiên bản mới nhất, phiên bản đang dùng và trạng thái index. **Xem / Sửa** → **Cập nhật** để sửa tên, tên gọi khác, trạng thái nguồn, nội dung hoặc nhập nội dung từ `.txt`/`.md`. Xem lại trước/sau rồi lưu và lập chỉ mục. Thử lại khi lập chỉ mục lỗi. | UC-02 |
| **Sự kiện kinh doanh** trong **Tri thức** | Tìm và sắp xếp sự kiện. Xem ngày, vùng, loại và trạng thái lập chỉ mục. Sự kiện liên quan có thể xuất hiện trong báo cáo. | UC-02, UC-11 |
| **Phê duyệt** `/approvals` | Xem hàng đợi và lọc theo trạng thái/ngưỡng chi phí. Tìm theo mã, người gửi hoặc SQL, sắp xếp và làm mới. Mở chi tiết người gửi, SQL đã xử lý để hiển thị, chi phí/ngưỡng/số dòng ước lượng. Duyệt, từ chối hoặc chọn phương án thay thế nếu có, ghi lý do/lưu ý và xem quyết định đã ghi. Người yêu cầu theo dõi lượt gốc từ chat, phân tích nguyên nhân hoặc báo cáo. | UC-07, UC-08 |
| **Giám sát Agent** `/observability` | Chọn khoảng thời gian, làm mới hoặc theo dõi cập nhật tự động. Xem số lượt, tỷ lệ thành công, P95, quyết định bị chặn, lượt chờ duyệt và nhóm lỗi công cụ. Tìm theo run ID, lọc trạng thái, mở trace theo timeline, xem thời gian/token ghi nhận và các dấu vết Reviewer, policy, MCP nếu có. | Giám sát nhiều UC, gồm UC-06, UC-07, UC-08, UC-09 |
| **Đánh giá** `/evaluations` | Chọn snapshot đã công bố, chọn bản đối chiếu, xem phân bố đạt/chưa đạt và chỉ số được ghi nhận. Tìm ca, lọc theo use case/kết quả, xem chi tiết và trace đã làm sạch nếu có. Dashboard đọc dữ liệu đã công bố. | Xem bằng chứng đánh giá của các UC |
| **Kết nối MCP** | Backend gọi MCP khi cấu hình bật. Admin thấy dấu vết trên **Giám sát Agent**. Client MCP độc lập có thể khám phá tool/resource và gọi theo scope được cấp. | UC-09 |

Ở màn **Tri thức**, **Sự kiện kinh doanh** là danh sách tra cứu. Hộp **Xem / Sửa** dùng cho tài liệu tri thức. Các chức năng tạo tài liệu hoặc lập chỉ mục hàng loạt có API riêng, còn danh mục trên phản ánh thao tác đang có trên giao diện. [Điều hướng](../../frontend/src/app/router.tsx) · [Màn Tri thức](../../frontend/src/features/knowledge/KnowledgePage.tsx) · [API Tri thức](../../backend/src/analytics_backend/api/routes/knowledge.py)

## Ma trận quyền theo chức năng

| Chức năng | Marketing | Quản lý khu vực | Nhân sự | Quản trị dữ liệu |
| --- | --- | --- | --- | --- |
| Đăng nhập, chuyển tài khoản, đăng xuất | Có | Có | Có | Có |
| Hỏi đáp, lịch sử phiên, bộ nhớ | Phiên và bộ nhớ của mình | Phiên và bộ nhớ của mình | Phiên và bộ nhớ của mình | Phiên và bộ nhớ của mình |
| Tra cứu định nghĩa qua chat · UC-02 | Có theo phạm vi nguồn | Có theo phạm vi nguồn | Có theo phạm vi nguồn | Có theo phạm vi nguồn |
| Chạy phân tích kinh doanh và xem kết quả của lượt · UC-01/03/05/06 | Toàn quốc hoặc vùng được hỏi | Chỉ vùng được gán | Phạm vi dữ liệu nhân sự áp dụng cho truy vấn được phép | Tài khoản admin seed có quyền metadata và quản trị |
| Tạo, xem và tải báo cáo kinh doanh của mình · UC-11 | Toàn quốc hoặc từng vùng | Chỉ vùng được gán | Mở trang, nút tạo bị giới hạn theo quyền | Mở trang, nút tạo bị giới hạn theo quyền |
| Mở và quản lý trang Tri thức · UC-02 | Khi được cấp `knowledge:write` | Khi được cấp `knowledge:write` | Khi được cấp `knowledge:write` | Có theo role `data_admin` |
| Xem trạng thái chờ duyệt của lượt mình · UC-07 | Có khi lượt chờ | Có khi lượt chờ | Có khi lượt chờ | Có khi lượt mình chờ |
| Mở hàng đợi và ra quyết định · UC-07 | — | — | — | Cần đồng thời `data_admin` và `approval:decide` |
| Giám sát Agent và Đánh giá | — | — | — | Có theo role `data_admin` |

Hàng phân tích kinh doanh mô tả phạm vi thực thi. Ví dụ, Nhân sự có thể dùng hỏi đáp cho dữ liệu nhân sự được cấp quyền. Phân tích nguyên nhân kinh doanh cần dữ liệu nghiệp vụ phù hợp. Quyền bấm duyệt áp dụng cho quyết định chi phí. Khi lượt tiếp tục, tập dữ liệu được chạy vẫn theo quyền của người gửi yêu cầu. [Quyền điều hướng](../../frontend/src/app/router.tsx) · [Quyền báo cáo](../../backend/src/analytics_backend/agents/business_report/policy.py) · [Quyền phê duyệt](../../backend/src/analytics_backend/approvals/decisions.py)

### Vai trò, phạm vi dữ liệu và scope MCP

| Vai trò | Quyền dữ liệu và điều kiện | Use case tiêu biểu |
| --- | --- | --- |
| `marketing_analyst` | `data:read`, nghiệp vụ toàn quốc. Có thể dùng một số định danh để join/tổng hợp theo chính sách. Số điện thoại, email và địa chỉ khách hàng bị chặn. MCP suy ra `schema:read`, `data:read`. | UC-01, UC-02, UC-03, UC-04, UC-05, UC-06, UC-07, UC-08, UC-09, UC-11 |
| `regional_manager` | `data:read`, lọc dòng theo Bắc, Trung hoặc Nam đã gán. Truy vấn SQL yêu cầu ngoài vùng bị chặn theo policy. MCP suy ra `schema:read`, `data:read`. | Các UC phân tích như Marketing, trong vùng được gán |
| `hr_staff` | `hr:read`, `hr:compensation:read` theo vai trò và quyền trường. Xem được dữ liệu nhân sự theo chính sách. Điện thoại/email nhân viên cần `hr:contact:read` và chỉ trả dạng che (tài khoản HR seed đã được cấp scope này để demo masking). MCP suy ra `schema:read`, `data:read`; `data:sensitive` nếu được cấp cũng không tự mở các cột bị chặn. | UC-01, UC-02, UC-04, UC-08, UC-09 trong phạm vi tương ứng |
| `data_admin` | Quản trị metadata, kho tri thức và phê duyệt. Tài khoản seed có `knowledge:write`, `approval:decide`. MCP theo role có `schema:read`, phù hợp để đọc metadata và resource. | UC-02 quản trị, UC-07 ra quyết định, UC-08, UC-09 metadata, Giám sát Agent, Đánh giá |

Scope MCP kiểm soát việc gọi tool. Ví dụ, `schema:read` dùng để khám phá metadata và resource, còn `data:read` cần cho `explain_query`, `run_query` và `sample_rows`. Kết quả truy vấn vẫn qua quyền theo dòng, cột và masking. Hiện tool metadata kiểm tra scope gọi rồi trả schema nghiệp vụ có gắn nhãn nhạy cảm. Việc lọc riêng danh sách bảng và cột metadata theo vai trò còn là điểm chênh với đặc tả. [RBAC và scope MCP](../../policies/rbac.yaml) · [Tài khoản seed](../../data/ingestion/seed_app.py) · [Tool metadata](../../db-tools/src/analytics_db_tools/mcp_tools.py)

## Sơ đồ use case

Các nút bo tròn biểu diễn mục tiêu người dùng. Đường nối biểu diễn tác nhân có thể tham gia. Đường nét đứt nối các bước tự động hoặc phát sinh theo trạng thái của lượt chạy. Khi chuyển sang UML, đặt các chức năng trong ranh giới **Việt Kết Analytics** và giữ tác nhân ở bên ngoài.

### Người dùng nghiệp vụ và chức năng chung

```mermaid
flowchart LR
    M["Chuyên viên Marketing"] --> U["Người dùng web"]
    R["Quản lý khu vực"] --> U
    H["Chuyên viên Nhân sự"] --> U
    A["Quản trị dữ liệu"] --> U
    subgraph WEB["Việt Kết Analytics"]
        AUTH(["Đăng nhập, chuyển tài khoản, đăng xuất"])
        SESSION(["Quản lý và tiếp tục hội thoại · UC-04"])
        MEMORY(["Quản lý sở thích cá nhân · UC-04"])
        CHAT(["Hỏi đáp và xem SQL · UC-01"])
        KNOW(["Tra định nghĩa và xem nguồn · UC-02"])
        CHART(["Xem biểu đồ và dẫn chứng · UC-03"])
        RCA(["Chỉnh kế hoạch và phân tích nguyên nhân · UC-05"])
        REVIEW(["Xem kết quả Reviewer · UC-06"])
        WAIT(["Theo dõi lượt chờ duyệt · UC-07"])
        GUARD(["Áp phạm vi và che dữ liệu · UC-08"])
        REPORT(["Tạo, xem, tải báo cáo · UC-11"])
    end
    U --- AUTH
    U --- SESSION
    U --- MEMORY
    U --- CHAT
    U --- KNOW
    M --- RCA
    R --- RCA
    M --- REPORT
    R --- REPORT
    CHAT -.-> CHART
    CHAT -.-> REVIEW
    CHAT -.-> GUARD
    CHAT -.-> WAIT
    RCA -.-> WAIT
    REPORT -.-> WAIT
```

### Quản trị và tích hợp

```mermaid
flowchart LR
    A["Quản trị dữ liệu"]
    K["Người được cấp knowledge:write"]
    E["Client MCP độc lập"]
    subgraph WEB["Việt Kết Analytics"]
        KNOW(["Xem và cập nhật tài liệu · UC-02"])
        EVENTS(["Tra nhật ký sự kiện · UC-02 và UC-11"])
        INDEX(["Lập chỉ mục và công bố phiên bản · UC-02"])
        APP(["Duyệt, từ chối, chọn phương án · UC-07"])
        OBS(["Xem trạng thái, lỗi và trace Agent"])
        EVAL(["Xem và so sánh snapshot đánh giá"])
        DB(["Khám phá metadata và gọi tool MCP · UC-09"])
    end
    A --- KNOW
    A --- EVENTS
    K --- KNOW
    K --- EVENTS
    A ---|"Kèm approval:decide"| APP
    A --- OBS
    A --- EVAL
    E ---|"Theo scope MCP"| DB
    KNOW -.-> INDEX
    DB -.-> OBS
```

Khi vẽ sơ đồ chi tiết, có thể giữ **Phê duyệt truy vấn** là use case mở rộng khi chi phí vượt ngưỡng. Với UC-09, dùng **Client MCP độc lập** làm tác nhân tích hợp. Phần **Giám sát Agent** hiển thị dấu vết của UC-09 trên web. Các thao tác mở tab, lọc và sắp xếp có thể nằm trong đặc tả luồng của use case tương ứng.

Xem thêm [đề xuất lịch sử phiên bản tri thức](../design/fix/KNOWLEDGE_VERSION_HISTORY_PROPOSAL.md).
