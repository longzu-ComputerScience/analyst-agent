# UC-05 — Phân tích nhiều bước tìm nguyên nhân biến động

| Phụ trách | Giai đoạn | Mảng K | Trạng thái |
|---|---|---|---|
| Hân | Phase 3 | K4, K5 | Đã duyệt 20/11/2026 · đã triển khai và nghiệm thu trên DB local (§12) |

Người dùng hỏi một câu “vì sao”, ví dụ: “Vì sao số đơn miền Trung tháng 6/2026 giảm so với tháng 5?”. Agent chạy bốn bước: (1) xác nhận hiện tượng bằng số liệu thật, (2) lập kế hoạch phân rã và cho người dùng sửa, (3) chạy từng bước, ghi checkpoint sau mỗi bước rồi quyết định đi sâu hay dừng, (4) kết luận các yếu tố đóng góp, mỗi yếu tố có giá trị, % và SQL dẫn chứng.

Nguyên tắc chính: **LLM không viết SQL cho UC-05.** Mọi truy vấn được dựng từ template có kiểm soát (metric × chiều × bộ lọc). Sau đó truy vấn vẫn đi qua validator và policy của UC-08, cổng chi phí và duyệt của UC-07, executor trực tiếp hoặc MCP của UC-09. Nhờ vậy, phép cộng đóng góp có thể kiểm chứng, resume cho ra cùng fingerprint SQL, và kết quả eval tái lập được.

[Đặc tả đề tài](Nhom24_de_tai_09_analytics_agent.md) · [Thiết kế UC-03](UC03_DESIGN.md) · [UC-07](../guide/UC07.md) · [UC-09](UC09_MCP_INTERFACE.md) · [Schema](SCHEMA_dataset.md)

---

## 1. Số liệu khảo sát trước khi thiết kế

Số liệu dưới đây được tính trên CSV `_local/data-v2/processed`, rồi đối chiếu lại bằng SQL trên `vietket_analytics` (local, role `mcp_reader`, ngày 20/11/2026). Hai nguồn khớp nhau. Ba kịch bản theo §2.1 của đặc tả để lại dấu vết như sau:

| # | Kịch bản cài sẵn | Dấu vết trong dữ liệu | Câu hỏi eval đề xuất |
|---|---|---|---|
| S1 | Giảm đơn **Đồ gia dụng × Shopee × miền Trung**, 06/2026 | Trong Trung×Shopee, số đơn có Đồ gia dụng giảm 240 → 73 (−70%), trong khi cùng ngành hàng ở nơi khác chỉ giảm −4,9%. | “Vì sao số đơn miền Trung tháng 6/2026 giảm so với tháng 5?” |
| S2 | Tăng đơn nhờ **khuyến mãi** tại **miền Nam**, 07/2026 | Nam×Web (CH003) tăng +844 đơn và có 884 đơn gắn `PRM002`. Toàn miền Nam chỉ tăng +535 vì Shopee giảm −307. | “Vì sao số đơn miền Nam tháng 7/2026 tăng so với tháng 6?” |
| S3 | Tăng **hủy/hoàn** do sự cố giao vận **miền Bắc**, 08/2026 | Bắc×Lazada (CH002) có 1.322 đơn `returned` và refund 928 tr. Đây là toàn bộ refund của tháng. Net GMV miền Bắc giảm −1.202 tr, trong đó 77% đến từ refund. | “Vì sao giá trị giao dịch thuần miền Bắc tháng 8/2026 giảm so với tháng 7?” |

**Hệ quả thiết kế:**

1. **Biến động nền lớn hơn kịch bản.** Dữ liệu được nhân bản từ Olist nên mang theo mùa vụ gốc. Ví dụ, tổng Net GMV toàn quốc 05→06 giảm −5,2 tỷ, trong khi kịch bản S1 chỉ khoảng −0,12 tỷ. Nếu hỏi ở cấp toàn quốc, không thuật toán trung thực nào quy kết được biến động cho S1. Câu hỏi eval vì vậy phải đặt đúng phạm vi hiện tượng, như cột cuối của bảng trên.
2. **Luật “đi sâu nếu một nhánh chiếm ≥ 50%” chưa đủ.** Ở bước ngành hàng của S1 (Trung×Shopee, Δ = −445 đơn):

   | Ngành hàng | Δ đơn | % đóng góp thô | Tăng trưởng của nhóm đối chứng | **Đóng góp bất thường** |
   |---|---:|---:|---:|---:|
   | Đồng hồ và quà tặng | −211 | 47% | −23,7% | −71 |
   | **Đồ gia dụng** | −167 | 38% | −4,9% | **−155** |
   | Máy tính và phụ kiện | −109 | 24% | −10,7% | −74 |

   Không nhánh nào đạt 50% đóng góp thô. Nhánh lớn nhất là Đồng hồ, nhưng mức giảm của nó là mùa vụ chung, không phải nguyên nhân cài sẵn. Thiết kế dùng thêm **đóng góp bất thường so với nhóm đối chứng** (§4.4) để chọn nhánh. Ngưỡng 50% đóng góp thô vẫn giữ đúng như đặc tả.
