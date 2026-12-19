# Đề xuất lịch sử phiên bản tri thức

## Quyết định đề xuất

Khi chọn **Dùng lại v3** trong lịch sử, giữ **Bản mới nhất v5** và chuyển **Đang dùng** từ v5 về **v3** sau khi công bố thành công. Lịch sử tài liệu vẫn là v1–v5. Quyết định kích hoạt được ghi riêng, nên vẫn xem được ai chọn v3, lúc nào và vì sao.

Ý tưởng tạo v6 trước đây coi thao tác này là một lần **sao chép nội dung v3 thành bản sửa mới**. Cách đó đi cùng cơ chế hiện tại vốn tạo bản mới mỗi khi lưu nội dung. Với mục tiêu đổi phiên bản Agent đang sử dụng, việc chọn lại chính v3 khớp hơn với ý nghĩa của hai nhãn trên giao diện. Hệ thống có thể tạo một **release kho tri thức** mới để công bố lựa chọn đó. Release là ảnh chụp chỉ mục của cả kho, còn v3 và v5 là phiên bản của một tài liệu.

## Hai phiên bản đang hiển thị

| Nhãn | Ý nghĩa hiện tại |
| --- | --- |
| **Bản mới nhất** | Phiên bản có số lớn nhất của tài liệu, kể cả bản vừa lưu đang chờ lập chỉ mục hoặc bản lập chỉ mục lỗi. Hộp **Xem / Sửa** mở nội dung của bản này. |
| **Đang dùng** | Phiên bản của tài liệu đang hoạt động và có đủ chỉ mục tương thích trong release tri thức đã công bố. Agent dùng release này cho truy xuất sau khi được công bố. |
| **Đã đồng bộ** | Bản mới nhất và bản đang dùng trùng nhau. |

