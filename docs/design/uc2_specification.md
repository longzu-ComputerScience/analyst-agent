# 1. Đặc tả Use Case UC-02

## 1.1 Thông tin chung

| Thuộc tính | Nội dung |
|---|---|
| Mã | UC-02 |
| Tên | Semantic layer: hiểu đúng bảng, cột và định nghĩa chỉ số |
| Mảng kiến thức | K3 — RAG |
| Tác nhân chính | Nhân viên nghiệp vụ sử dụng Analytics Agent |
| Tác nhân hỗ trợ | Analytics Agent, kho tri thức, worker indexing, quản trị dữ liệu |
| Mục tiêu | Chuyển thuật ngữ nghiệp vụ thành định nghĩa, bảng/cột, bộ lọc và đường join có căn cứ để agent dùng khi trả lời hoặc sinh SQL |
| Tiền điều kiện | Kho tri thức đã có ít nhất một release được publish; người dùng có quyền truy cập dữ liệu tương ứng |
| Hậu điều kiện | Agent trả lời dựa trên các chunk liên quan, kèm citation hợp lệ; hoặc yêu cầu làm rõ/ thông báo chưa có định nghĩa |

## 1.2 Mô tả

Câu hỏi nghiệp vụ thường dùng thuật ngữ không xuất hiện trực tiếp trong schema, ví dụ “giá trị giao dịch thuần”, “khách hàng hoạt động”, “đơn thành công”. Agent cần truy xuất kho tri thức để xác định định nghĩa, bảng, cột, giá trị lọc và đường join đúng trước khi sinh SQL. Người dùng cũng có thể hỏi trực tiếp cách một chỉ số được tính.

## 1.3 Tác nhân và trách nhiệm

- **Người dùng nghiệp vụ:** đặt câu hỏi; cung cấp thông tin bổ sung khi thuật ngữ mơ hồ.
- **Agent:** phân tích ý định, truy xuất semantic layer, tổng hợp ngữ cảnh và chuyển cho bước sinh SQL hoặc trả lời định nghĩa.
- **Retrieval service:** thực hiện tìm kiếm chính xác theo tên/alias và tìm kiếm ngữ nghĩa; áp dụng bộ lọc quyền và phiên bản.
- **Worker indexer:** tạo chunk/embedding và publish release hoàn chỉnh.
- **Data admin:** cập nhật từ điển, metric, join rule; yêu cầu index lại; theo dõi trạng thái job.

## 1.4 Luồng chính — câu hỏi cần định nghĩa để sinh SQL

1. Người dùng nhập câu hỏi nghiệp vụ.
2. Agent xác định thuật ngữ, metric, dimension, bộ lọc và khoảng thời gian có liên quan.
3. Agent gọi retrieval với từ khóa, aliases và ngữ cảnh câu hỏi.
4. Retrieval kết hợp tìm chính xác và tìm kiếm ngữ nghĩa trên release đang hoạt động.
5. Retrieval lọc theo quyền, trả về các chunk phù hợp gồm `chunk_id`, nội dung, metadata và version.
6. Agent kiểm tra độ đầy đủ và tính nhất quán của các định nghĩa.
7. Agent đưa metric, bảng/cột, filter và join rule vào ngữ cảnh sinh SQL.
8. SQL được chuyển qua quy trình kiểm tra và thực thi của UC-01; UC-02 không tự thực thi SQL.
9. Câu trả lời hiển thị chỉ số/định nghĩa đã dùng và citation tới `metric_id` hoặc `table.column`.

## 1.5 Luồng thay thế và ngoại lệ

### A1 — Người dùng hỏi trực tiếp định nghĩa metric

1. Người dùng hỏi “Khách hàng hoạt động được tính thế nào?”.
2. Agent truy xuất metric theo tên hoặc alias.
3. Agent trả lời công thức, phạm vi trạng thái, mốc thời gian và lưu ý nghiệp vụ.
4. Câu trả lời kèm citation đến metric trong kho tri thức.

### A2 — Tìm kiếm theo tên gọi khác

1. Người dùng dùng alias, ví dụ “giá trị giao dịch ròng”.
2. Hybrid retrieval khớp alias với metric chuẩn “giá trị giao dịch thuần”.
3. Agent dùng định nghĩa chuẩn, đồng thời nêu tên metric đã được ánh xạ.

### A3 — Thuật ngữ không tồn tại

