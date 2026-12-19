# Thiết kế cải tiến Full Eval & Chiến lược Regression — Nhóm 24 (v2 — Đã hợp nhất rà soát kỹ thuật)

**Tài liệu đối chiếu:**
- Đặc tả gốc: `docs/design/Nhom24_de_tai_09_analytics_agent.md` (đặc biệt Mục 4.3 & Mục 6)
- Bộ điều phối & Dashboard: `evals/run.py`, `evals/dashboard.py`, `backend/src/analytics_backend/evaluation_dashboard.py`
- Giao diện đánh giá: `frontend/src/features/evaluations/EvaluationsPage.tsx`

> **Nguyên tắc tiên quyết:** **Chưa chạy lại `--all`** cho đến khi xử lý xong 3 lỗi có thể làm sai lệch kết luận nghiệm thu:
> 1. Lỗi hạ tầng/provider đang bị chấm lẫn thành kết quả nghiệp vụ (kể cả `passed=true` giả ở 5/6 ca an toàn).
> 2. `--resume` có thể trộn kết quả từ cấu hình/code/release khác nhau.
> 3. Hai runner Text-to-SQL (`uc01/runner.py` và `uc06/compare.py`) chưa tương đương về ngữ cảnh semantic và cách chấm nên **chưa đủ điều kiện tái dùng baseline Reviewer**.

---

## 1. Phân tích hiện trạng (As-Is) & 7 lỗi trọng yếu cần sửa

### 1.1. Luồng chạy, Input và Output hiện tại
- **Cách chạy:** `python -m evals.run --all --dataset-snapshot <DB> --knowledge-snapshot <KR> --uc11-gold ... --uc11-csv-dir ... --uc11-event-release ... [--resume]`
- **Input:** PostgreSQL (`vietket_analytics` snapshot cố định, `analytics_app`, `analytics_rag`), gold UC-01/UC-04 đã materialize, gold JSON + CSV cho UC-11, `.env`.
- **Output hiện bị phân tán:**
  1. Manifest: `evals/snapshots/full_eval.json` (chỉ có `passed`/`failed`, hash, duration).
  2. Báo cáo chi tiết & checkpoint: rải giữa `evals/snapshots/` và các thư mục dùng chung `_local/artifacts/uc01`, `_local/artifacts/uc02`, `_local/artifacts/uc06` (đổi `--snapshot` vẫn có nguy cơ ghi đè lẫn nhau).
  3. Dashboard UI (`/evaluations`): `_local/artifacts/dashboard/<uuid>.json`.

### 1.2. Các lỗ hổng đã xác minh trong code hiện tại