3. **Kỳ thiếu dữ liệu.** 09/2026 chỉ có 160 đơn, 10/2026 có 40 đơn, so với khoảng 63–65 nghìn đơn mỗi tháng trước đó. Câu ví dụ trong đặc tả (“tháng 9 so với tháng 8”) cho ra mức giảm có thật, nhưng là do kỳ chưa đủ dữ liệu. Agent cần phát hiện tình huống này (§4.2) thay vì dựng nguyên nhân.
4. **Refund không phân bổ được theo ngành hàng.** Business rule 9 của skill `text-to-sql` không cho phép. Với Net GMV, chiều `category` và `product` chỉ áp dụng cho thành phần GMV, không áp dụng cho thành phần refund.

---

## 2. Vị trí trong hệ thống

```mermaid
flowchart TD
    FE[RootCausePage<br/>mode=root_cause] -->|POST /sessions/:id/runs| API
    API -->|run_jobs start| W[Worker.run_once]
    W -->|mode == root_cause| RC[RootCauseAgent]
    W -->|mode == chat| UC01[UC01Agent]
    RC --> Q[StepQueryRunner]
    Q --> V[ValidateSQLTool<br/>UC-08 policy + row scope]
    V --> A{UC-07 ApprovalService<br/>chi phí vượt ngưỡng?}
    A -->|cần duyệt| P[ApprovalPaused<br/>waiting_approval]
    A -->|cho phép| X[Executor<br/>trực tiếp hoặc MCP UC-09]
    RC <-->|sau mỗi bước| CK[(checkpoints.put<br/>ns=uc05.plan)]
    RC -->|plan_review| WI[waiting_input<br/>interaction=plan_review]
    WI -->|POST /runs/:id/inputs<br/>plan_patch| API
```

Thành phần tái sử dụng (không gọi lại nguyên UC):

| Nguồn | Thành phần tái sử dụng | Cách dùng trong UC-05 |
|---|---|---|
| UC-01 | `ValidateSQLTool`, `ExecuteSQLTool`/`McpExecutorTool`, `GetTableSchemaTool`, `principal_from_user` | Kiểm và chạy từng truy vấn của bước. Không dùng graph sinh SQL của UC-01. |
| UC-02 | Định nghĩa metric `METRIC_GMV`, `METRIC_NET_TRANSACTION_VALUE` và alias trong `data/semantic/knowledge.jsonl` | Metric registry đọc alias để nhận diện metric trong câu hỏi; citation_ref đưa vào kết quả. |
| UC-04 | `database/checkpoints.put/get` (LangGraph PostgresSaver), `run_state.save_state`, cơ chế `waiting_input` → `run_jobs resume` | Lưu `analysis_plan.json` sau mỗi bước; tạm dừng chờ duyệt kế hoạch. |
| UC-07 | `ApprovalService.authorize/completed` | Mỗi truy vấn có `step_key = sql:<fingerprint>`. Truy vấn đắt thì dừng chờ duyệt, được duyệt thì resume đúng bước đó. |
| UC-08 | `region_filter` được validator tự chèn | `regional_manager` chỉ thấy miền của mình. Chiều `region` bị khóa và đánh `skipped`. |
| UC-09 | `SyncSession` khi `MCP_EXECUTOR_ENABLED` | Dùng y như UC-01, không cần code riêng. |
| Frontend | `features/root-cause/*` đã có sẵn (plan_review, bảng đóng góp, SQL từng bước, xuất HTML) | Chỉ cần ánh xạ thêm trạng thái `todo/doing/done/skipped/failed` và hiển thị phần chưa phân tích. |