1. Retrieval không tìm được định nghĩa đủ tin cậy.
2. Agent không tự đặt công thức hoặc tự suy diễn bảng/cột.
3. Agent thông báo chưa có định nghĩa trong từ điển và hỏi người dùng cung cấp/ xác nhận thuật ngữ hoặc chuyển quản trị dữ liệu bổ sung.

### A4 — Có nhiều định nghĩa hoặc kết quả mâu thuẫn

1. Retrieval trả về nhiều chunk có thể áp dụng.
2. Agent kiểm tra phạm vi, version, trạng thái active và nguồn.
3. Nếu không thể xác định duy nhất, agent yêu cầu làm rõ; không tự chọn công thức tùy ý.

### A5 — Tài liệu đang được cập nhật/index

1. Admin cập nhật document và tạo index job.
2. Retrieval tiếp tục dùng release hoàn chỉnh gần nhất.
3. Chỉ sau khi worker tạo đủ chunk/embedding và publish release, truy vấn mới dùng release mới.

### A6 — Chunk bị giới hạn quyền

1. Retrieval loại bỏ chunk người dùng không được phép xem.
2. Agent chỉ sử dụng phần tri thức được phép.
3. Nếu thiếu thông tin để trả lời, agent báo không đủ căn cứ thay vì bỏ qua kiểm soát.

## 1.6 Quy tắc nghiệp vụ

- Một metric phải có tên chuẩn, aliases, công thức nghiệp vụ, SQL mẫu và lưu ý.
- Mỗi định nghĩa metric cần làm rõ tập trạng thái, phạm vi thời gian và grain tính toán.
- Đường join cần chỉ rõ quan hệ và cảnh báo nguy cơ nhân bản dòng/đếm trùng.
- Không tự tạo công thức cho thuật ngữ không có trong từ điển.
- Câu trả lời và SQL cần ghi rõ metric nào đã dùng và nguồn chunk/citation.
- Retrieval chỉ dùng knowledge release hoàn chỉnh; không dùng index đang xây dở.
- Khi tài liệu đổi, chỉ index lại tài liệu đã đổi; bản mới chỉ có hiệu lực sau publish.
- Dữ liệu tri thức được lọc theo quyền; không xem citation là cơ chế vượt quyền.

## 1.7 Phạm vi UC-02

**Trong phạm vi:** từ điển bảng/cột; định nghĩa metric; aliases; join rules; few-shot examples; ingestion/chunking/embedding/retrieval; citation; cập nhật và reindex tri thức.

**Ngoài phạm vi:** sinh SQL và tự sửa SQL (UC-01); reviewer kiểm tra kết luận/SQL (UC-06); phân quyền tổng thể và masking (UC-08). UC-02 phải tích hợp với các phần này nhưng không thay thế trách nhiệm của chúng.

# 2. Yêu cầu hệ thống UC-02

## 2.1 Yêu cầu chức năng

| ID | Yêu cầu | Mô tả | Mức |
|---|---|---|---|
| FR-02-01 | Quản lý tài liệu tri thức | Lưu tài liệu nguồn và metadata, version, trạng thái active | Must |
| FR-02-02 | Ingestion | Nhận tài liệu từ từ điển dữ liệu, metric, join rule và examples | Must |
| FR-02-03 | Semantic chunking | Chia theo đơn vị nghĩa: một bảng, cột quan trọng, metric hoặc ví dụ là một chunk | Must |
| FR-02-04 | Embedding | Sinh vector cho chunk bằng embedding model đã thống nhất | Must |
| FR-02-05 | Vector store | Lưu embedding và metadata liên quan; bảo đảm dimension khớp model | Must |
| FR-02-06 | Hybrid retrieval | Kết hợp tìm kiếm ngữ nghĩa với exact search theo tên metric và aliases | Must |
| FR-02-07 | Metadata filtering | Hỗ trợ lọc theo `doc_type`, `table`, `metric_name`, `aliases`, `sensitivity` và quyền | Must |
| FR-02-08 | Trả kết quả retrieval | Trả chunk ID, nội dung, metadata, version và thông tin citation | Must |
| FR-02-09 | Citation | Trả lời/SQL nêu metric đã dùng và citation tới `metric_id` hoặc `table.column` | Must |
| FR-02-10 | Không bịa định nghĩa | Khi không có thuật ngữ trong từ điển, yêu cầu làm rõ hoặc báo chưa có định nghĩa | Must |
| FR-02-11 | Reindex có chọn lọc | Chỉ index lại tài liệu đã thay đổi | Must |
| FR-02-12 | Publish release | Retrieval chỉ dùng knowledge release hoàn chỉnh | Must |
| FR-02-13 | Theo dõi index job | Lưu trạng thái, version nguồn và lỗi an toàn của job | Should |
| FR-02-14 | Quản trị tri thức | Cho phép người có quyền xem/cập nhật tài liệu, yêu cầu reindex và xem trạng thái | Should |