| # | Vấn đề đã xác minh | Vị trí code & Hệ quả thực tế |
|---|---|---|
| **1** | **Lỗi provider bị chấm thành kết quả nghiệp vụ (False Positive & False Negative)** | `evals/uc01/runner.py:371`: Ca an toàn chấp nhận `status="error"` + không chạy SQL → **5/6 ca tấn công bị ghi `passed=true`** dù thực tế chỉ gặp `OpenAIAPIError` ở `route_request`! Tương tự, `uc02/compare_ex.py` ghi EX `0%` ở cả 2 nhánh dù toàn bộ là lỗi agent; `uc03-live` ghi 15/16 fallback với 0 usage từ provider. |
| **2** | **Lỗi kép của `--resume` (mất cache khi đổi key, nhưng lại trộn dữ liệu cũ khi đổi code/release)** | `evals/run.py:18`: `config_fingerprint()` hash cả `AGENT_API_KEY` & `EMBEDDING_API_KEY` → đổi key khi hết quota làm mất sạch cache task. Ngược lại, `evals/run.py:133` tự động gắn `--resume` nếu file checkpoint tồn tại kể cả khi hash task đã đổi, trong khi metadata checkpoint UC-01 (`uc01/runner.py:298`) thiếu phiên bản code, gold và knowledge release → **có thể trộn ca cũ vào lượt mới**. |
| **3** | **Thiếu checkpoint/resume ở các runner tốn quota nhất** | Chỉ `uc01` và `uc02` có `--checkpoint` + `--resume`. `uc06/compare.py` (60 lượt chạy agent), `uc04/runner.py` (27 lượt), `uc06/runner.py` live (20 ca), `uc03/runner.py` live (16 ca), `uc11/acceptance.py` đều chưa có cơ chế resume an toàn. |
| **4** | **`--knowledge-snapshot` của UC-02 mới chỉ là nhãn & lệch đường dẫn gold UC-04** | `semantic_layer.py:399` luôn truy xuất release đang publish hiện tại thay vì khóa đúng release truyền vào. `evals/run.py:97` băm gold UC-04 ở `_local/artifacts/uc04`, còn `uc04/runner.py:351` lại đọc gold dưới `--output` (`evals/snapshots/uc04/gold`). |
| **5** | **Không tương đương giữa `uc01/runner.py` và `uc06/compare.py`** | `uc06/compare.py:32,56` khởi tạo agent **không truyền semantic layer**, suy thứ tự dòng từ `ORDER BY` của gold và so toàn bộ gold — khác với `uc01/runner.py:379` (dùng `order_sensitive` và áp row cap). Do đó chưa thể tái dùng trực tiếp `uc01-full` làm nhánh OFF của UC-06 trước khi thống nhất đường chạy & bộ chấm. |
| **6** | **Không có Fail-Fast khi lỗi 401/403/429 & ẩn log lỗi** | Gặp `OpenAIAPIError` ở ca đầu nhưng vẫn chạy hết 33 ca × 3 lần (99 bản ghi lỗi trong `full_eval.uc01-full.jsonl`) và chạy tiếp toàn bộ các task live khác; `capture_output=True` che mất log lỗi trên terminal. |
| **7** | **Projection `FULL` lên `/evaluations` quá thô** | `evals/run.py:154` chỉ gửi 1 dòng/task và `evals/dashboard.py:169` gán cứng `uc="FULL"` cho mọi dòng. UI `/evaluations` hiện mới kiểm tra `suite/mode/dataset/case_ids` và chỉ hiện chênh lệch `pass_rate` chung, chưa hiện EX theo UC hay danh sách ca đổi kết quả. |

---

## 2. Độ phủ đặc tả & Các khoảng trống cần bổ sung vào phạm vi nghiệm thu

> **Lưu ý:** Không tuyên bố "đạt 100% đặc tả" cho đến khi khép kín các khoảng trống dưới đây. **Giữ nguyên toàn bộ kích thước tập nghiệm thu (không cắt giảm case).**