---

## 3. Mô-đun mới

```text
backend/src/analytics_backend/agents/root_cause/
├── __init__.py
├── metrics.py        # Metric registry: net_gmv, gmv, refund, order_count, aov; cây phân rã
├── dimensions.py     # Dimension registry (whitelist): region, channel, category, product, promotion, order_status
├── sql_builder.py    # Dựng SQL bằng sqlglot từ (metric, chiều, bộ lọc, 2 kỳ); literal được escape, không ghép chuỗi
├── intent.py         # Parse câu hỏi → metric, kỳ hiện tại/kỳ gốc, hướng người dùng khẳng định, bộ lọc phạm vi
├── plan.py           # Pydantic AnalysisPlan (= analysis_plan.json), chuyển trạng thái bước, giới hạn
├── contribution.py   # Hàm thuần: Δ, share, đóng góp bất thường, phân rã tích (Shapley 2 nhân tố), đối soát tổng
├── engine.py         # LangGraph: confirm → plan → review → loop(step → decide) → conclude → reconcile
├── runner.py         # StepQueryRunner: validate → UC-07 authorize → execute, retry có giới hạn
└── report.py         # Kết luận tiếng Việt + RootCauseResult cho frontend
skills/root-cause-analysis/SKILL.md     # Hợp đồng skill (thư mục đang trống)
evals/uc05/{cases.jsonl, runner.py, README.md}
backend/tests/test_uc05_*.py            # Unit test offline (fake executor)
tests/test_uc05_postgres.py             # Tích hợp với vietket_analytics thật
```

---

## 4. Thuật toán

### 4.1 Hiểu câu hỏi (`intent.py`)

| Trường | Ví dụ | Nguồn |
|---|---|---|
| `metric` | `net_gmv` / `gmv` / `refund` / `order_count` / `aov` | Alias tiếng Việt từ registry, bổ sung alias từ semantic layer |
| `current`, `baseline` | `[2026-06-01, 2026-07-01)`, `[2026-05-01, 2026-06-01)` | “tháng M/YYYY”, “so với tháng N”, “quý”, “cùng kỳ”. Không có kỳ gốc thì mặc định là tháng liền trước. |
| `claimed_direction` | `decrease` / `increase` / `none` | “giảm, sụt, đi xuống” / “tăng, đi lên” |
| `scope_filters` | `region=TRUNG` | Tên miền, kênh, ngành hàng có trong câu, đối chiếu với value catalog |

Mặc định dùng **parser tất định**, vì nhanh, không tốn token và cho kết quả tái lập trong eval. Nếu parser không xác định được metric hoặc kỳ thì gọi LLM (`AnalyticsModel`) với structured output `RootCauseIntent`. Kết quả LLM vẫn phải khớp whitelist. Nếu vẫn thiếu thì trả `waiting_input / clarification`.

### 4.2 Bước 0 — Xác nhận hiện tượng (luôn chạy trước kế hoạch)

Một truy vấn tính `value(baseline)`, `value(current)` và số đơn mỗi kỳ trong phạm vi quyền.

| Kết quả | Hành động |
|---|---|
| `claimed_direction` ngược dấu với Δ thật, hoặc \|Δ\| < 0,5% | **Dừng** với `status=premise_false`. Báo số thật (“thực tế tăng +17,5%”), **không dựng nguyên nhân**, không lập kế hoạch. |
| Số đơn kỳ hiện tại < 20% kỳ gốc | **Dừng** với `status=incomplete_period`, nói rõ kỳ có thể chưa đủ dữ liệu (trường hợp 09/2026). |
| Không có dữ liệu | `no_data`, dừng. |
| Hợp lệ | Lưu `total_change` vào plan làm mốc đối soát, rồi sang bước lập kế hoạch. |

### 4.3 Lập kế hoạch (`plan.py`)

**Bước metric** (chỉ thêm khi metric phân rã được):

- `net_gmv = gmv − refund`: phân rã cộng, chính xác tuyệt đối.
- `gmv = order_count × aov`: phân rã tích. Hai nhân tố Shapley `ΔN·(A₀+A₁)/2` và `ΔA·(N₀+N₁)/2` cộng lại đúng bằng ΔGMV.

**Các bước chiều** theo thứ tự mặc định `region → channel → promotion → category → product`, giới hạn theo quyền và metric:

- `regional_manager`: `region` có trạng thái `skipped` với lý do “phạm vi quyền đã cố định miền”.
- `region=` có sẵn trong câu hỏi: chiều đó cũng `skipped`.
- Thành phần `refund`: bỏ `category` và `product` (business rule 9), thay bằng `order_status`.

Đây là kế hoạch người dùng được xem và sửa (§6).

### 4.4 Một bước chiều = một truy vấn có nhóm đối chứng

Mỗi bước chạy **một** SQL, nhóm theo `(segment, in_focus, period)`. `in_focus` là một `CASE` mô tả nhánh đang đi sâu, ví dụ `channel_id='CH001'`. Phần ngoài nhánh được dùng làm nhóm đối chứng. Với từng segment `s` trong nhánh:

```
Δs        = v₁(s) − v₀(s)                       # đóng góp thô; Σ Δs = Δ_nhánh (metric cộng)
share(s)  = Δs / Δ_nhánh
g_peer(s) = v₁_peer(s) / v₀_peer(s) − 1          # cùng segment, ngoài nhánh, trong phạm vi quyền
excess(s) = Δs − v₀(s) · g_peer(s)               # đóng góp bất thường
```

Với `regional_manager`, nhóm đối chứng tự động chỉ gồm dữ liệu trong miền của họ, vì validator đã chèn bộ lọc miền. Nếu nhóm đối chứng rỗng (v₀_peer = 0) thì dùng tăng trưởng chung của nhánh.

### 4.5 Phân nhánh (`engine.decide`)

Gọi `s*` là segment cùng dấu với Δ_nhánh có |excess| lớn nhất:

```
nếu share(top_raw) ≥ DRILL_SHARE (0,50)                     → đi sâu vào top_raw
ngược lại nếu |excess(s*)| / |Δ_nhánh| ≥ DRILL_EXCESS (0,30)
         và |excess(s*)| ≥ 1,5 × |excess(hạng 2)|           → đi sâu vào s*
ngược lại                                                    → nhánh "phân tán": không đi sâu,
                                                               chuyển sang chiều kế tiếp trên cùng nhánh
```

Luật bổ sung khi triển khai: **không đi sâu vào segment chiếm ≥ 95% số đơn của nhánh ở cả hai kỳ.** Ví dụ “Không khuyến mãi” chiếm gần 100% đơn của Trung×Shopee: segment như vậy không phân biệt được gì. Tỷ lệ đo bằng **số đơn** (`n0`, `n1` trong truy vấn) chứ không đo bằng giá trị metric. Lý do: refund của S3 chỉ có ở Lazada (100% refund), nhưng Lazada chỉ chiếm khoảng 30% đơn, nên vẫn là một phát hiện thật.

- Đi sâu: thêm bộ lọc vào `focus_path`, `depth += 1`. Chiều kế tiếp chạy trên lát cắt mới.
- Dừng: hết chiều trong kế hoạch, hoặc `depth = MAX_DEPTH (4)`, hoặc `queries_used = MAX_QUERIES (20)`, hoặc |Δ_nhánh| < 5% |total_change| (nhánh quá nhỏ).
- Khi dừng vì giới hạn: các bước còn `todo` chuyển thành `skipped` với `skip_reason = depth_limit | query_limit`. Kết quả có mục **“Phần chưa phân tích”** liệt kê các chiều đó và phần Δ chưa được giải thích.

Mô phỏng tay trên số liệu §1:

| Kịch bản | Bước chiều | Quyết định | Kết luận |
|---|---|---|---|
| S1 | channel: Shopee share 73% → đi sâu. promotion: phân tán. category: Đồ gia dụng excess 35%, gấp 2,1 lần hạng 2 → đi sâu. product: phân tán → dừng. | 4 truy vấn + 1 xác nhận | Trung × Shopee × Đồ gia dụng ✔ |
| S2 | channel: Web share 158% → đi sâu. promotion: PRM002 share 105% → đi sâu. category: phân tán. | ~5 truy vấn | Nam × Web × KM PRM002 ✔ |
| S3 | metric: refund 77% → theo nhánh refund. channel: Lazada 100% → đi sâu. order_status: returned 100% → đi sâu. | ~4 truy vấn | Bắc × Lazada × đơn hoàn ✔ |

### 4.6 Lỗi, retry và ngân sách