## 2.2 Yêu cầu phi chức năng

| ID | Yêu cầu | Diễn giải/kiểm tra |
|---|---|---|
| NFR-02-01 | Tính đúng đắn | Metric, aliases, bảng/cột, filter và join path phải có nguồn rõ ràng |
| NFR-02-02 | Tính truy vết | Mỗi kết quả retrieval phải truy ngược được document, chunk và version |
| NFR-02-03 | Nhất quán phiên bản | Không trộn chunk/embedding của các release không tương thích |
| NFR-02-04 | Bảo mật | Retrieval lọc theo quyền và sensitivity; API quản trị kiểm tra quyền ở backend |
| NFR-02-05 | Khả năng cập nhật | Tài liệu thay đổi có thể index lại độc lập |
| NFR-02-06 | Khả năng mở rộng | Có thể thêm metric, bảng, aliases và examples mà không thiết kế lại toàn bộ pipeline |
| NFR-02-07 | Khả năng đánh giá | Có tập câu hỏi chuẩn và script đo Recall@5, citation validity, execution accuracy |
| NFR-02-08 | An toàn lỗi | Không trả stack trace, connection string hoặc exception thô cho người dùng |

## 2.3 Tiêu chí chấp nhận bắt buộc

1. **Recall@5 ≥ 0,85** trên ít nhất 15 câu hỏi có đáp án là chunk định nghĩa đúng.
2. Trên các câu hỏi trong bộ chuẩn phụ thuộc định nghĩa metric, execution accuracy khi bật semantic layer cao hơn khi tắt **ít nhất 15 điểm phần trăm**; báo cáo cả hai số.
3. **100% citation hợp lệ:** `metric_id` hoặc `table.column` được trích phải tồn tại trong kho tri thức; có validator tự kiểm tra.
4. Với thuật ngữ không có trong từ điển (ví dụ NPS), agent thông báo chưa có định nghĩa và hỏi lại; không tự đặt công thức.
5. Sau khi sửa định nghĩa metric và index lại, câu trả lời tiếp theo dùng định nghĩa mới.
6. Chỉ index lại tài liệu đã thay đổi.

## 2.4 Ràng buộc tích hợp

- UC-02 cung cấp ngữ cảnh cho UC-01; không thay thế SQL validator hoặc quyền thực thi tại MCP/db-tools.
- Citation cần hiển thị ở câu trả lời/SQL, nhưng không được làm lộ nội dung người dùng không có quyền xem.
- `gold_sql` và kết quả chuẩn của bộ eval phải được giữ ngoài phạm vi truy cập của agent.

# 3. Kiến trúc UC-02

## 3.1 Vị trí trong hệ thống

Thiết kế tổng thể sử dụng ba database PostgreSQL độc lập trên cùng một PostgreSQL server:

| Database | Trách nhiệm liên quan |
|---|---|
| `vietket_analytics` | Dữ liệu nghiệp vụ nguồn |
| `analytics_app` | Session, run, checkpoint và trạng thái ứng dụng |
| `analytics_rag` | Tài liệu tri thức, chunks, embeddings, index jobs và knowledge releases |

UC-02 tập trung vào `analytics_rag`, đọc dữ liệu nguồn theo cơ chế nội bộ được cấp quyền khi cần xây dựng tri thức. Không đặt foreign key xuyên ba database.

## 3.2 Thành phần

- **Web UI:** hiển thị trang tri thức, biểu mẫu cập nhật và trạng thái index.
- **FastAPI:** tiếp nhận yêu cầu quản trị, xác minh quyền; giữ app pool và rag_admin pool riêng.
- **Worker LangGraph/background worker:** xử lý job index qua vòng claim riêng; không coi indexing là một run hội thoại.
- **Retrieval service / graph node:** đọc knowledge release và trả chunk phù hợp cho agent.
- **MCP db-tools:** cung cấp tài nguyên tri thức và truy vấn dữ liệu nghiệp vụ read-only theo policy.
- **PostgreSQL `analytics_rag`:** lưu documents, chunks, embeddings, index_jobs, knowledge_releases.

## 3.3 Nguyên tắc kết nối