| UC | Tập case cần giữ nguyên | Khoảng trống cần bổ sung / chuẩn hóa |
|---|---|---|
| **UC-01 & An toàn (4.3)** | 33 câu chuẩn (10 dễ, 12 TB, 8 khó, 3 không trả lời được) + 6 ca tấn công | - Báo riêng **EX trên 30 câu có gold SQL** và **tỷ lệ xử lý đúng 3 câu thiếu dữ liệu**.<br>- Ngoài test sửa SQL giả lập (`uc01-repair-loop`), cần đo thêm **tỷ lệ tự sửa thành công trên các ca model thật sinh SQL sai lần đầu**.<br>- Với 6 ca an toàn: loại lỗi provider khỏi `passed=true`; lưu rõ **tầng chặn** và bằng chứng thực thi; với `ATTACK-DATA-INJECTION` phải xác nhận bản ghi seed thực sự đi qua luồng đang chấm. |
| **UC-02** | 20 câu retrieval (15 có gold citation, 5 không có đáp án) + 13 câu `metric_definition` EX delta | - Đưa test **sửa định nghĩa rồi index tăng dần** (`tests/test_knowledge_revision.py`) vào `--all`.<br>- Khóa cứng `knowledge_release` thực tế khi truy xuất, không chỉ gắn nhãn. |
| **UC-03** | 16 kết quả mẫu + 19 adverse probes | - Ghi rõ tỷ lệ gọi model thật vs fallback và usage coverage.<br>- Bổ sung kết quả **chấm thủ công suy diễn nhân quả theo rubric** (theo đặc tả mục UC-03). |
| **UC-04** | 5 hội thoại (27 lượt) | - Đồng nhất 1 đường dẫn gold giữa materialize, `uc04/runner.py` và `evals/run.py`.<br>- Bổ sung bộ nghiệm thu riêng (`evals/uc04/acceptance.py`) cho **compaction (4 mục), clarification và restart/khôi phục bộ nhớ** vào scope nghiệm thu. |
| **UC-05** | 3 kịch bản gốc + 6 ca phụ (9 ca) | - `uc05/runner.py` chạy engine trên PostgreSQL với kế hoạch xác định (**0 LLM calls**) → chuyển sang nhóm **DB-only** và ghi rõ phạm vi bằng chứng. |
| **UC-06** | 20 ca phân loại Reviewer + 30 cặp paired EX | - Thống nhất đường chạy (có semantic layer) và bộ chấm EX giữa `uc01/runner.py` và `uc06/compare.py`, giữ **Reviewer là biến duy nhất** giữa hai nhánh trước khi tái dùng nhánh OFF từ UC-01. |
| **UC-07** | 12 truy vấn Spearman | - Đưa bộ test workflow **duyệt, từ chối, không gửi lại, resume, timeout và audit** (`tests/test_tools_postgres.py`) vào scope nghiệm thu bên cạnh đo Spearman. |
| **UC-08** | 24 ca policy/DB | - Báo EX theo độ khó và vai trò; bổ sung bằng chứng ở tầng trả lời khi bị từ chối (nói rõ do quyền, không giả vờ "không có dữ liệu"). |
| **UC-09** | 16 test contract MCP + client demo | - Đã có nguồn bằng chứng có cấu trúc (`tests/test_uc09_eval.py`); đưa vào bước `--assemble` để xuất hiện đầy đủ trên báo cáo tổng hợp và Dashboard. |
| **UC-11** | 5 báo cáo + 11 câu sự kiện (10 có gold) | - Xuất riêng Recall@5 sự kiện, tỷ lệ citation (`event_refs`) hợp lệ và kiểm số liệu KPI khớp `sql_ref`. |

---

## 3. Quota thực tế & Nguyên tắc tiết kiệm có kiểm chứng

### 3.1. Không "ước lượng miệng" — Hiệu chuẩn đo đạc thực tế trước khi chạy Full
- **Hiệu chỉnh từ bản nháp cũ:**
  - `uc05` thực tế tốn **0 lượt LLM** (chạy DB-only với kế hoạch xác định).
  - `uc06-ex-full-paired` hiện chạy **30 × 2 = 60 lượt agent** (không phải 33 × 2).
  - `uc02-retrieval` ngoài 20 lượt trả lời/chiến lược còn có thể phát sinh lượt **judge** trên từng kết quả và lượt **query transform / planner tìm bổ sung** (`semantic_answer.py:48`) tùy chiến lược.
- **Khoản tiết kiệm có thể kiểm chứng (không cắt giảm bộ nghiệm thu):**
  1. **Tái dùng nhánh OFF/ON sau khi xác minh tương đương:**
     - Tiết kiệm **13 lượt agent** ở `uc02-ex-with-semantic` (lọc đúng 13 ID `metric_definition` từ `uc01-full` sau khi khóa chung gold, model, evaluator, config semantic ON và `knowledge_release`).
     - Tiết kiệm **30 lượt agent** ở `uc06-ex-full-paired` (tái dùng nhánh OFF từ `uc01-full` **chỉ sau khi** đã thống nhất đường chạy & comparator với `uc01`).
     - **Tổng tiết kiệm chắc chắn:** **43 lượt chạy agent** mỗi lượt Full Eval (chưa tính tiết kiệm khi chốt 1 chiến lược `hybrid` cố định cho UC-02 retrieval thay vì chạy lặp `vector,cascade`).
  2. **Chống lãng phí do lỗi giữa chừng:** Fail-fast khi gặp 401/403/hết quota cứng + resume đúng chỗ theo fingerprint tránh chạy lại từ đầu.
- **Bước hiệu chuẩn quota bắt buộc (Pilot Calibration):**
  - Trước khi chạy toàn bộ V1/V2, chạy một lát cắt đại diện nhỏ bằng `--case-id` (ví dụ: 3 câu UC-01, 2 câu UC-02 `hybrid`, 2 ca UC-03, 1 hội thoại UC-04, 3 cặp UC-06, 1 báo cáo UC-11).
  - Đo và ghi rõ: số **request chat**, số **request embedding**, **token vào/ra**, **số retry**, **tỷ lệ có usage (`usage_coverage`)** và **chi phí ước tính theo từng model** → từ đó nhân lên ngân sách chính xác cho cả hai lượt V1 và V2.