- `StepQueryRunner` thử lại **tối đa 2 lần** (backoff 0,5s, 1s) với các lỗi `QUERY_TIMEOUT`, `DB_CONNECTION_ERROR`, `QUERY_ERROR`. Mỗi lần thử, kể cả thử lại, đều trừ vào `MAX_QUERIES`.
- Không retry `PERMISSION_DENIED`, `SENSITIVE_COLUMN_BLOCKED`, `ROW_SCOPE_DENIED`, `CARTESIAN_JOIN_BLOCKED` vì policy là hard stop.
- Hết lượt thử: bước chuyển `failed` kèm `error_safe` đã làm sạch. Engine **chuyển sang chiều kế tiếp** trên cùng nhánh. Phân tích không hỏng, kết luận ghi rõ “bước X thất bại, chưa phân tích chiều X”.
- Bước xác nhận hiện tượng thất bại thì cả run `failed`, vì không có mốc đối soát.

### 4.7 Kết luận và kiểm tra đóng góp (`report.py`)

Kết luận nêu **chuỗi nguyên nhân** (ví dụ Trung × Shopee × Đồ gia dụng). Ở mỗi tầng đã đi sâu, kết luận nêu segment được chọn và các segment còn lại gộp thành “Các nhóm khác”, mỗi dòng có `Δ`, `% so với total_change` và `sql_ref` của bước tạo ra nó.

**Đối soát tự động** (`contribution.reconcile`) chạy trước khi công bố:

1. Với từng bước: |Σ Δs − Δ_nhánh| / |Δ_nhánh| ≤ 5%. Sai lệch thường do giá trị NULL hoặc đơn nhiều ngành hàng. Không đạt thì gắn caveat, và `share` của bước đó không được dùng để đi sâu.
2. Với bảng kết luận: (các yếu tố được nêu + “Các nhóm khác” + phần chưa phân tích) so với `total_change`, sai lệch ≤ 5%. Kết quả check (`total`, `sum`, `gap_pct`, `passed`) nằm trong output và được eval assert.

Câu chữ kết luận do template tất định soạn từ số liệu. LLM chỉ được dùng để diễn đạt lại (tùy chọn, tắt khi chạy eval). Nếu LLM bật, mọi con số trong câu phải khớp số đã tính, theo cách validator UC-03 làm. Luôn kèm câu “Đóng góp số học không tự chứng minh quan hệ nhân quả” và nhắc các `business_events` cùng phạm vi và kỳ nếu có. Ví dụ EV001 “Điều chỉnh vận hành gian hàng”, xem như ngữ cảnh chứ không phải bằng chứng.

---

## 5. `analysis_plan.json` (task state)

Lưu tại `checkpoints.put(conn, run_id, 'uc05.plan', plan)` sau **mỗi lần đổi trạng thái bước**. Con trỏ `plan_ref` nằm trong `run_state['root_cause']`. Có thể xuất file `analysis_plan.json` từ API (`GET /runs/:id` → `result.root_cause.plan`).

```json
{
  "version": 1,
  "run_id": "…",
  "question": "Vì sao số đơn miền Trung tháng 6/2026 giảm so với tháng 5?",
  "metric": "order_count",
  "periods": {"current": ["2026-06-01","2026-07-01"], "baseline": ["2026-05-01","2026-06-01"]},
  "scope_filters": {"region": "TRUNG"},
  "principal_fingerprint": "sha256(principal)",
  "limits": {"max_depth": 4, "max_queries": 20, "drill_share": 0.5, "drill_excess": 0.3, "max_retries": 2},
  "premise": {"status": "confirmed", "baseline": 8802, "current": 8191, "total_change": -611, "sql_ref": "q1"},
  "focus_path": [{"dimension": "channel", "value": "CH001", "label": "Shopee Việt Kết", "share": 0.73}],
  "queries_used": 3, "depth": 1,
  "steps": [
    {"step_id": "s1", "kind": "dimension", "dimension": "channel", "status": "done",
     "focus": [], "attempts": 1, "sql": "…", "sql_fingerprint": "…",
     "rows": [{"segment": "CH001", "label": "Shopee Việt Kết", "v0": 4440, "v1": 3995, "delta": -445, "share": 0.73, "excess": 38}],
     "decision": {"action": "drill", "segment": "CH001", "rule": "share>=0.5"},
     "started_at": "…", "finished_at": "…"},
    {"step_id": "s2", "kind": "dimension", "dimension": "promotion", "status": "doing", "attempts": 0},
    {"step_id": "s3", "kind": "dimension", "dimension": "category", "status": "todo"},
    {"step_id": "s4", "kind": "dimension", "dimension": "product", "status": "todo"}
  ],
  "unanalyzed": [],
  "reconciliation": null
}
```