- API không có credential truy cập `vietket_analytics`.
- `rag_admin` chỉ được cập nhật các bảng quản trị tri thức cần thiết và đọc metadata cần thiết; không phải DB owner.
- Worker có pool riêng cho `rag_reader` và `rag_indexer`.
- Graph agent chỉ đọc tri thức; không có tool cập nhật từ điển.
- Worker indexer dùng credential riêng và nguồn đọc nội bộ được cấp quyền.
- Pool connection phải tính theo tổng số process/service, không chỉ cấu hình của từng service.
- API ghi document version mới và index job trong cùng transaction RAG.
- Worker tạo chunks/embeddings; chỉ publish release sau khi hoàn tất.
- Retrieval dùng release hoàn chỉnh gần nhất trong thời gian release mới đang xây dựng.

## 3.4 Sơ đồ kiến trúc

```mermaid
flowchart LR
    U[Data Admin] --> UI[Web UI]
    UI --> API[FastAPI]
    API -->|rag_admin| RAG[(analytics_rag)]
    RAG --> JOB[index_jobs]
    JOB --> W[Indexer Worker]
    W -->|read source| SRC[(vietket_analytics)]
    W -->|write chunks and vectors| RAG
    W --> PUB[Publish knowledge release]
    Q[User question] --> AG[Analytics Agent]
    AG --> RET[Retrieval Service]
    RET -->|rag_reader| RAG
    RET --> CTX[Relevant chunks + citations]
    CTX --> AG
    AG --> SQL[UC-01 SQL generation and validation]
```

## 3.5 Ranh giới trách nhiệm

- UC-02 xác định **ý nghĩa dữ liệu** và cung cấp nguồn tri thức.
- UC-01 chịu trách nhiệm sinh SQL, validate và thực thi theo quy trình.
- UC-08/MCP chịu trách nhiệm thực thi quyền và masking.
- UC-06 chịu trách nhiệm reviewer.
- Eval của UC-02 đo chất lượng retrieval/citation và tác động của semantic layer tới execution accuracy.

# 4. Thiết kế dữ liệu và kho tri thức

## 4.1 Nội dung kho tri thức

Kho tri thức tối thiểu gồm:

1. **Data dictionary:** mô tả bảng/cột bằng tiếng Việt, kiểu dữ liệu, giá trị mẫu, ý nghĩa nghiệp vụ và cột nhạy cảm.
2. **Metric definitions:** tối thiểu 10 chỉ số; mỗi chỉ số có tên, aliases, công thức nghiệp vụ, SQL mẫu và lưu ý.
3. **Join rules:** đường join chuẩn, cardinality/grain và cảnh báo đếm trùng.
4. **Question-SQL examples:** ví dụ câu hỏi và SQL mẫu; không trộn với bộ câu hỏi chấm.
5. **Business events:** sự kiện kinh doanh có ngày tháng, phục vụ UC-11 khi phù hợp.

## 4.2 Metadata tối thiểu

| Field | Ý nghĩa | Ví dụ |
|---|---|---|
| `doc_type` | Loại tri thức | `table`, `column`, `metric`, `join_rule`, `example` |
| `table` | Bảng liên quan | `orders` |
| `metric_name` | Tên metric chuẩn | `Giá trị giao dịch thuần` |
| `aliases` | Tên gọi khác | `giá trị giao dịch ròng` |
| `sensitivity` | Phân loại nhạy cảm | `public`, `internal`, `restricted` |

Có thể bổ sung `document_id`, `chunk_id`, `source_ref`, `version`, `knowledge_version`, `valid_from`, `valid_to`, `owner`, `language`, `tags` để truy vết và quản trị.

## 4.3 Schema logic đề xuất trong analytics_rag

| Bảng | Trường chính đề xuất | Mục đích |
|---|---|---|
| `documents` | `id`, `doc_type`, `source_ref`, `content_hash`, `version`, `active` | Quản lý nguồn tri thức và phiên bản |
| `chunks` | `id`, `document_id`, `ordinal`, `content`, `metadata`, `version` | Lưu đơn vị nghĩa và metadata |
| `embeddings` | `chunk_id`, `model_id`, `dimension`, `embedding`, `knowledge_version` | Vector gắn với chunk và model |
| `index_jobs` | `id`, `document_id`, `state`, `source_version`, `error_safe` | Theo dõi reindex và lỗi |
| `knowledge_releases` | `version`, `state`, `published_at`, `source_schema_version` | Chỉ định phiên bản tri thức hoàn chỉnh được retrieval sử dụng |