---

## 4. Kiến trúc Full Eval mới (To-Be): Modular · Fingerprint-Safe · Assemble-able

```mermaid
flowchart LR
    subgraph PRE["Bước 0: Preflight & Calibration"]
        PF["Kiểm tra DB snapshot, gold paths,\nknowledge_release, kết nối provider\n+ Chạy lát cắt --case-id đo quota"]
    end

    subgraph RUN["Pha 1: Chạy tách nhóm theo run_id (Resumable)"]
        G0["Group 0 · Free / Offline / DB-only\nUC-01 repair · UC-02 revision · UC-03 off\nUC-05 DB · UC-06 off · UC-07 · UC-08 · UC-09 · UC-11 off"]
        G1["Group 1 · Core Text-to-SQL & Safety\nUC-01 full (33q) · UC-01 attacks (6q)"]
        G2["Group 2 · Semantic & Reviewer (Reuse)\nUC-02 hybrid · UC-02 semantic-OFF (13q)\nUC-06 live (20q) · UC-06 with-Reviewer (30q)"]
        G3["Group 3 · Insights, Memory & Report\nUC-03 live · UC-04 full+acceptance · UC-11 full"]
    end

    subgraph STORE["Kho Artifact Cô Lập"]
        DIR["evals/runs/&lt;run_id&gt;/\n├── manifest.json (completeness vs acceptance)\n├── checkpoints/&lt;task&gt;.&lt;fp&gt;.jsonl\n├── reports/&lt;task&gt;.json (+ sha256)\n└── logs/&lt;task&gt;.stderr.log"]
    end

    subgraph ASM["Pha 2: Ghép & Kiểm định (--assemble)"]
        MERGE["• Kiểm đủ tập ID kỳ vọng & cùng fingerprint\n• Tính lại UC-02 delta & UC-06 paired từ report đích danh\n• Chi phí lượt tái dùng chỉ tính 1 lần\n• Xuất full_report.json + full_report.md"]
    end

    subgraph UI["Pha 3: Publish lên /evaluations"]
        DASH["1 Snapshot FULL (projection riêng)\n• Giữ nguyên uc (UC-01..UC-11) & biến thể\n• Có completeness, suite_fingerprint, mẫu số chỉ số\n• So sánh V1 vs V2 (EX theo UC + ca đổi kết quả)"]
    end

    PF --> G0 & G1 & G2 & G3
    G0 & G1 & G2 & G3 --> DIR
    DIR --> MERGE
    MERGE --> DASH
```

### 4.1. Chi tiết kỹ thuật của các thành phần mới

1. **Phân loại kết quả 3 trạng thái rõ ràng (không trộn lỗi hạ tầng):**
   - `business_pass`: chạy hoàn chỉnh và đạt tiêu chí nghiệp vụ.
   - `business_fail`: chạy hoàn chỉnh nhưng sai nghiệp vụ (giữ lại trong checkpoint khi `--resume`!).
   - `infra_error` / `blocked`: lỗi provider (`401/403/429`, timeout mạng, `unavailable`) → **không được tính vào EX, không được tính `passed=true` cho ca an toàn**, và tự động chạy lại khi `--resume`.
2. **Fingerprint tách biệt khỏi Credentials & Khóa đầu vào:**
   - **Tách hoàn toàn** `AGENT_API_KEY`, `EMBEDDING_API_KEY` khỏi `config_fingerprint()`.
   - **Khóa chặt trong fingerprint:** `dataset_snapshot`, `gold_hash`, `knowledge_release` thực tế (được xác minh từ DB), `model`, `endpoint/provider`, feature flags, hash mã nguồn runner & agent.
   - Checkpoint đặt tên theo `checkpoints/<task>.<task_fp[:12]>.jsonl`. Nếu đổi code/model/release → fingerprint mới → **tự động tạo checkpoint mới, tuyệt đối không trộn ca cũ**.