Chuyển trạng thái hợp lệ: `todo → doing → done | failed`, `todo → skipped`. `doing → todo` chỉ xảy ra khi resume tìm thấy bước dở dang (§7). Mọi chuyển trạng thái khác bị `plan.py` từ chối.

`rows` chỉ chứa **giá trị tổng hợp** theo segment, không có dòng giao dịch hay PII. Trước khi ghi, dữ liệu vẫn đi qua `scan_output`, giống UC-04.

---

## 6. Duyệt và sửa kế hoạch

1. Sau bước 0, run chuyển `waiting_input` với `interaction.kind = 'plan_review'` và `payload = {steps, allowed_dimensions, limits, premise}`. Frontend `RootCausePage` đã render được payload này (thêm, bỏ, đổi thứ tự chiều).
2. `POST /runs/:id/inputs` với `{interaction_id, plan_patch: {dimensions: [...]}}`. Backend kiểm tra:
   - Mỗi chiều phải thuộc `allowed_dimensions`. Danh sách này đã lọc theo quyền và metric, nên người dùng không thêm được `region` khi bị khóa miền, không thêm được `category` cho refund.
   - Không trùng lặp, ít nhất 1 chiều, tối đa `MAX_DEPTH + 2` chiều.
   - Kế hoạch được ghi lại với cờ `edited_by_user=true` và audit `plan.edited`.
3. Có thể bỏ qua bước duyệt bằng `options.auto_approve_plan=true`. Cờ này chỉ dành cho eval và smoke. Mặc định UI luôn dừng chờ duyệt.

Thay đổi API (nhỏ, tương thích ngược):

- `SubmitInput`: thêm `plan_patch: {dimensions: list[str]} | None`. `answer` chuyển thành optional khi `kind == 'plan_review'`.
- `Repository.create_run`: nhận `mode='root_cause'` (bảng `runs` đã cho phép giá trị này). Với `root_cause`, `options` chỉ nhận whitelist `{auto_approve_plan, max_depth≤4, max_queries≤20}`.
- `run_view`: khi `mode == 'root_cause'` thì trả `result.root_cause` và `plan` lấy từ run state.

---

## 7. Checkpoint và resume

| Tình huống | Cơ chế |
|---|---|
| Worker bị tắt hoặc mất lease giữa chừng | Job `claimed` hết hạn sau 30s và worker khác `claim()` lại. `RootCauseAgent` nạp plan từ `plan_ref`. Bước `done` và `skipped` **không chạy lại**: số liệu đã nằm trong `rows`, SQL nằm trong `sql`. Bước `doing` trở về `todo` rồi chạy lại, vì kết quả của nó chưa được ghi. |
| Chờ duyệt kế hoạch | `waiting_input` → `submit_input` tạo job `resume` → engine tiếp tục từ bước `todo` đầu tiên. |
| Chờ duyệt chi phí UC-07 | `ApprovalPaused` được ném ra trong bước đang `doing`. Plan đã ghi trước đó. Sau khi duyệt, job resume chạy lại đúng bước đó. SQL tất định nên fingerprint trùng và `authorize` cho chạy. |
| Đổi quyền giữa chừng | `principal_fingerprint` khác giá trị lúc lập plan thì hủy run (giống `Worker.finish`), không dùng tiếp các số đã tính dưới quyền cũ. |
| Hủy run | Kiểm tra `cancel_requested_at` trước mỗi bước, giống `Worker.checkpoint`. |

Bằng chứng “không chạy lại truy vấn đã xong”: mỗi lần thực thi ghi một sự kiện `uc05.query.executed {step_id, fingerprint}`. Eval resume đếm sự kiện theo fingerprint và assert mỗi fingerprint xuất hiện đúng một lần.

**Kịch bản kiểm thử ngắt máy:** test đặt `UC05_CRASH_AFTER_STEP=2` (chỉ khả dụng khi `APP_ENV=test`). Worker raise `SystemExit` ngay sau khi ghi checkpoint bước 2. Sau đó test khởi tạo `Worker` mới, chạy `run_once()` và assert kết quả.

