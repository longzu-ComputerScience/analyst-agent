# Rà soát UC-02 và tích hợp dev — 2026-11-09

Kết luận: kiến trúc UC-02 đã sử dụng ba database theo đúng vai trò, nhưng chưa đủ bằng chứng để nghiệm thu toàn bộ UC-02. Rà soát này dựa trên mã nguồn và kiểm thử giả lập; chưa chạy eval bằng provider/dataset thật.

## Ba database được dùng thế nào

| Database | Vai trò trong luồng UC-02 | Mã nguồn |
|---|---|---|
| `analytics_rag` | Lưu tài liệu, chunks, embeddings pgvector, chỉ mục từ BM25, job index và knowledge release; truy xuất bằng rag_reader, index bằng rag_writer | `retrieval/semantic_layer.py`, `retrieval/index_worker.py`, `api/routes/knowledge.py` |
| `vietket_analytics` | Indexer có tùy chọn đọc schema/comment bằng mcp_reader; nhánh phân tích dùng schema thật và thực thi SQL đã kiểm tra | `retrieval/knowledge_index.py --include-db-schema`, `retrieval/knowledge_sources.py`, `worker.py` |
| `analytics_app` | API nhận run/job, worker lưu checkpoint, câu trả lời, nguồn và phiên bản tri thức; SQL thành công còn lưu kết quả và bộ nhớ phiên | `database/repositories.py`, `database/run_state.py`, `worker.py` |

Một câu chỉ hỏi định nghĩa không cần chạy SQL trên database nghiệp vụ. Câu phân tích số liệu mới dùng tri thức từ analytics_rag để hỗ trợ sinh SQL trên vietket_analytics. Không cần JOIN xuyên database.

## Phần đã có

- Ingestion/chunking, embedding 1536 chiều, pgvector HNSW, tìm BM25 + vector, hợp nhất RRF và rerank.
- Metadata, lọc sensitivity, alias/metric, phiên bản tài liệu và published release.
- Hỏi trực tiếp định nghĩa có các claim kèm nguồn; kiểm tra citation nằm trong context đã truy xuất; thiếu căn cứ thì từ chối.
- Luồng SQL nhận semantic_context và danh sách nguồn, đồng thời giữ kiểm tra quyền, reviewer và duyệt chi phí của dev.

## Khoảng trống cần hoàn thiện trước nghiệm thu

1. **Thiếu đánh giá độ đúng SQL khi bật/tắt semantic layer.** Tiêu chí trong `Nhom24_de_tai_09_analytics_agent.md` yêu cầu tăng EX ít nhất 15 điểm phần trăm. `evals/uc02/runner.py` chỉ đo retrieval/RAG và không thực thi SQL, nên chưa chứng minh được tiêu chí này. Cần các câu phụ thuộc định nghĩa và gold SQL trên cùng snapshot dữ liệu; báo cáo cả hai cấu hình.
2. **Nguồn đi kèm SQL mới là danh sách chunk truy xuất.** `Nodes.parse_intent` đưa toàn bộ nguồn vào `semantic_citations`; `SQLGenerationOutput` chưa khai báo các nguồn thực sự dùng cho từng metric/công thức. Không thể xem danh sách này là bằng chứng SQL đã dùng đúng định nghĩa. Cần đầu ra metric/source có cấu trúc và validator đối chiếu context.
3. **Index CLI chưa tránh toàn bộ công việc với tài liệu không đổi.** `SemanticLayer.ingest` chunk và gọi embedding trước khi kiểm tra content_hash trong database. Nó bỏ qua việc ghi lại tài liệu không đổi, nhưng vẫn tốn lượt embedding. Nên kiểm tra hash trước, chỉ embed nguồn đổi rồi tái dùng vector cũ khi tạo release.
4. **Kho tri thức nghiệp vụ còn nhỏ.** Seed hiện có ba định nghĩa chỉ số và hai quy tắc join. Schema được bổ sung chỉ khi chạy `--include-db-schema`; có code đọc schema không có nghĩa database local đã được index đầy đủ. Cần bổ sung định nghĩa và ví dụ SQL đã duyệt theo phạm vi demo.
5. **Chưa có kết quả live trong lần rà soát này.** Chưa xác nhận Recall@5 >= 0,85, citation hợp lệ 100%, và thay định nghĩa rồi trả lời theo bản mới bằng provider thật. Không suy ra các chỉ số đó từ unit test.

## Các điểm tích hợp đã sửa

- Ghép 12 file conflict, giữ UC-02 cùng UC-04 memory, UC-06 reviewer, UC-07 approval và UC-09 từ dev.
- Nhánh UC-02 chứa lịch sử revert UC-07 (`d4e9a81`); Git không báo conflict ở một số file bị mất/thay đổi do revert. Khôi phục phần UC-07 tương ứng từ dev, gồm API/service, executor, contracts, giao diện approval, volume lưu query và kiểm thử.
- Giữ prompt semantic trong model adapter mới của dev, đăng ký cả knowledge/memories/approvals routes và giữ cả hai loại phản hồi memory/semantic_answer.
- Giữ semantic context/nguồn/release trong checkpoint để tiếp tục SQL sau duyệt không mất nguồn; ghi knowledge_version vào cột runs đã có trong analytics_app.
- Làm trống credential trong .env.example; không chỉnh .env local.

## Kiểm tra

Bộ Python: 367 passed, 82 skipped (các ca yêu cầu PostgreSQL thử nghiệm chưa cấu hình). Frontend: typecheck đạt; 166 tests đạt. Có thêm kiểm thử tích hợp graph semantic với memory/reviewer/approval router và kiểm thử lưu nguồn trong checkpoint. Eval live UC-02 chưa chạy. Docker Compose kiểm tra cấu trúc thành công khi cấp giá trị placeholder chỉ cho lần kiểm tra biến MCP_APP_ACCESS_PASSWORD đang thiếu trong .env local; không tạo/chỉnh database hay bật dịch vụ.