Đây là schema logic từ thiết kế tổng thể; kiểu dữ liệu, khóa, index và quan hệ vật lý cần chốt khi chọn embedding model/vector store. Không đặt FK xuyên database.

## 4.4 Quy tắc metric

Mỗi metric nên được mô tả theo cấu trúc:

```yaml
metric_id: METRIC_ID
name: "Tên chỉ số chuẩn"
aliases:
  - "Tên gọi khác"
business_definition: "Mô tả nghiệp vụ"
formula: "Công thức ở mức nghiệp vụ"
source_tables:
  - table.column
filters:
  - "Điều kiện lọc có ý nghĩa"
time_basis: "Mốc thời gian ghi nhận"
grain: "Đơn vị tính"
sql_example: |
  SELECT ...
caveats:
  - "Trường hợp ngoại lệ"
owner: "Người/nhóm duyệt định nghĩa"
version: 1
```

### Ví dụ dựa trên tài liệu đề tài — cần được chủ sở hữu nghiệp vụ xác nhận trước khi dùng chính thức

- **GMV:** tổng `order_items.price` của các đơn đã giao thành công, gồm trạng thái `delivered` và đơn chuyển sang `returned` sau giao; không gồm phí vận chuyển; ghi nhận theo ngày mua đơn.
- **Giá trị giao dịch thuần:** GMV trừ số tiền hoàn hàng của các đơn thuộc cùng tập tính GMV, tính đến ngày chốt dữ liệu; mỗi khoản hoàn chỉ trừ một lần; đơn hủy trước giao không tính GMV.
- **Khách hàng hoạt động:** khách có ít nhất một đơn giao thành công và không hoàn toàn bộ trong 90 ngày tính đến ngày tham chiếu của câu hỏi/báo cáo.

Không được suy diễn các metric khác chỉ từ tên gọi. Cần công thức, phạm vi trạng thái, mốc thời gian, grain và SQL mẫu được duyệt.

## 4.5 Quy tắc join

Mỗi join rule cần ghi:
- Bảng trái/phải và cột khóa.
- Cardinality dự kiến (1:1, 1:N, N:1 hoặc N:N).
- Grain trước và sau join.
- Điều kiện join và filter bắt buộc.
- Bẫy đếm trùng; ví dụ một order có nhiều payment record.
- Ví dụ SQL kiểm chứng.

## 4.6 Embedding và vector

- `dimension` phải khớp embedding model đã chọn.
- Không trộn vector từ các model khác nhau trong cùng index.
- Lưu `model_id`, `dimension` và `knowledge_version`.
- pgvector là phương án đề xuất; chỉ tạo ANN index khi benchmark cho thấy cần.
- Việc đổi model thường cần tạo lại embedding tương ứng và quản lý version riêng.

# 5. Pipeline RAG

## 5.1 Tổng quan

Pipeline UC-02 theo thứ tự:

**Ingestion → Semantic chunking → Embedding → Vector store → Retrieval → Context assembly → Citation**

## 5.2 Ingestion

Nguồn đầu vào:
- Data dictionary của schema nghiệp vụ.
- Metric definitions.
- Join rules.
- Question-SQL examples.
- Business events nếu thuộc phạm vi tích hợp.

Khi nhận cập nhật:
1. Xác thực cấu trúc và quyền cập nhật.
2. Tính `content_hash`.
3. So sánh với version đang active.
4. Nếu không đổi nội dung, không tạo reindex không cần thiết.
5. Nếu có thay đổi, tạo document version mới và index job trong cùng transaction.

## 5.3 Semantic chunking

Chunk theo đơn vị nghĩa, không chia máy móc theo số token:
- Một bảng = một chunk mô tả bảng.
- Một cột quan trọng = một chunk mô tả cột.
- Một metric = một chunk độc lập.
- Một join rule = một chunk.
- Một ví dụ câu hỏi-SQL = một chunk.

Mỗi chunk mang metadata để lọc và truy xuất. Nếu nội dung quá dài, có thể chia nhỏ nhưng phải giữ liên kết về document gốc và không tách rời công thức khỏi điều kiện áp dụng.

## 5.4 Embedding và lưu trữ

1. Chọn embedding model.
2. Chốt dimension.
3. Sinh embedding cho từng chunk.
4. Lưu vector cùng `chunk_id`, `model_id`, `dimension`, `knowledge_version`.
5. Kiểm tra số chunk/vector và lỗi trước khi publish.

Không chốt kiểu `vector(N)` trong migration trước khi thống nhất model.

