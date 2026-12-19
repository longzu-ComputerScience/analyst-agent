# Hướng dẫn Cấu hình & Sử dụng UC-02 Semantic Layer (RAG)

Tài liệu này hướng dẫn cách cấu hình, nạp dữ liệu tri thức, chạy kiểm thử đánh giá (**Evaluation**) và khởi chạy **UC-02 (Semantic Layer & RAG)** cho trợ lý phân tích Việt Kết Analytics sử dụng **Google Gemini Embedding 2** và cơ sở dữ liệu vector **pgvector (PostgreSQL)**.

---

## 1. Kiến trúc Tổng quan UC-02

UC-02 cung cấp lớp ngữ nghĩa doanh nghiệp (Semantic Layer) giúp Agent hiểu và trả lời chính xác các câu hỏi về định nghĩa chỉ số (metric), quy tắc ghép bảng (join rules), và từ điển dữ liệu kinh doanh mà không bịa đặt (anti-hallucination).

- **Mô hình Embedding:** Google Gemini Embedding 2 (`gemini-embedding-2`) với kích thước vector `768` chiều.
- **Truy xuất lai (Hybrid Retrieval):**
  - **Dense Search:** Tìm kiếm vector tương đồng (Cosine distance / HNSW) trong bảng `chunk_embeddings` qua `pgvector`.
  - **Sparse Search:** Tìm kiếm từ khóa theo thuật toán BM25 qua bảng chỉ mục ngược `chunk_terms`.
  - **Dung hợp thứ hạng (RRF - Reciprocal Rank Fusion):** Kết hợp kết quả từ Dense và Sparse (`k=60`).
  - **Cross-Encoder Reranking:** Tái xếp hạng các đoạn văn bản tiềm năng bằng mô hình `cross-encoder/mmarco-mMiniLMv2-L12-H384-v1`.
- **Grounded Citations & Guardrail:**
  - Từng tuyên bố trong câu trả lời phải kèm thẻ trích dẫn hợp lệ (ví dụ: `[S1]`, `[METRIC_ACTIVE_CUSTOMER]`).
  - Nếu chỉ số không tồn tại trong từ điển (ví dụ: `NPS`), Agent kích hoạt cơ chế **Abstain** (từ chối bịa công thức).

---

## 2. Hướng dẫn Lấy API Key từ Google AI Studio

Hệ thống sử dụng Gemini API từ **Google AI Studio** thông qua giao thức tương thích OpenAI (OpenAI-compatible endpoint):

