# Phụ thuộc giữa 10 Use Case trong Việt Kết Analytics

Tài liệu này mô tả quan hệ phụ thuộc thực tế trong nhánh hiện tại giữa 10 use case của hệ thống (**UC-01 đến UC-09 và UC-11**), giúp cả nhóm nắm rõ luồng gọi nhau khi phát triển, kiểm thử và trình bày bảo vệ. [Đặc tả gốc](../design/Nhom24_de_tai_09_analytics_agent.md) · [Chức năng và phân quyền](DEMO_USE_CASES_AND_PERMISSIONS.md)

## 1. Sơ đồ phụ thuộc tổng thể

```mermaid
flowchart TD
    subgraph FOUNDATION["Tầng nền tảng · Bảo mật, MCP & Kiểm soát chi phí"]
        UC08["UC-08 · Phân quyền RBAC & Che PII"]
        UC09["UC-09 · MCP Server (db-tools)"]
        UC07["UC-07 · Ước tính chi phí & Phê duyệt"]
    end

    subgraph CORE["Tầng lõi · Tri thức, Hỏi đáp & Ngữ cảnh"]
        UC02["UC-02 · Kho tri thức & RAG"]
        UC01["UC-01 · Text-to-SQL (LangGraph)"]
        UC04["UC-04 · Hội thoại nhiều lượt & Bộ nhớ"]
    end

    subgraph ANALYTICS["Tầng nâng cao · Trực quan, Thẩm định & Báo cáo"]
        UC03["UC-03 · Biểu đồ & Điểm đáng chú ý"]
        UC06["UC-06 · Reviewer thẩm định kết quả"]
        UC05["UC-05 · Phân tích nguyên nhân"]
        UC11["UC-11 · Báo cáo kinh doanh định kỳ"]
    end

    UC09 --> UC08
    UC09 --> UC07
    UC07 --> UC08

    UC01 --> UC08
    UC01 --> UC09
    UC01 --> UC07
    UC01 -.-> UC02
    UC01 -.-> UC04
    UC01 -.-> UC03
    UC01 -.-> UC06

    UC04 --> UC01
    UC04 --> UC08

    UC03 --> UC01
    UC06 --> UC01
    UC06 --> UC03
    UC06 --> UC08

    UC05 --> UC08
    UC05 --> UC09
    UC05 --> UC07

    UC11 --> UC08
    UC11 --> UC09
    UC11 --> UC07
    UC11 --> UC02
    UC11 --> UC03
```

> **Quy ước mũi tên:** Nét liền (`-->`) là phụ thuộc bắt buộc trong luồng vận hành chính; nét đứt (`-.->`) là tích hợp có công tắc cấu hình (feature flag) hoặc có cơ chế fallback an toàn khi tắt.

---

## 2. Ma trận phụ thuộc giữa các Use Case

| Use case | Phụ thuộc trực tiếp vào | Được sử dụng bởi | Điểm tích hợp chính trong mã nguồn |
| --- | --- | --- | --- |
| **UC-08** · Phân quyền & Che PII | *(Nền tảng độc lập — đọc `policies/rbac.yaml`)* | UC-01, UC-04, UC-05, UC-06, UC-07, UC-09, UC-11 | `ValidateSQLTool`, `scan_output`, `policies/rbac.yaml` |
| **UC-09** · MCP Server | UC-08, UC-07 | UC-01, UC-05, UC-11, Client MCP độc lập | `db-tools/src/analytics_db_tools/mcp_server.py`, `mcp_tools.py` |
| **UC-07** · Phê duyệt truy vấn tốn kém | UC-08 | UC-01, UC-05, UC-09, UC-11 | `backend/.../approvals/`, `ExplainQueryTool`, `CostAuthorization` |
| **UC-02** · Kho tri thức & RAG | UC-08 (lọc phạm vi nguồn theo vai trò) | UC-01, UC-11 | `backend/.../retrieval/`, `api/routes/knowledge.py` |
| **UC-01** · Hỏi đáp Text-to-SQL | UC-08, UC-09, UC-07; *(tùy chọn)* UC-02, UC-03, UC-04, UC-06 | UC-03, UC-04, UC-06 | `backend/.../agents/text_to_sql/graph.py`, `nodes.py` |
| **UC-03** · Biểu đồ & Dẫn chứng | UC-01 (nhận bảng kết quả & câu hỏi), UC-08 (không lộ PII vào insight) | UC-01, UC-06, UC-11 | `backend/.../agents/insights/` |
| **UC-04** · Hội thoại & Bộ nhớ cá nhân | UC-01 (chèn ngữ cảnh & sở thích vào luồng hỏi đáp), UC-08 (cô lập theo tài khoản) | UC-01 | `backend/.../memories/` (`preferences.py`, `compaction.py`, `analysis_state.py`) |
| **UC-05** · Phân tích nguyên nhân | UC-08, UC-09, UC-07 | *(Luồng độc lập từ kết quả chat)* | `backend/.../agents/root_cause/` |
| **UC-06** · Reviewer thẩm định | UC-01, UC-03, UC-08 (dùng lại validator khi kiểm tra/sửa SQL) | UC-01 | `backend/.../agents/reviewer/` |
| **UC-11** · Báo cáo kinh doanh định kỳ | UC-08, UC-09, UC-07, UC-02 (nhật ký sự kiện), UC-03 (spec biểu đồ) | *(Luồng báo cáo độc lập)* | `backend/.../agents/business_report/` |

