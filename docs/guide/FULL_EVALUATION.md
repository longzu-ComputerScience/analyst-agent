# Hướng dẫn Chạy Toàn Bộ Bộ Đánh Giá (Full Evaluation Suite)

Dự án Analytics AI Agent (Việt Kết) đi kèm bộ công cụ đánh giá tự động (**Evaluation Suites**) toàn diện cho cả 5 Use Case cốt lõi. 

Tài liệu này hướng dẫn chi tiết cách chạy từng suite riêng lẻ hoặc chạy toàn bộ kiểm thử (**Full Eval**) phục vụ nghiệm thu dự án.

---

## 1. Yêu cầu Tiên quyết trước khi Chạy Eval

1. **Docker Container CSDL đang hoạt động:**
   ```bash
   docker compose up -d
   ```
2. **Kích hoạt virtual environment:**
   ```powershell
   # Windows PowerShell:
   .\_local\venv\Scripts\Activate.ps1
   ```
3. **File `.env` hợp lệ:** Đã cấu hình `AGENT_API_KEY` (hoặc `EMBEDDING_API_KEY`) từ Google AI Studio / Gemini API.
4. **Đã index tri thức cho UC-02 (nếu chạy eval RAG):**
   ```bash
   cd backend
   python -m analytics_backend.retrieval.knowledge_index ../data/semantic/knowledge.jsonl --include-db-schema
   cd ..
   ```

---

## 2. Lệnh Chạy Toàn Bộ Evaluation (Full Eval)

Bạn có thể chạy kiểm thử theo từng Use Case hoặc toàn bộ:

### 🌟 Cách nhanh nhất: Chạy Kịch bản Master Demo (End-to-End 5 Use Case)
Đây là script kiểm tra trọn vẹn 5 use case tích hợp trong một lượt:
```powershell
# Chạy từ thư mục gốc của dự án:
$env:PYTHONPATH="backend/src;db-tools/src;."
python scripts/test_demo_script.py
```
> **Kết quả kỳ vọng:** `TẤT CẢ 5 USE CASE TRONG KỊCH BẢN MASTER DEMO ĐÃ VƯỢT QUA 100%!`

---

### 📊 Chi tiết lệnh chạy Eval chuyên sâu cho từng Use Case

#### 1️⃣ UC-01 Evaluation (Text-to-SQL Benchmark):
Đánh giá độ chính xác sinh câu truy vấn SQL so với ground-truth, kiểm soát PII và quyền truy cập RBAC:
```powershell
# Smoke test (tập câu hỏi mẫu Phase 1):
$env:PYTHONPATH="backend/src;db-tools/src;."
python -m evals.uc01.runner --suite smoke

# Full benchmark (đánh giá toàn bộ câu hỏi):
python -m evals.uc01.runner --suite full

# PII & RBAC eval (kiểm thử bảo mật rò rỉ dữ liệu cá nhân & phân quyền):
python -m evals.uc01.runner --suite pii
```
- **Báo cáo đầu ra:** Được ghi vào `_local/artifacts/uc01/`.

---

#### 2️⃣ UC-02 Evaluation (Semantic RAG & Grounded Retrieval):
Đánh giá độ chính xác truy xuất tri thức, tỷ lệ Recall@5, Precision@5, MRR, độ trung thực trích dẫn nguồn (Grounded Citations), và cơ chế Abstain (từ chối bịa công thức):
```powershell
# Chạy đánh giá RAG với Knowledge Snapshot hiện tại:
cd backend
$env:PYTHONPATH="src;../db-tools/src;.."
python -m evals.uc02.runner --knowledge-snapshot current
cd ..
```
- **Tập câu hỏi:** 20 câu hỏi vàng (`evals/uc02/questions/retrieval.jsonl`), bao gồm 15 câu có trong từ điển và 5 câu ngoài từ điển để kiểm tra guardrail abstain.
- **Báo cáo đầu ra:** Ghi tại `_local/artifacts/uc02/summary.json`.

---

#### 3️⃣ UC-04 Evaluation (Multi-turn Context & Memory State):
Đánh giá khả năng duy trì ngữ cảnh qua các lượt hội thoại kế tiếp, nhận diện câu hỏi mơ hồ và lưu trữ sở thích người dùng:
```powershell
$env:PYTHONPATH="backend/src;db-tools/src;."
python -m evals.uc04.runner
```
- **Báo cáo đầu ra:** Ghi tại `_local/artifacts/uc04/summary.json`.

---

#### 4️⃣ UC-06 Evaluation (Multi-Agent SQL Reviewer):
Đánh giá năng lực của tác tử thẩm định độc lập (**Reviewer Agent**) trong việc phát hiện lỗi logic SQL (join fan-out, sai cận ngày, công thức GMV):
```powershell
# Chạy với mô hình Reviewer LLM thật:
$env:PYTHONPATH="backend/src;db-tools/src;."
python -m evals.uc06.runner --mode live

# Chạy baseline kiểm tra bộ quy tắc cấu trúc tĩnh (offline):
python -m evals.uc06.runner --mode offline
```
- **Báo cáo đầu ra:** Ghi tại `_local/artifacts/uc06/summary.json`.

---

#### 5️⃣ UC-07 Evaluation (Cost Estimation & Approval Guardrail):
Đánh giá tương quan Spearman giữa chi phí EXPLAIN ước tính và thời gian thực thi thực tế, cùng độ nhạy của ngưỡng phê duyệt:
```powershell
$env:PYTHONPATH="backend/src;db-tools/src;."
python -m evals.uc07.run
```
- **Báo cáo đầu ra:** Ghi tại `_local/artifacts/uc07/uc07_cost_vs_actual.csv`.

---

#### 6️⃣ UC-05 Evaluation (Phân tích nhiều bước tìm nguyên nhân biến động):
Chạy 9 case E1–E9 trên `vietket_analytics` thật: 3 kịch bản cài sẵn, tiền đề sai, ngắt rồi resume, sửa kế hoạch, bước lỗi giữa chừng, chạm giới hạn và kỳ thiếu dữ liệu:
```powershell
$env:PYTHONPATH="backend/src;db-tools/src;."
python -m evals.uc05.runner
# Chạy dưới ngưỡng chi phí UC-07 thật (bước đắt sẽ thất bại vì eval không có người duyệt):
python -m evals.uc05.runner --use-system-cost-limits
```
- **Báo cáo đầu ra:** Ghi tại `_local/artifacts/uc05/summary.json`. Chi tiết case và ngưỡng nằm ở `evals/uc05/README.md`.

---

## 3. Chạy Full Unit Tests & Typecheck (CI/CD Verification)

Để đảm bảo không có lỗi hồi quy (regression) trước khi đóng gói / nộp bài:

```powershell
# 1. Backend Pytest:
$env:PYTHONPATH="backend/src;db-tools/src;."
pytest backend/tests/test_uc02_citations.py backend/tests/test_agent.py backend/tests/test_uc04_eval_costs.py backend/tests/test_uc07_eval.py -q

# 2. Frontend Unit Tests & Production Build:
cd frontend
npm run typecheck
npm test -- --run
npm run build
cd ..
```

---

## 4. Xem Kết Quả Trực Quan Trên Web UI

Sau khi chạy xong các eval runner, kết quả tổng hợp sẽ xuất hiện trực tiếp trên giao diện web tại mục **"Đánh giá"** (`http://localhost:5173/evaluations`):
- Đăng nhập tài khoản Admin (`duc.vu@vietket.vn`).
- Bấm vào menu **Đánh giá** ở thanh điều hướng bên trái để xem biểu đồ và bảng chỉ số chi tiết cho từng use case.