Trong ảnh, **Khách hàng hoạt động** có **Bản mới nhất v5**, **Đang dùng v5** và **Đã đồng bộ**. PostgreSQL local đã được đối chiếu và có các bản **v1 đến v5**, với **v5** đang hoạt động tại thời điểm kiểm tra. Các tài liệu khác trong ảnh đang dùng **v1**. [Cách API xác định hai phiên bản](../../../backend/src/analytics_backend/api/routes/knowledge.py#L81) · [Cách UI hiển thị](../../../frontend/src/features/knowledge/KnowledgePage.tsx#L260)

Ví dụ, sau khi lưu **v6**, giao diện có thể hiện **Bản mới nhất v6 · Đang dùng v5**. Khi worker lập chỉ mục và công bố v6 thành công, hai nhãn đều thành v6. Nếu job lỗi, v5 vẫn phục vụ truy xuất và quản trị viên có thể bấm **Thử lại lập chỉ mục**. Phần **Nguồn** trong chat có thể hiện phiên bản đã trích ở lượt đó. [Quy trình công bố release](../../../backend/src/analytics_backend/retrieval/index_worker.py#L60) · [Nguồn trong chat](../../../frontend/src/components/analysis.tsx#L579)

Hiện giao diện và API danh sách chỉ trả **một dòng mới nhất cho mỗi tài liệu**, kèm số phiên bản đang dùng. Hộp **Chi tiết tài liệu** chưa có danh sách bản cũ. Bước **Xem lại thay đổi** cho xem nội dung trước/sau của lần chỉnh sửa đang làm. Trong DB, mỗi phiên bản là một bản ghi `documents` với cùng `source_ref` và `version` khác nhau. Có thể tận dụng dữ liệu đó để thêm lịch sử. [Danh sách tài liệu](../../../backend/src/analytics_backend/api/routes/knowledge.py#L81) · [Lược đồ RAG](../../../data/sql/analytics_rag.sql#L4)

## Vị trí và thao tác đề xuất

Đặt tab **Lịch sử phiên bản** cạnh **Chi tiết** trong hộp **Xem / Sửa**. Khi hai phiên bản khác nhau, hiển thị **Xem bản đang dùng** và **Xem bản mới nhất** để người quản trị mở đúng nội dung.

| Thao tác | Thông tin cần thấy |
| --- | --- |
| **Mở Lịch sử phiên bản** | Danh sách mới nhất trước, có số phiên bản, thời điểm tạo, trạng thái lập chỉ mục, nhãn **Đang dùng** và **Mới nhất**. Nếu bản cũ từng được công bố và có bằng chứng, hiện **Bản đã thay thế**. |
| **Xem phiên bản** | Mở toàn bộ nội dung và các trường tên tài liệu, tên gọi khác, trạng thái nguồn của đúng phiên bản. Bản lịch sử mở ở chế độ chỉ đọc. |
| **So sánh hai phiên bản** | Mặc định chọn **Đang dùng** và **Mới nhất** khi khác nhau. Nếu hai nhãn trùng nhau, có thể chọn bản trước đó. Hiển thị dòng thêm/xóa và các trường metadata đã đổi. Ví dụ đổi `90 ngày` thành `60 ngày`. |
| **Mở nguồn từ chat** | Có thể thêm đường dẫn mở đúng bản đã được trích dẫn cho tài khoản được phép xem lịch sử. Câu trả lời đã lưu vẫn giữ thông tin trích dẫn của lượt đó. |
| **Dùng lại phiên bản** | Chọn bản cũ từng được công bố, xem khác biệt với bản đang dùng, nhập lý do và xác nhận. Hộp xác nhận nêu rõ **Bản mới nhất vẫn là v5, Agent sẽ chuyển từ v5 sang v3**. Sau khi hoàn tất, dùng cùng thao tác trên v5 để chuyển lại. |
| **Sửa nội dung** | Khi dùng bản cũ, chọn rõ **Sửa từ bản đang dùng v3** hoặc **Sửa từ bản mới nhất v5**. Một lần lưu có thay đổi nội dung sẽ tạo v6 và ghi phiên bản gốc dùng để sửa. Khi v6 công bố thành công, v6 trở thành bản đang dùng. |

### Trạng thái hiển thị

Hai nhãn khác nhau có thể là lựa chọn có chủ đích hoặc do công bố còn chờ. Giao diện cần lấy nguyên nhân từ thao tác/job cụ thể để hiển thị trạng thái.

| Tình huống | Bản mới nhất | Đang dùng | Trạng thái hiển thị |
| --- | --- | --- | --- |
| v5 đã công bố, chưa có yêu cầu mới | v5 | v5 | **Đã đồng bộ** |
| Đã yêu cầu dùng lại v3, đang chuẩn bị công bố | v5 | v5 | **Đang chuyển sang v3** |
| Dùng lại v3 thành công | v5 | v3 | **Đang dùng bản cũ theo lựa chọn** |
| Yêu cầu dùng lại v3 thất bại khi v5 đang dùng | v5 | v5 | **Chuyển sang v3 thất bại** · mở chi tiết hoặc thử lại |
| Đã lưu sửa đổi v6 trong lúc đang dùng v3 | v6 | v3 | **v6 đang chờ lập chỉ mục** |
| v6 công bố thành công | v6 | v6 | **Đã đồng bộ** |

## Quyền và dữ liệu cần dùng khi triển khai

- Lịch sử, so sánh và dùng lại phiên bản dùng cùng quyền quản trị tri thức hiện tại, tức `data_admin` hoặc `knowledge:write`. Kiểm tra quyền ở API. Người dùng nghiệp vụ vẫn xem trích dẫn của lượt mình theo quyền truy xuất. [Quyền trang](../../../frontend/src/app/auth.tsx#L89) · [Quyền API](../../../backend/src/analytics_backend/api/routes/knowledge.py#L24)
- Nhóm lịch sử theo `source_ref` và dùng `documents.id` để mở đúng phiên bản. Dùng `created_at` làm ngày tạo bản vì `updated_at` có thể đổi khi công bố. Lưu riêng sự kiện kích hoạt gồm bản trước, bản đích, người yêu cầu, lý do, thời điểm, kết quả và release đã công bố. Các bản cũ có thể để trống người sửa hoặc lý do nếu thiếu dữ liệu. Một phiên bản có thể xuất hiện trong nhiều lần kích hoạt. [Lược đồ tài liệu, job và release](../../../data/sql/analytics_rag.sql#L4)
- Khi chuyển v5 → v3, xây dựng **release mới từ release hiện hành** và thay riêng chỉ mục của tài liệu này bằng chỉ mục v3. Ưu tiên dùng lại embedding nếu đúng nội dung, model và số chiều. Nếu thiếu vector tương thích, lập chỉ mục lại v3. Chỉ chuyển bản đang dùng cùng lúc công bố release đã sẵn sàng. Trong thời gian chờ hoặc nếu lỗi, truy xuất vẫn dùng v5. Cách này giữ các cập nhật của những tài liệu khác trong release hiện hành. [Cách worker công bố chỉ mục](../../../backend/src/analytics_backend/retrieval/index_worker.py#L60)
- Luồng **Dùng lại** cần yêu cầu kích hoạt riêng. Worker hiện hủy job của một bản thấp hơn bản đang hoạt động để tránh job cũ ghi đè bản mới. Giữ kiểm tra đó cho lần sửa thông thường và chỉ cho phép hạ phiên bản khi có yêu cầu kích hoạt hợp lệ. Khi xác nhận, đối chiếu cả phiên bản mới nhất lẫn bản đang dùng đã hiển thị, xử lý lần gửi lặp và báo xung đột nếu tài liệu có thao tác đang chờ hoặc trạng thái đã đổi. Khi sửa tiếp từ v3, backend cần biết **bản gốc là v3** và cấp số từ bản mới nhất, nên số kế tiếp vẫn là v6. [Kiểm tra xung đột khi sửa](../../../backend/src/analytics_backend/api/routes/knowledge.py#L179) · [Kiểm tra job cũ](../../../backend/src/analytics_backend/retrieval/index_worker.py#L62)

## Use case bổ sung cho sơ đồ quản trị

```mermaid
flowchart LR
    A["Quản trị dữ liệu hoặc người có knowledge:write"]
    subgraph WEB["Chi tiết tài liệu tri thức · Đề xuất"]
        H(["Xem lịch sử phiên bản"])
        V(["Mở nội dung một phiên bản"])
        D(["So sánh hai phiên bản"])
        R(["Dùng lại một phiên bản đã có"])
        P(["Công bố release sử dụng phiên bản đã chọn"])
    end
    A --- H
    A --- V
    A --- D
    A --- R
    R -.-> P
```

## Ca nghiệm thu đề xuất

1. Mở lịch sử **Khách hàng hoạt động**, xem v1–v5, mở nội dung v3 và so sánh với v5.
2. Chọn **Dùng lại v3**. Sau công bố, kiểm tra **Bản mới nhất v5 · Đang dùng v3**, lịch sử tài liệu vẫn có năm bản và nhật ký kích hoạt ghi v5 → v3. Hỏi lại trong chat mới và kiểm tra citation v3 khi Agent trích tài liệu. Kiểm tra một tài liệu khác vẫn dùng đúng bản đang có.
3. Chọn dùng lại v5. Sau công bố, kiểm tra **Bản mới nhất v5 · Đang dùng v5**. Trong ca lỗi công bố hoặc yêu cầu trùng, xác nhận lượt đang dùng vẫn nhất quán và quyết định được ghi đúng.
4. Ở ca đang dùng v3, chọn sửa từ v3 và lưu nội dung có thay đổi. Kiểm tra v6 ghi nguồn sửa từ v3, v3 vẫn dùng trong khi chờ, rồi chuyển sang v6 sau khi công bố.

Xem thêm [danh mục chức năng và phân quyền](../../knowledge/DEMO_USE_CASES_AND_PERMISSIONS.md).