---

## 3. Chi tiết quan hệ phụ thuộc từng Use Case

### Tầng nền tảng (mọi luồng phân tích đều đi qua)

- **UC-08 (Phân quyền & Che PII) — Nền tảng bảo mật xuyên suốt:**
  - Là lớp bảo vệ bắt buộc trước và sau khi thực thi SQL: mọi truy vấn từ **UC-01**, **UC-05**, **UC-06**, **UC-07**, **UC-09**, **UC-11** đều qua `ValidateSQLTool` để viết lại lọc vùng (`regional_manager`), chặn cột cấm (`customers.phone/email/address`, `employees.salary` ngoài HR) và áp biểu thức che (`hr:contact:read`).
  - Đầu ra văn bản và trace đều qua `scan_output` / `safe_trace`. Không thể tắt hoặc bỏ qua bằng prompt hay phê duyệt của quản trị viên.

- **UC-09 (MCP Server `db-tools`) — Cổng thực thi CSDL chuẩn hóa:**
  - Bọc 5 tool (`list_tables`, `describe_table`, `explain_query`, `run_query`, `sample_rows`) và 2 resource (`dictionary://tables`, `metrics://definitions`).
  - **Phụ thuộc UC-08 và UC-07:** MCP server tự kiểm tra scope (`schema:read`, `data:read`, `data:sensitive`), gọi `ValidateSQLTool` (UC-08) và kiểm tra ngưỡng chi phí (UC-07) độc lập với Agent, đảm bảo client bên ngoài không thể vượt rào.
  - Khi bật `MCP_EXECUTOR_ENABLED=true`, toàn bộ truy vấn của **UC-01**, **UC-05**, **UC-11** đều đi qua MCP client thay vì gọi DB trực tiếp.

- **UC-07 (Ước tính chi phí & Phê duyệt truy vấn tốn kém):**
  - **Phụ thuộc UC-08:** Chỉ chạy `EXPLAIN` sau khi SQL đã hợp lệ về RBAC; khi quản trị viên bấm duyệt, lượt tiếp tục chạy bằng đúng quyền dữ liệu của người hỏi gốc (không nâng quyền theo admin).
  - **Được dùng chung bởi UC-01, UC-05, UC-11:** Bất kỳ truy vấn nào vượt `UC07_COST_THRESHOLD` hoặc `UC07_SCAN_ROWS_THRESHOLD` đều tạm dừng ở trạng thái `waiting_approval`, lưu checkpoint và tiếp tục đúng SQL đã ký hash sau khi được duyệt.

### Tầng lõi hỏi đáp & tri thức

- **UC-02 (Kho tri thức & RAG):**
  - Lưu tài liệu định nghĩa chỉ số, quy tắc join, bảng/cột và **nhật ký sự kiện kinh doanh** trong database `analytics_rag`, quản lý phiên bản (`active` / lịch sử phiên bản) và lập chỉ mục bất đồng bộ.
  - **Cung cấp cho UC-01:** Cung cấp ngữ cảnh nghiệp vụ cho bước sinh SQL và trả lời trực tiếp câu hỏi định nghĩa có trích dẫn nguồn (`semantic_answer`). Khi tắt `UC02_ENABLED=false`, UC-01 vẫn chạy được dựa trên schema.
  - **Cung cấp cho UC-11:** Cung cấp truy xuất nhật ký sự kiện kinh doanh (`business_events`, ví dụ `EV002`) để giải thích biến động KPI trong báo cáo.

- **UC-01 (Text-to-SQL — Luồng điều phối trung tâm):**
  - Là đồ thị LangGraph điều phối chính của màn hình **Hỏi đáp**: `route_request` → (`semantic_answer` từ **UC-02** hoặc `parse_intent` → `generate_sql` → `validate_sql` của **UC-08** → `execute_sql` qua **UC-09** & **UC-07** → `format_output` của **UC-03** → `review_answer` của **UC-06** → `compose_answer`).
  - Nếu câu hỏi nối tiếp hoặc thay đổi sở thích, UC-01 đọc/ghi ngữ cảnh và bộ nhớ từ **UC-04**.