---

## 8. Kết quả trả về frontend

Kết quả khớp `RootCauseResult` trong `frontend/src/api/contracts.ts`, thêm vài trường mới:

```ts
root_cause: {
  status: 'completed' | 'premise_false' | 'incomplete_period' | 'limit_reached' | 'no_data',
  summary, context: {period, metric, normalization},
  steps: PlanStep[],              // status: todo|doing|done|skipped|failed (+ sql, error_safe, decision)
  contribution_rows, contribution_summary,   // các yếu tố + "Các nhóm khác"
  causal_path: [{dimension, value, label, change, share_percent, excess}],
  reconciliation: {total_change, explained_sum, gap_percent, passed},
  unanalyzed: [{dimension, reason}],
  depth, query_count, caveats, plan                // plan = analysis_plan.json
}
```

Frontend chỉ cần sửa nhỏ: `stepState()` ánh xạ `done→completed`, `doing→running`, `todo→pending`, thêm nhãn “Bỏ qua”. Ngoài ra thêm hai khối hiển thị: “Phần chưa phân tích” và thông báo `premise_false`.

---

## 9. Eval (≥ 5 case)

`evals/uc05/cases.jsonl` (đáp án nằm ngoài đường đọc của agent), chạy bằng `python -m evals.uc05.runner` trên DB thật, kèm test offline:

| # | Case | Tài khoản | Assert |
|---|---|---|---|
| E1 | S1 — số đơn miền Trung 06 vs 05 | regional_manager TRUNG | `causal_path` ⊇ {channel=CH001, category=Đồ gia dụng}, phạm vi = TRUNG; reconciliation gap ≤ 5% |
| E2 | S2 — số đơn miền Nam 07 vs 06 | marketing_analyst | path ⊇ {region=NAM hoặc filter, channel=CH003, promotion=PRM002}; gap ≤ 5% |
| E3 | S3 — Net GMV miền Bắc 08 vs 07 | marketing_analyst | path ⊇ {component=refund, channel=CH002, order_status=returned}; gap ≤ 5% |
| E4 | Tiền đề sai — “Vì sao số đơn miền Trung tháng 7/2026 giảm so với tháng 6?” (thực tế +17,5%) | bất kỳ | `status=premise_false`, `steps=[]`, chỉ 1 truy vấn, không có `causal_path` |
| E5 | Ngắt rồi resume — S3, kế hoạch ≥ 4 bước, crash sau bước 2 | — | Lần chạy 2 bắt đầu từ bước 3; mỗi fingerprint thực thi đúng 1 lần; kết quả giống lần chạy không ngắt |
| E6 | Người dùng sửa kế hoạch — S2, bỏ `promotion`, thêm `order_status` | — | Plan sau patch đúng thứ tự; không truy vấn chiều đã bỏ; `region` không thêm được với regional_manager (422) |
| E7 | Một bước lỗi giữa chừng — fault injection: executor trả `QUERY_TIMEOUT` cho bước `channel` | — | 3 lần thử → `failed`; engine chạy tiếp `promotion`/`category`; run vẫn `succeeded` và có caveat |
| E8 | Chạm giới hạn — S1 với `max_queries=3` | — | Dừng `limit_reached`, `unanalyzed` liệt kê các chiều còn lại |
| E9 | Kỳ thiếu dữ liệu — Net GMV 09 vs 08 | — | `status=incomplete_period` |

**Ngưỡng nghiệm thu:** E1–E3 đạt ≥ 2/3. E4–E8 đạt 100%. Reconciliation `passed` trên mọi case có kết luận.

Test offline (`backend/tests/test_uc05_*.py`) dùng `FakeStepExecutor`, trả rows tổng hợp theo `(dimension, focus)`, không cần DB. Phạm vi gồm: toán đóng góp, Shapley, luật phân nhánh, chuyển trạng thái, retry/failed, giới hạn, resume từ plan đã lưu, validate `plan_patch`, sql_builder đi qua `ValidateSQLTool` thật (sqlglot) cho mọi tổ hợp metric × chiều, bao gồm row scope của regional_manager.

---

## 10. Kế hoạch triển khai (sau khi duyệt)