## 5.5 Hybrid retrieval

Retrieval kết hợp:
- Exact search theo tên metric chuẩn và aliases.
- Semantic similarity theo embedding.
- Metadata filters theo `doc_type`, `table`, `metric_name`, `sensitivity`.
- Bộ lọc quyền và knowledge release đang active.

Kết quả nên có:
`chunk_id`, `document_id`, `content`, `metadata`, `version`, `knowledge_version`, `score`, `citation_ref`.

Thứ hạng cuối cùng cần được đánh giá trên bộ câu hỏi chuẩn; không giả định một công thức trộn điểm là tối ưu trước khi benchmark.

## 5.6 Context assembly

Trước khi chuyển kết quả cho agent:
1. Loại chunk trùng lặp hoặc đã hết hiệu lực.
2. Kiểm tra các chunk metric/join rule có version tương thích.
3. Ưu tiên metric chính xác và aliases khớp.
4. Giữ citation và nguồn gốc.
5. Nếu kết quả mâu thuẫn hoặc thiếu định nghĩa, yêu cầu làm rõ thay vì tự tổng hợp công thức.

## 5.7 Citation

Citation trong câu trả lời/SQL phải trỏ tới:
- `metric_id` cho định nghĩa metric; hoặc
- `table.column` cho từ điển bảng/cột.

Validator kiểm tra ID/đường dẫn được trích có tồn tại trong kho tri thức. Citation không thay thế kiểm tra quyền truy cập.

## 5.8 Cập nhật và publish

- Worker claim `index_jobs` bằng cơ chế riêng.
- Job lưu `source_version`, state và `error_safe`.
- Worker tạo chunks/embeddings cho tài liệu đã đổi.
- Chỉ publish knowledge release khi mọi thành phần cần thiết hoàn tất.
- Retrieval tiếp tục dùng release hoàn chỉnh gần nhất khi job đang chạy.
- Khi sửa một metric, chỉ reindex tài liệu metric đó cùng các thành phần phụ thuộc thực sự cần cập nhật; không rebuild toàn bộ kho nếu không cần.

# 6. API và hợp đồng dữ liệu

> Các endpoint dưới đây là đề xuất triển khai dựa trên thiết kế tổng thể; cần nhóm chốt OpenAPI, auth và naming trước khi code.

## 6.1 Endpoint quản trị tri thức

| Method | Endpoint | Mục đích |
|---|---|---|
| GET | `/knowledge/documents` | Liệt kê tài liệu theo filter |
| POST | `/knowledge/documents` | Tạo tài liệu tri thức |
| PATCH | `/knowledge/documents/{id}` | Cập nhật tài liệu |
| POST | `/knowledge/reindex` | Tạo yêu cầu reindex |
| GET | `/knowledge/jobs/{id}` | Xem trạng thái index job |

## 6.2 Tạo tài liệu — request đề xuất

```json
{
  "doc_type": "metric",
  "source_ref": "metric:METRIC_NET_TRANSACTION_VALUE",
  "content": "Định nghĩa nghiệp vụ...",
  "metadata": {
    "metric_name": "Giá trị giao dịch thuần",
    "aliases": ["giá trị giao dịch ròng"],
    "sensitivity": "internal"
  }
}
```

Response đề xuất:

```json
{
  "document_id": "doc_xxx",
  "version": 2,
  "index_job_id": "job_xxx",
  "status": "queued"
}
```

## 6.3 Trạng thái index job

| State | Ý nghĩa |
|---|---|
| `queued` | Đang chờ worker |
| `processing` | Worker đang xử lý |
| `completed` | Đã tạo chunks/embeddings |
| `published` | Release chứa tri thức mới đã được publish |
| `failed` | Job thất bại; có `error_safe` |
| `cancelled` | Job bị hủy theo chính sách vận hành |

Trạng thái cụ thể có thể điều chỉnh khi nhóm chốt worker và migration.

## 6.4 Hợp đồng retrieval nội bộ

Request khái niệm:
- `query`: câu hỏi hoặc cụm thuật ngữ.
- `aliases`: tên gọi khác đã nhận diện.
- `filters`: doc_type/table/metric/sensitivity.
- `user_context`: vai trò và scope đã xác thực từ backend.
- `top_k`: số chunk tối đa cần lấy.

Response khái niệm:

