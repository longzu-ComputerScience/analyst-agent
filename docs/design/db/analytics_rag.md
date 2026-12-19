# Thiết kế database `analytics_rag`

- **Schema:** `public`
- **Mục đích:** quản lý nguồn tri thức, chunks, embeddings, công việc index/reindex và bản phát hành tri thức.
- **Không có FK xuyên database:** tài liệu nguồn từ `vietket_analytics` được tham chiếu bằng `source_ref`/version do ứng dụng xác minh.
- **Embedding:** `text-embedding-3-small`, 1536 dimensions, `vector(1536)` HNSW cosine index. JSONB vector remains as a compatibility/export field. Changing model/dimension requires a full re-embed and schema migration.

## Bảng và ý nghĩa một dòng

| Bảng | Một dòng đại diện | PK/FK và ràng buộc |
|---|---|---|
| `documents` | Một phiên bản tài liệu nguồn | PK UUID; UNIQUE `(source_ref,version)`; CHECK loại/version |
| `chunks` | Một đoạn nội dung thuộc phiên bản tài liệu | PK UUID; FK document; UNIQUE `(document_id,version,ordinal)` |
| `embeddings` | Vector của chunk theo model và release | PK ghép `(chunk_id,model_id,knowledge_version)`; FK chunk; dimension dương |
| `chunk_terms` | Một term và tần suất xuất hiện trong chunk | PK ghép `(chunk_id,term)`; FK chunk; inverted index cho BM25 |
| `index_jobs` | Một job index cho phiên bản tài liệu | PK UUID; FK document; CHECK state/version/attempts |
| `knowledge_releases` | Một phiên bản tri thức được phát hành | PK `version`; CHECK state và thời gian publish |

## Index

- `documents(doc_type,active)` cho lọc loại tài liệu đang hoạt động.
- `documents(content_hash)` để phát hiện nội dung nguồn không đổi.
- UNIQUE `(document_id,version,ordinal)` trên `chunks` đã tạo index phục vụ lấy chunk theo thứ tự; không tạo thêm index trùng.
- GIN trên `chunks.metadata` để tra metadata JSONB.
- B-tree `(term,chunk_id)` cho BM25.
- `embeddings(model_id,knowledge_version)` để lọc model/version.
- HNSW trên `embeddings.embedding_vector vector_cosine_ops` cho dense ANN.
- `index_jobs(state,available_at)` và partial index `lease_until` cho worker claim.
- `knowledge_releases(state,published_at DESC)` cho release đã publish.

## Thứ tự tạo

`documents` → `chunks` → `chunk_terms`/`embeddings`; `documents` → `index_jobs`; `knowledge_releases` độc lập.

Truy vấn retrieval lọc theo active document, sensitivity, embedding model và published release trước khi hợp nhất dense/sparse. Index giữ các release cũ để tái lập eval; cần bổ sung chính sách dọn dữ liệu trước khi kho tăng đáng kể.