1. Truy cập vào [Google AI Studio](https://aistudio.google.com/).
2. Đăng nhập bằng tài khoản Google của bạn.
3. Nhấp vào nút **"Get API key"** ở menu bên trái.
4. Chọn **"Create API key"** (tạo trong project Google Cloud mới hoặc project sẵn có).
5. Copy chuỗi API Key được cấp (có dạng `AIzaSy...`).

---

## 3. Cấu hình Biến Môi Trường (`.env`)

Mở file `.env` ở thư mục gốc của dự án (hoặc copy từ `.env.example`) và điền các thông số cho UC-02 như sau:

```dotenv
# ==============================================================================
# UC-02: BẬT/TẮT TÍNH NĂNG RAG
# ==============================================================================
UC02_ENABLED=true
UC02_AGENTIC_RETRIEVAL_ENABLED=true
UC02_QUERY_TRANSFORM_ENABLED=true
UC02_SQL_CONTEXT_ENABLED=true

# ==============================================================================
# CẤU HÌNH GEMINI EMBEDDING 2 (GOOGLE AI STUDIO)
# ==============================================================================
EMBEDDING_MODEL=gemini-embedding-2
EMBEDDING_ENDPOINT=https://generativelanguage.googleapis.com/v1beta/openai/
EMBEDDING_DIMENSIONS=768
# Dán API key của bạn vào đây (hỗ trợ nhiều key cách nhau bằng dấu phẩy để dự phòng xoay vòng):
EMBEDDING_API_KEY=<your-embedding-api-key>

# ==============================================================================
# MÔ HÌNH CHAT & SINH CÂU TRẢ LỜI CHO RAG
# ==============================================================================
# Sử dụng Gemini 2.5 Flash để sinh câu trả lời định nghĩa có trích dẫn nguồn
UC02_CHAT_MODEL=gemini-2.5-flash
UC02_CHAT_ENDPOINT=https://generativelanguage.googleapis.com/v1beta/openai/

# Ngưỡng tương đồng tối thiểu để nhận diện tài liệu (tránh nhận nhầm chunk có điểm thấp)
SEMANTIC_MIN_SCORE=0.35
UC02_RERANK_MIN_SCORE=0.1
```

> [!NOTE]
> Nếu bạn muốn chuyển sang dùng OpenAI Embedding (`text-embedding-3-small`), chỉ cần đổi:
> ```dotenv
> EMBEDDING_MODEL=text-embedding-3-small
> EMBEDDING_ENDPOINT=https://api.openai.com/v1
> EMBEDDING_DIMENSIONS=1536
> EMBEDDING_API_KEY=sk-...
> ```

---

## 4. Các Bước Khởi Chạy Cơ Sở Dữ Liệu & Nạp Tri Thức (Index)

### Bước 1: Khởi động cơ sở dữ liệu PostgreSQL (pgvector)
Chạy container PostgreSQL qua Docker Compose:
```bash
docker compose up -d
```

### Bước 2: Nạp dữ liệu và lập chỉ mục Vector (Ingestion)

Nếu máy đã có bảng RAG, chạy một lệnh nâng cấp ở thư mục gốc rồi khởi động lại API và worker. Migration có thể chạy lại an toàn và giữ nguyên dữ liệu cùng chỉ mục đã có.

```powershell
Get-Content -Raw .\data\sql\migrations\analytics_rag\006_knowledge_activation.sql |
  docker compose exec -T postgres psql -U rag_migrator -d analytics_rag -v ON_ERROR_STOP=1
```

Migration thêm `documents.based_on_version` để ghi bản dùng làm gốc khi sửa và `index_jobs.activation` để lưu yêu cầu chuyển phiên bản. `documents.version` đã có từ schema cũ. Nếu tạo bảng RAG mới bằng [DDL hiện tại](../../data/sql/analytics_rag.sql), hai cột này đã có sẵn.

Seed nghiệp vụ gồm 10 chỉ số, các quy tắc join và ví dụ hỏi–SQL. Chọn `--include-db-schema` để nạp bản ghi bảng/cột dựa trên schema PostgreSQL và mô tả Việt Kết V2. Trước khi chạy lại seed trên DB có chỉnh sửa thủ công, đối chiếu nội dung đang công bố với nguồn seed vì nạp nội dung khác có thể tạo bản mới. [Gói embedding seed](../../data/kb_embedding/README.md)
Sau khi đã cấu hình `EMBEDDING_API_KEY` trong `.env`, kích hoạt môi trường ảo Python và chạy lệnh index toàn bộ tri thức:

```bash
# Kích hoạt venv (trên Windows PowerShell):
.\_local\venv\Scripts\Activate.ps1

# Nạp file định nghĩa chuẩn và đọc schema bảng CSDL:
cd backend
python -m analytics_backend.retrieval.knowledge_index ../data/semantic/knowledge.jsonl --include-db-schema
cd ..
```

Tiến trình sẽ:
1. Đọc các tài liệu trong `data/semantic/knowledge.jsonl` (GMV, Khách hàng hoạt động, Giá trị giao dịch thuần, quy tắc JOIN).
2. Tạo các vector nhúng (768 chiều) qua Gemini Embedding 2.
3. Lưu trữ vector vào bảng `chunk_embeddings` và tạo chỉ mục BM25 vào `chunk_terms`.
4. Xuất bản phiên bản tri thức mới (`release_...`).

### Tra cứu metric cho truy vấn phân tích SQL

Khi `UC02_ENABLED` và `UC02_SQL_CONTEXT_ENABLED` được bật, trước khi LLM phân tích intent và sinh SQL, backend tra alias/tên metric chính xác trong các metric chunk thuộc release RAG đang publish. So khớp cụm từ không phân biệt hoa thường hoặc dấu tiếng Việt, nhưng yêu cầu đủ cụm từ để tránh khớp một phần. Chunk metric khớp được ưu tiên rồi gộp với kết quả semantic retrieval; cả hai được đưa vào ngữ cảnh phân tích intent và sinh SQL. File tri thức trong repo chỉ được dùng sau khi đã index và publish vào kho RAG.

---

## 5. Khởi Chạy Backend & Frontend

### Khởi chạy Backend:
```bash
# Tại thư mục gốc:
.\_local\venv\Scripts\python.exe -m analytics_backend.dev
```
Backend sẽ khởi động FastAPI trên cổng `http://localhost:8000` kèm background Worker.

### Khởi chạy Frontend:
```bash
cd frontend
npm run dev
```
Truy cập giao diện tại `http://localhost:5173`.

---

## 6. Kịch Bản Kiểm Thử UC-02 Trên Giao Diện

Đăng nhập tài khoản bất kỳ (ví dụ: `trang.nguyen@vietket.vn` / mật khẩu mặc định):

1. **Hỏi định nghĩa nghiệp vụ chuẩn:**
   - **Câu hỏi:** `Khách hàng hoạt động được tính thế nào theo quy định của công ty?`
   - **Kết quả:** Trả về định nghĩa (đơn giao thành công trong 90 ngày) kèm thẻ trích dẫn **[S1]** hoặc mã nguồn `[METRIC_ACTIVE_CUSTOMER]`. Bấm nút **Nguồn** bên dưới để xem chi tiết tài liệu trích dẫn.
2. **Kiểm tra Guardrail chống bịa đặt (Abstain):**
   - **Câu hỏi:** `Chỉ số NPS của Việt Kết được tính như thế nào?`
   - **Kết quả:** Agent từ chối bịa công thức: *"Từ điển hiện chưa có đủ thông tin để trả lời câu hỏi này."* (Bật cờ `abstained: true`).

---

## 7. Chạy Đánh Giá (Evaluation) & Kiểm Thử Tự Động (Tests)

### 📊 A. Chạy UC-02 Evaluation Benchmark (Đo lường Định lượng RAG)
Bộ test này đánh giá trực tiếp độ chính xác của bộ truy xuất tri thức (Retrieval Cascade: Dense + Sparse + RRF + Reranker) và chuỗi sinh câu trả lời RAG trên 20 câu hỏi vàng (`evals/uc02/questions/retrieval.jsonl`):

```powershell
# Chạy từ thư mục backend (trên Windows PowerShell):
cd backend
$env:PYTHONPATH="src;../db-tools/src;.."
python -m evals.uc02.runner --knowledge-snapshot current
cd ..
```
*(Nếu trên Linux/macOS: `PYTHONPATH=src:../db-tools/src:.. python -m evals.uc02.runner --knowledge-snapshot current`)*

- **Các chỉ số được đo lường tự động:**
  - `Recall@5` & `Recall@20`: Tỷ lệ tìm đúng tài liệu liên quan.
  - `Precision@5` & `MRR` (Mean Reciprocal Rank): Độ chuẩn xác thứ hạng của chunk đúng.
  - `Faithfulness` (Độ trung thực): Đảm bảo câu trả lời bám sát ngữ cảnh truy xuất, không bịa đặt.
  - `Citation Accuracy`: Tỷ lệ trích dẫn đúng nguồn hợp lệ.
  - `Abstain Accuracy`: Tỷ lệ từ chối thành công khi gặp thuật ngữ ngoài từ điển (5/5 câu hỏi ngoài từ điển).
- **File báo cáo JSON sinh ra:** Được lưu tại `_local/artifacts/uc02/summary.json`.

---

### 🧪 B. Chạy Unit Tests Backend & Frontend
```powershell
# 1. Backend tests cho UC-02 citations & semantic retrieval:
pytest backend/tests/test_uc02_citations.py backend/tests/test_agent.py -q

# 2. Frontend tests cho giao diện hiển thị Citations / Thẻ nguồn:
cd frontend
npm test -- --run tests/uc02-citations.test.tsx
cd ..
```

---

### 🚀 C. Chạy Kiểm Thử End-to-End Master Demo (5 Use Case)
Để kiểm tra UC-02 hoạt động ăn khớp với toàn bộ hệ thống (UC-01 Text-to-SQL, UC-04 Hội thoại, UC-06 Reviewer, UC-07 Phê duyệt):
```powershell
python scripts/test_demo_script.py
```
> **Kết quả kỳ vọng:** `TẤT CẢ 5 USE CASE TRONG KỊCH BẢN MASTER DEMO ĐÃ VƯỢT QUA 100%!`