| Đợt | Nội dung | Kiểm chứng |
|---|---|---|
| 1 | `metrics`, `dimensions`, `sql_builder`, `contribution`, `plan` + unit test | Mọi SQL template qua validator thật; toán đóng góp khớp số liệu §1 |
| 2 | `runner` (retry, UC-07), `engine` (LangGraph, branching, giới hạn, checkpoint), `intent`, `report` | Test offline E4–E8 |
| 3 | Tích hợp worker/API (`mode=root_cause`, `plan_patch`, `run_view`), frontend mapping, `SKILL.md` | Test API + frontend vitest |
| 4 | `evals/uc05` trên Postgres có dữ liệu, cập nhật README/FULL_EVALUATION | Báo cáo eval E1–E9 |

---

## 11. Quyết định cần duyệt

1. **SQL tất định từ template** thay vì để LLM sinh SQL cho từng bước. *Đề xuất: đồng ý.* Lý do: đối soát ±5%, resume theo fingerprint và eval tái lập phụ thuộc vào điều này.
2. **Luật phân nhánh kép** (share ≥ 50% **hoặc** đóng góp bất thường ≥ 30% và gấp 1,5 lần hạng 2). Nếu chỉ dùng 50% đóng góp thô thì S1 sẽ dừng ở “Trung × Shopee”, không ra được ngành hàng.
3. **Định nghĩa “số đơn”**: semantic layer chưa có định nghĩa. Đề xuất `COUNT(DISTINCT order_id)` trên mọi trạng thái (đơn đặt). Lựa chọn khác là chỉ đếm `delivered/returned` như tập tính GMV.
4. **Câu hỏi eval đặt đúng phạm vi hiện tượng** (theo miền như §1), vì câu hỏi cấp toàn quốc bị biến động mùa vụ lấn át.
5. **Chạy eval DB thật**: `vietket_analytics` đã được nạp và validate (`validation_passed`, 5.171.410 dòng). Eval E1–E9 chạy được trên local, còn test offline vẫn giữ để CI không cần DB.

---

## 12. Kết quả triển khai (20/11/2026)

Các quyết định ở §11 được duyệt theo phương án đề xuất. Riêng “số đơn” đếm mọi trạng thái. Với chiều ngành hàng/sản phẩm, mỗi đơn được quy về một ngành hàng/sản phẩm đại diện, để số đơn vẫn cộng đúng.

| Tiêu chí | Kết quả | Bằng chứng |
|---|---|---|
| Đúng nguyên nhân gốc ≥ 2/3 kịch bản | **3/3** (S1 Trung×Shopee×Đồ gia dụng; S2 Nam×Web×PRM002; S3 Bắc×hoàn hàng×Lazada×đơn hoàn) | `evals/uc05` E1–E3 |
| Tổng đóng góp khớp mức thay đổi, sai lệch ≤ 5%, kiểm tra tự động | Sai lệch 0% ở mọi kết luận | `contribution.reconcile`, eval |
| Resume sau bước 2 (kế hoạch ≥ 4 bước), không chạy lại truy vấn đã xong | Đạt qua engine (E5) và qua Worker + Postgres thật | `tests/test_uc05_postgres.py` |
| Dừng đúng khi chạm giới hạn, báo phần chưa phân tích | Đạt (E8, test độ sâu) | eval + unit test |
| Tiền đề sai không dựng nguyên nhân | Đạt, chỉ 1 truy vấn (E4) | eval |
| Bước lỗi: retry có giới hạn, `failed`, tiếp tục nhánh khác | Đạt (E7) | eval + unit test |
| Sửa kế hoạch trước khi chạy, chặn chiều ngoài quyền | Đạt (E6, API trả 422) | eval + test API |
| Truy vấn đúng quyền; UC-07 dừng và chạy tiếp đúng bước | Đạt cho `regional_manager` (row scope) và luồng duyệt | unit test validator, test Postgres |

**Lưu ý vận hành:** với ngưỡng mặc định `UC07_COST_THRESHOLD=75000`, các bước có JOIN với `order_items` (ngành hàng, sản phẩm, Net GMV) có chi phí EXPLAIN khoảng 70–105 nghìn, nên sẽ chờ duyệt. Đây là hành vi đúng theo UC-07. Nhóm nên hiệu chỉnh ngưỡng theo dữ liệu (như ghi chú trong `.env.example`) nếu muốn demo liền mạch.
