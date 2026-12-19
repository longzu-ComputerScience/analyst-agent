# UC-06 — Reviewer Agent: design, ownership and integration

**Dự án:** SE373 Nhóm 24 · Analytics Agent · **Owner:** Vũ
**Issue:** #22; thiết kế chung #18 · **Branch:** feat/uc06-reviewer · **PR:** #30 → dev.
**Trạng thái:** UC-06 đã triển khai và giải quyết conflict Git với UC-07 trên nhánh dev; còn chờ review, live eval với model/DB thực và tích hợp UC-04 (PR #27). Không tự nhận đã nghiệm thu full-stack.

## 1. Bài toán và phương pháp

SQL SELECT qua được parser và RBAC chưa chắc đúng nghiệp vụ. Ví dụ SUM giá trị item sau JOIN 1:N với payments nhân dòng, GMV thiếu lọc delivered/returned, Net GMV trừ refund nhiều lần, sai kỳ, hoặc lời kết luận suy diễn.

**Reviewer** là một LLM role độc lập với prompt và structured output riêng, không được gọi SQL executor hay cấp quyền. Đầu vào: câu hỏi, cấu trúc SQL đã che literal, intent, số liệu an toàn (tối đa ba dòng số), kết luận nháp và rule findings. Đầu ra ReviewReport: verdict approve/request_changes + summary và findings(category, severity, evidence, suggestion).

## 2. Luồng đã cài

  route → parse_intent → generate_sql → validate_sql → execute_sql
        → format_output → compose_answer → review_answer
        ├─ approve: trả đáp án và review report lên UI
        ├─ request_changes: generate_sql → validate_sql → execute_sql → ... → review_answer
        └─ vượt budget/unavailable: cannot_answer, không publish số liệu chưa xác minh

- Tổng tối đa ba lần sinh SQL (UC-01 budget); tối đa hai lần Reviewer yêu cầu tạo SQL mới. Nếu UC-01 đã dùng budget trước đó, số lần sửa do Reviewer còn ít hơn.
- SQL được sinh lại luôn đi qua validator và kiểm tra chi phí theo quyền người hỏi.
- Với mẫu `SUM(orders.refund_amount)` nối trực tiếp `payments` theo `order_id`, backend có thể đếm số dòng JOIN và số đơn phân biệt trong cùng bộ lọc. Reviewer chỉ nhận số tổng hợp từ backend. Phép đo đi qua validator chỉ đọc, áp dụng ngưỡng chi phí tối đa 1.000 và ngưỡng quét tối đa 10.000 dòng ước tính, đồng thời tuân theo ngưỡng UC07 nếu ngưỡng đó thấp hơn. PostgreSQL giới hạn 750 ms cho từng lệnh EXPLAIN và SELECT. Khi thiếu số đo, Reviewer dùng bằng chứng cấu trúc. Bản xem trước đã duyệt và lượt sửa lời diễn giải dùng dữ liệu sẵn có.
- ReviewModel dùng LLM provider đã cấu hình nhưng system prompt và Skill độc lập; skill file: skills/sql-review/SKILL.md.
- Rule structural: join_fanout, missing_filter, wrong_metric, time_range. Rules are conservative and do not replace LLM review.
- GMV = SUM(order_items.price) trên đơn delivered/returned, không ship; Net GMV trừ orders.refund_amount một lần theo đơn.

## 3. Trace và API/UI

- SAFE logger chỉ ghi review_verdict, review_round, review_findings count, review_categories và skill=sql-review, **không log raw SQL, row values, exception strings hoặc evidence free-text**.
- Worker.checkpoint giữ review_rounds, review_feedback, review_summary có findings/evidence trong **internal state event**; không công khai qua SSE, scan_output trước persistence. Không thêm bảng/cột DB.
- SQLAnswer.review_report được Repository.run_view đưa vào RunResult.review_report. UI hiện có đã có drawer Kiểm tra; không viết lại UI hay mock.
- SQL string literals nhạy cảm được redacted; chỉ coarse status/region/calendar date được giữ. Reviewer không nhận raw PII rows. Việc che này chưa chứng minh phòng được mọi biến thể PII, phải tiếp tục security eval.

## 4. File ownership và những điểm có nguy cơ conflict

Theo docs/design/project-structure.md: Owner UC-06 sở hữu backend/src/analytics_backend/agents/reviewer/; skills/sql-review/; evals/uc06/; backend/tests/test_uc06_reviewer.py.

Bắt buộc sửa tối thiểu các điểm dùng chung: text_to_sql/{graph,nodes,state}.py, worker.py, schemas/uc01.py, database/repositories.py và db-tools/output_safety.py.

- UC-07: PR #26 từng merge vào main, được revert tại #28 và merge vào dev bằng PR #29. Đã tích hợp vào branch UC-06 bằng merge origin/dev, giải quyết 3 conflict Git tại graph.py, nodes.py và worker.py theo từng hunk. Giữ cả `ApprovalService` (cost check, pause/resume) lẫn `SqlReviewer` (review và sửa SQL). Khi Reviewer đổi SQL, truy vấn mới bắt buộc qua validator, EXPLAIN và approval lại — không dùng quyền duyệt cho fingerprint cũ. Có bài kiểm thử fake approval + Reviewer kiểm tra hai fingerprint khác nhau và không review khi đang chờ duyệt; vẫn cần PostgreSQL E2E.
- PR #27 UC-04: cũng sửa graph/nodes/state/worker, thêm adapter model, memory/checkpoint. Không được ghi đè logic ngữ cảnh, checkpoint hoặc resume của Phú.
- UC-01 Nam sở hữu SQL generation; Khải điều phối graph/routing; Nam rà UC-01; Phú sở hữu memory/checkpoint. Không tự chọn ours/theirs khi merge bị conflict.
- UC-09 Nam: MCP và roles/policies không thuộc phạm vi sửa UC-06.

## 5. Acceptance criteria, eval và giới hạn kết luận

1. Reviewer role độc lập trả approve/request_changes có evidence; fail-closed khi provider lỗi.
2. 10 SQL sai + 10 SQL đúng trong evals/uc06/cases.jsonl. python -m evals.uc06.runner --mode offline đo **chỉ luật cấu trúc**. python -m evals.uc06.runner --mode live đo model thật (cần API).
3. Yêu cầu error recall >= 70%, false-positive rate <= 20%. Đừng dùng offline result để tuyên bố model đạt.
4. EX bật/tắt Reviewer trên UC-01 gold cùng dataset snapshot: python -m evals.uc06.compare --suite smoke --snapshot SNAP. Đầu tiên materialize gold bằng evals.uc01.runner.
5. Ghi latency/tokens, 2 regression runs trước/sau cải tiến. Phân tích failures và không bịa giá USD nếu chưa có provider pricing.
6. Phase 2 integration: UC-02 RAG, UC-04 memory, UC-07 approval, UC-06 Reviewer cùng chạy. Có test Reviewer sửa SQL rồi phải re-check quyền và cost, các ca cancel/restart/resume.

**Chưa xác nhận:** Reviewer với provider/DB thật và A/B EX; PR #27 UC-04 vẫn đang mở, có nguy cơ conflict mới khi merge vào dev. Không sửa thay tính năng teammate nếu conflict. PR #30 chưa được merge.