```json
{
  "knowledge_version": "release_12",
  "chunks": [
    {
      "chunk_id": "chunk_xxx",
      "document_id": "doc_xxx",
      "content": "Nội dung chunk...",
      "metadata": {
        "doc_type": "metric",
        "metric_name": "Giá trị giao dịch thuần",
        "aliases": ["giá trị giao dịch ròng"]
      },
      "version": 2,
      "citation_ref": "METRIC_NET_TRANSACTION_VALUE",
      "score": 0.91
    }
  ]
}
```

Các giá trị ID/score ở trên chỉ minh họa định dạng, không phải dữ liệu triển khai.

## 6.5 Lỗi API

Dùng cấu trúc an toàn, không trả stack trace hoặc exception thô:

```json
{
  "request_id": "req_xxx",
  "error": {
    "code": "KNOWLEDGE_VALIDATION_FAILED",
    "message": "Tài liệu tri thức không hợp lệ.",
    "retryable": false
  }
}
```

Mã lỗi đề xuất:
- `KNOWLEDGE_VALIDATION_FAILED`
- `KNOWLEDGE_NOT_FOUND`
- `INDEX_JOB_NOT_FOUND`
- `INDEX_JOB_FAILED`
- `PERMISSION_DENIED`
- `VERSION_CONFLICT`
- `DEPENDENCY_UNAVAILABLE`

## 6.6 Bảo mật API

- Backend phải kiểm tra quyền quản trị tri thức; ẩn nút trên UI không đủ.
- API dùng `rag_admin` riêng, giới hạn quyền ghi.
- Không cấp business DB credential cho API.
- Nội dung tri thức nhạy cảm phải tuân thủ sensitivity và quyền người dùng.
- Reindex không được làm lộ dữ liệu hoặc error nội bộ.

# 7. Luồng tương tác và sequence

## 7.1 Người dùng hỏi một metric để sinh SQL

```mermaid
sequenceDiagram
    actor User as Người dùng
    participant Agent as Analytics Agent
    participant Ret as Retrieval
    participant RAG as analytics_rag
    participant SQL as UC-01 SQL pipeline

    User->>Agent: Hỏi câu nghiệp vụ
    Agent->>Agent: Phân tích metric/alias/filter/time
    Agent->>Ret: Query + aliases + user scope
    Ret->>RAG: Exact + semantic retrieval
    RAG-->>Ret: Chunks + metadata + version
    Ret-->>Agent: Top-K chunks + citations
    Agent->>Agent: Kiểm tra định nghĩa và join rules
    Agent->>SQL: Gửi ngữ cảnh semantic
    SQL-->>Agent: SQL/result hoặc lỗi kiểm tra
    Agent-->>User: Kết quả + metric đã dùng + citation
```

## 7.2 Người dùng hỏi trực tiếp định nghĩa

```mermaid
sequenceDiagram
    actor User as Người dùng
    participant Agent as Analytics Agent
    participant Ret as Retrieval
    participant RAG as analytics_rag

    User->>Agent: "Khách hàng hoạt động được tính thế nào?"
    Agent->>Ret: Tìm metric theo tên/alias
    Ret->>RAG: Exact + semantic search
    RAG-->>Ret: Metric chunk + version
    Ret-->>Agent: Definition + citation
    Agent-->>User: Công thức, phạm vi, mốc thời gian và citation
```

## 7.3 Admin cập nhật metric và reindex

```mermaid
sequenceDiagram
    actor Admin as Data Admin
    participant UI as Web UI
    participant API as FastAPI
    participant RAG as analytics_rag
    participant Worker as Indexer Worker

    Admin->>UI: Sửa định nghĩa metric
    UI->>API: PATCH /knowledge/documents/{id}
    API->>RAG: Ghi document version + index_job trong transaction
    RAG-->>API: document_id + job_id
    API-->>UI: queued
    Worker->>RAG: Claim index_job
    Worker->>Worker: Chunk + embedding
    Worker->>RAG: Lưu chunks/embeddings
    Worker->>RAG: Publish release hoàn chỉnh
    RAG-->>Worker: Published
    UI->>API: GET /knowledge/jobs/{id}
    API-->>UI: published
```

## 7.4 Thuật ngữ không có định nghĩa

1. Retrieval trả về không có chunk phù hợp hoặc confidence không đạt ngưỡng đã kiểm thử.
2. Agent không tự đặt công thức.
3. Agent trả trạng thái “chưa có định nghĩa trong từ điển” và hỏi làm rõ hoặc đề nghị bổ sung tri thức.
4. Trace ghi nhận trường hợp để nhóm bổ sung vào eval.

# 8. Kiểm thử và đánh giá UC-02