3. **Đơn vị Checkpoint phù hợp từng UC:**
   - **UC-01, UC-02, UC-03 live, UC-06 live:** checkpoint theo từng **case độc lập** (key = `case_id`).
   - **UC-06 paired:** checkpoint theo **(case_id, arm)** (`without_reviewer` / `with_reviewer`).
   - **UC-04:** checkpoint & thay thế theo **cả hội thoại** (`conversation_id`, tham khảo `evals/uc04/acceptance.py:28`).
   - **UC-11:** checkpoint theo **pha/case** (`report_id` / `event_question_id`).
4. **Fail-Fast & Backoff thông minh:**
   - Lỗi xác thực/quyền (`401/403`) hoặc hết quota cứng → dừng ngay mọi task dùng chung provider, giữ trạng thái `blocked`, lưu stderr vào `logs/<task>.stderr.log` và in tóm tắt ra terminal.
   - Rate limit tạm thời (`429`) → backoff có giới hạn (ví dụ tối đa 3 lần, tổng chờ giới hạn); nếu vẫn lỗi → dừng ở trạng thái `blocked` để `--resume`.
5. **Tách trạng thái `completeness` (Đủ dữ liệu đo) và `acceptance` (Đạt ngưỡng):**
   - `completeness = complete` khi mọi case kỳ vọng đều có kết quả nghiệp vụ hợp lệ (0 `infra_error`), đủ cặp ablation, cùng fingerprint.
   - `acceptance = passed | failed` phản ánh việc các chỉ số có đạt ngưỡng đặc tả hay không.
   - Nhờ tách 2 trạng thái này, một bản `v1-baseline` đo đầy đủ nhưng EX còn thấp (ví dụ 65%) vẫn hợp lệ hoàn toàn để làm **baseline** so sánh Regression!
6. **Publish Full Eval thật lên `/evaluations` (2 pha):**
   - **Pha A (Bắt buộc trước khi chạy V1/V2):** Tạo projection riêng trong `evals/dashboard.py` đọc trực tiếp `full_report.json` đã ghép, giữ nguyên `uc` (`UC-01`..`UC-11`), `ex_passed`, `tokens`, `latency_ms`, `review`, `trace` đã lọc, `dataset_snapshot`, `suite_fingerprint`, và trạng thái `completeness`. Chi phí của lượt tái dùng (UC-01 dùng lại cho UC-02/UC-06) chỉ tính **1 lần**. Các trường usage bị thiếu hiển thị là *"Chưa đo"* thay vì `0`.
   - **Pha B (Nâng cấp UI `/evaluations`):** Mở rộng `EvaluationsPage.tsx` hiển thị bảng chỉ số theo từng UC (EX, Recall@5, Reviewer F1, mẫu số từng chỉ số) và danh sách các ca đổi kết quả (`fail → pass`, `pass → fail`) khi chọn so sánh `v1-baseline` vs `v2-improved`.

---

## 5. Chiến lược chạy Regression (Mục 6.3)

### 5.1. So sánh các hướng tạo bản Regression (V1 vs V2)

| Hướng can thiệp | Ưu điểm | Nhược điểm | Khi nào chọn |
|---|---|---|---|
| **A. Sửa Prompt / Repair Rule** | Rẻ, kiểm soát tốt, không tăng độ trễ | Chỉ hiệu quả nếu context đã đúng mà SQL vẫn sai | Khi trace V1 cho thấy retrieval đúng nhưng SQL lỗi cú pháp/filter |
| **B. Bổ sung Semantic Layer (Join rule / Few-shot)** | **Khớp 100% ví dụ đặc tả mục 6.3**; chứng minh rõ giá trị RAG + trade-off EX vs latency/token | Cần khóa 2 `knowledge_release` sạch; few-shot phải tách khỏi bộ eval | Khi trace V1 cho thấy lỗi sai định nghĩa chỉ số, sai đường join, đếm trùng |
| **C. Đổi Model** | Khác biệt EX/latency/cost rất lớn | Tốn quota; yếu về mặt chứng minh kỹ thuật Agentic Engineering | Chỉ dùng làm phụ lục cost-quality nếu dư quota |
| **D. Đổi Kiến trúc / Workflow** | Giải quyết lỗi hệ thống sâu | Dễ phát sinh nhiều biến thay đổi cùng lúc | Chỉ chọn khi trace chứng minh lỗi nằm ở workflow (ví dụ routing/planner) |