- **UC-04 (Hội thoại nhiều lượt & Bộ nhớ cá nhân):**
  - **Phụ thuộc UC-01 & UC-08:** Hoạt động như lớp quản lý trạng thái phiên (`session_memory`, tóm tắt ngữ cảnh khi vượt ngân sách token `UC04_INPUT_BUDGET`) và sở thích cá nhân (`user_memories`, cô lập hoàn toàn theo `user_id`).
  - Tiêm ngữ cảnh phiên trước và sở thích mặc định (ví dụ `display_unit`) vào bước lập kế hoạch lượt hỏi và bước diễn đạt câu trả lời của **UC-01**.

### Tầng trực quan hóa, thẩm định & phân tích chuyên sâu

- **UC-03 (Biểu đồ & Điểm đáng chú ý có dẫn chứng):**
  - **Phụ thuộc UC-01:** Nhận bảng kết quả SQL đã thực thi để chọn loại biểu đồ phù hợp (đường, cột, tròn, phân tán, số đơn) và sinh nhận xét gắn dẫn chứng đối chiếu trực tiếp với các ô dữ liệu.
  - **Được dùng bởi UC-06 & UC-11:** Biểu đồ/nhận xét của UC-03 được **UC-06** kiểm tra độ nhất quán, và spec biểu đồ được tái sử dụng trong **UC-11** để render SVG/HTML.

- **UC-06 (Reviewer thẩm định kết quả):**
  - **Phụ thuộc UC-01, UC-03, UC-08:** Chạy ở node `review_answer` ngay sau khi UC-01 thực thi SQL và UC-03 tạo biểu đồ/nhận xét (bật bằng `UC06_REVIEWER_ENABLED=true`).
  - Kiểm tra rủi ro cộng trùng fan-out, thiếu bộ lọc, sai lệch số liệu giữa nhận xét và bảng; khi trả `request_changes`, vòng lặp quay lại bước sinh/sửa SQL của **UC-01** (vẫn đi qua **UC-08** và có giới hạn số lần thử lại).

- **UC-05 (Phân tích nguyên nhân — Root Cause Analysis):**
  - **Phụ thuộc UC-08, UC-09, UC-07:** Dùng chung lớp kiểm tra phân quyền, MCP executor và cổng phê duyệt chi phí cho từng bước truy vấn phân rã theo chiều.
  - Có thể khởi chạy trực tiếp từ một kết quả hỏi đáp (UC-01) trên giao diện, nhưng engine thực thi (`agents/root_cause/`) chạy độc lập theo kế hoạch người dùng duyệt, tự đối soát đóng góp và hỗ trợ lưu checkpoint.

- **UC-11 (Báo cáo kinh doanh định kỳ tự động):**
  - **Phụ thuộc rộng nhất (UC-08, UC-09, UC-07, UC-02, UC-03):**
    - Kiểm tra phạm vi vùng theo vai trò (**UC-08**).
    - Truy vấn KPI kỳ hiện tại / kỳ trước / cùng kỳ qua MCP (**UC-09**) và chịu kiểm soát chi phí (**UC-07**).
    - Truy xuất nhật ký sự kiện kinh doanh (**UC-02**) để giải thích biến động có bằng chứng `event_refs`.
    - Tái sử dụng đặc tả biểu đồ (**UC-03**) để sinh SVG và xuất tệp HTML an toàn.

---

## 4. Thứ tự kiểm thử & gỡ lỗi theo chiều phụ thuộc

Khi có thay đổi lớn hoặc kiểm tra tích hợp toàn hệ thống, nên xác minh theo thứ tự từ dưới lên để cô lập lỗi nhanh:

1. **Nền tảng bảo mật & thực thi:** **UC-08** (`test_uc08_policy.py`) → **UC-09** (`test_uc08_mcp_integration.py`, `mcp_client_demo.py`) → **UC-07** (`test_uc07_postgres.py`).
2. **Tri thức & hỏi đáp lõi:** **UC-02** (index & retrieval) → **UC-01** (Text-to-SQL) → **UC-04** (hội thoại nối tiếp & bộ nhớ).
3. **Tầng phân tích & xuất bản:** **UC-03** (biểu đồ & dẫn chứng) → **UC-06** (Reviewer) → **UC-05** (phân tích nguyên nhân) → **UC-11** (báo cáo định kỳ & HTML).