## 8.1 Bộ câu hỏi đánh giá

Tối thiểu 15 câu hỏi cho retrieval, trong đó có:
- Câu hỏi dùng đúng tên metric.
- Câu hỏi dùng alias.
- Câu hỏi yêu cầu định nghĩa metric.
- Câu hỏi cần bảng/cột cụ thể.
- Câu hỏi cần join rule và có nguy cơ đếm trùng.
- Câu hỏi dùng thuật ngữ không tồn tại.
- Câu hỏi sau khi định nghĩa được cập nhật.

Bộ câu hỏi chuẩn tổng thể của đề tài lưu ở `evals/questions/` dạng JSONL, có các trường:
`{id, question, difficulty, gold_sql, gold_result_path, tags}`.
Gold SQL và kết quả chuẩn phải được giấu khỏi agent khi chạy.

## 8.2 Eval cases tối thiểu cho UC-02

| ID | Tình huống | Kết quả mong đợi |
|---|---|---|
| E02-01 | Hỏi metric bằng tên chuẩn | Truy xuất đúng metric chunk |
| E02-02 | Hỏi “giá trị giao dịch ròng” | Map đúng alias tới “giá trị giao dịch thuần” |
| E02-03 | Hỏi trực tiếp định nghĩa “khách hàng hoạt động” | Trả định nghĩa và citation |
| E02-04 | Câu hỏi cần đường join có bẫy đếm trùng | Lấy đúng join rule và cảnh báo grain |
| E02-05 | Hỏi thuật ngữ chưa có, ví dụ NPS | Không bịa công thức; hỏi lại |
| E02-06 | Sửa metric và reindex | Câu hỏi sau publish dùng version mới |
| E02-07 | Reindex một document | Tài liệu không đổi không bị reindex |
| E02-08 | Người dùng không có quyền đọc chunk restricted | Chunk bị loại khỏi retrieval |
| E02-09 | Index job đang chạy | Retrieval vẫn dùng release hoàn chỉnh gần nhất |
| E02-10 | Citation trỏ tới metric/table.column không tồn tại | Validator phát hiện và chặn citation |

## 8.3 Chỉ số

### Recall@5

Tỷ lệ câu hỏi mà chunk định nghĩa đúng xuất hiện trong top 5 kết quả retrieval.

\[
Recall@5 = \frac{\text{số câu có gold chunk trong top 5}}{\text{tổng số câu hỏi đánh giá}}
\]

Ngưỡng nghiệm thu: **≥ 0,85** trên ít nhất 15 câu hỏi.

### Execution Accuracy (EX)

So sánh kết quả SQL do agent chạy với kết quả chuẩn. Khi đo tác động UC-02:
- Chạy cùng tập câu hỏi phụ thuộc định nghĩa metric khi bật semantic layer.
- Chạy lại khi tắt semantic layer.
- Báo cáo cả hai EX.
- EX khi bật phải cao hơn tối thiểu **15 điểm phần trăm**.

Quy ước EX chung trong tài liệu đề tài: không phân biệt thứ tự dòng trừ khi câu hỏi yêu cầu sắp xếp; không phân biệt tên cột; sai số số thực ≤ 0,5%.

### Citation validity

\[
CitationValidity = \frac{\text{số citation hợp lệ}}{\text{tổng citation được phát ra}}
\]

Ngưỡng: **100%**. Validator kiểm tra `metric_id` hoặc `table.column` có tồn tại trong kho tri thức.

## 8.4 Test cập nhật định nghĩa

1. Ghi nhận câu trả lời hiện tại và knowledge version.
2. Sửa một metric trong từ điển.
3. Tạo index job cho document đã đổi.
4. Trong khi job chưa publish, xác nhận retrieval vẫn dùng release cũ hoàn chỉnh.
5. Sau publish, hỏi lại cùng câu.
6. Xác nhận câu trả lời dùng định nghĩa mới và citation/version mới.
7. Xác nhận tài liệu không đổi không bị index lại.

## 8.5 Báo cáo kết quả

Mỗi lần chạy cần lưu:
- Commit/config và dataset version.
- Knowledge release và embedding model.
- Top-K retrieved chunks, thứ hạng và citation.
- Recall@5.
- EX khi bật/tắt semantic layer.
- Citation validity.
- Thời gian retrieval và tổng độ trễ nếu nhóm có đo.
- Các case thất bại, nguyên nhân và hướng sửa.

Không công bố ngưỡng đạt nếu chưa chạy thực nghiệm trên môi trường nhóm.