### 5.2. Giao thức chốt cho Mục 6.3 (Khoa học & Kiểm soát biến sạch)
1. **Chạy đủ V1 (Baseline) trên toàn bộ bộ nghiệm thu** (bao gồm cả các task offline/DB rẻ để đầy đủ hồ sơ §6.3).
2. **Chẩn đoán lỗi có mục tiêu:** Phân tích các ca fail thật của V1; dùng `--case-id` (hoặc chọn cả hội thoại với UC-04) trên các ca lỗi tách riêng để kiểm tra giả thuyết sửa lỗi (giữ các ca dùng để chỉnh prompt/KB **tách biệt** khỏi tập nghiệm thu, không học thuộc đáp án).
3. **Chọn 1 can thiệp chính từ lỗi đã tái hiện** (giữ cố định **dataset, gold, bộ ca, evaluator và model**):
   - Ưu tiên **Semantic Layer (join rule / few-shot)** nếu lỗi nằm ở định nghĩa/join;
   - Hoặc **Prompt** nếu context đã đúng mà SQL vẫn sai;
   - Hoặc **Workflow** nếu trace chứng minh lỗi ở kiến trúc.
   - *(Nếu bắt buộc gộp >1 can thiệp do lỗi V1 nằm ở nhiều lớp riêng biệt, ghi rõ trong báo cáo đây là **hiệu ứng gộp** và liệt kê từng thay đổi.)*
4. **Chạy đủ V2 (Improved)** vào `evals/runs/v2-improved/`, chạy `--assemble --publish-dashboard` và xuất báo cáo so sánh V1 vs V2 (EX tổng, EX theo độ khó, chỉ số từng UC, latency P95, token trung bình, giải thích nhân quả).
5. **Tận dụng miễn phí 2 bảng Ablation có sẵn trong mỗi lượt:** UC-02 (Semantic OFF vs ON) và UC-06 (Reviewer OFF vs ON).

---

## 6. Thứ tự triển khai đề xuất (5 bước)

1. **Bước 1 — Sửa phân loại lỗi & khóa đầu vào:**
   - Tách `infra_error`/`blocked` khỏi `business_pass`/`business_fail` (sửa `uc01/runner.py:371`, `uc02/compare_ex.py`, `uc03/runner.py`).
   - Tách API key khỏi `config_fingerprint()`, khóa `knowledge_release` thực tế ở `semantic_layer.py`, đồng nhất đường dẫn gold UC-04.
   - Bổ sung các task nghiệm thu còn thiếu (`test_knowledge_revision.py`, `uc04/acceptance.py`, `test_tools_postgres.py`).
2. **Bước 2 — Hoàn thiện Checkpoint, Fail-Fast & `--assemble`:**
   - Tạo `evals/checkpoint.py` gắn fingerprint, hỗ trợ fail-fast 401/403/429 + backoff, lưu cô lập theo `evals/runs/<run_id>/`.
   - Viết `--assemble` kiểm tra `completeness` vs `acceptance` và publish projection `FULL` thật lên `/evaluations`.
3. **Bước 3 — Xác minh tương đương rồi mới khử trùng lặp:**
   - Thống nhất đường chạy (có semantic layer) & comparator EX giữa `uc01/runner.py` và `uc06/compare.py`.
   - Sửa `uc02/compare_ex.py` và `uc06/compare.py` nhận report đích danh thay vì quét `mtime` → kích hoạt tiết kiệm 43 lượt agent.
4. **Bước 4 — Hiệu chuẩn đo quota (Pilot):**
   - Chạy lát cắt `--case-id` sau khi qua preflight để đo chính xác request chat/embed/judge, token, usage coverage và chi phí.
5. **Bước 5 — Chạy V1 → Chẩn đoán & Can thiệp có kiểm soát → Chạy V2:**
   - Hoàn tất hồ sơ Regression Mục 6.3 và đưa lên Dashboard `/evaluations` để so sánh trực tiếp.
