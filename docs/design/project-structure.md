# Cấu trúc dự án và các điểm tích hợp

[Cây thư mục tóm tắt trong README](../../README.md#cấu-trúc-repository) · [Mô tả use case](Nhom24_de_tai_09_analytics_agent.md#3-danh-sách-use-case)

## Cây hiện tại

Ảnh chụp cây file của nhánh `chore/ci-qa-pr14` tại thời điểm viết tài liệu, gồm các file Git đang theo dõi còn hiện diện và tài liệu này. **[chung]** đánh dấu nơi nhiều use case có thể sửa chồng hoặc cần thống nhất hành vi. Thư mục UI hiện có có thể đang dùng dữ liệu mẫu.

```text
AnalyticAIAgent/
├── .github/
│   └── pull_request_template.md
├── backend/
│   ├── src/
│   │   └── analytics_backend/
│   │       ├── agents/
│   │       │   ├── text_to_sql/  # Nam · UC-01 · Phase 1
│   │       │   │   ├── __init__.py
│   │       │   │   ├── answer_text.py
│   │       │   │   ├── graph.py  # [chung] routing và chạy graph
│   │       │   │   ├── narration.py
│   │       │   │   ├── nodes.py  # [chung] đầu vào sinh SQL và thực thi
│   │       │   │   ├── prompts.py
│   │       │   │   ├── state.py  # [chung] trạng thái graph
│   │       │   │   └── support.py
│   │       │   └── __init__.py
│   │       ├── api/
│   │       │   ├── routes/
│   │       │   │   ├── __init__.py
│   │       │   │   ├── auth.py
│   │       │   │   ├── health.py
│   │       │   │   ├── results.py
│   │       │   │   ├── runs.py  # [chung] API input và SSE
│   │       │   │   └── sessions.py
│   │       │   ├── __init__.py
│   │       │   └── dependencies.py
│   │       ├── database/
│   │       │   ├── __init__.py
│   │       │   ├── connection.py
│   │       │   ├── repositories.py  # [chung] lưu phiên và xử lý input của run
│   │       │   └── run_state.py
│   │       ├── schemas/
│   │       │   ├── __init__.py
│   │       │   ├── api.py  # [chung] hợp đồng API
│   │       │   └── uc01.py
│   │       ├── services/
│   │       │   ├── __init__.py
│   │       │   ├── errors.py
│   │       │   ├── identity.py
│   │       │   └── sql_display.py
│   │       ├── __init__.py
│   │       ├── config.py
│   │       ├── dev.py
│   │       ├── main.py
│   │       └── worker.py  # [chung] checkpoint và vòng đời run
│   ├── tests/
│   │   ├── test_agent.py
│   │   ├── test_answer_text.py
│   │   ├── test_api.py
│   │   ├── test_comparator.py
│   │   ├── test_dev.py
│   │   ├── test_provider.py
│   │   └── test_sql_display.py
│   ├── pyproject.toml
│   └── requirements-tested.txt
├── ci/
│   └── jenkins/
│       ├── compose.yaml
│       ├── Dockerfile
│       ├── init.groovy
│       └── README.md
├── data/
│   ├── ingestion/
│   │   ├── migrations/
│   │   │   └── 001_demo_credentials.sql
│   │   ├── __init__.py
│   │   ├── __main__.py
│   │   ├── common.py
│   │   ├── requirements.txt
│   │   ├── resources.py
│   │   ├── sample.py
│   │   ├── schema.py
│   │   ├── seed_app.py
│   │   ├── test_ingestion.py
│   │   ├── validate.py
│   │   └── vietket.py
│   ├── sql/
│   │   ├── analytics_app.sql
│   │   ├── analytics_rag.sql
│   │   └── vietket_analytics.sql
│   └── README.md
├── db-tools/
│   ├── src/
│   │   └── analytics_db_tools/
│   │       ├── database/
│   │       │   ├── __init__.py
│   │       │   └── connection.py
│   │       ├── __init__.py
│   │       ├── contracts.py
│   │       ├── executor_tool.py
│   │       ├── output_safety.py
│   │       ├── policy.py
│   │       ├── schema_tool.py
│   │       └── validator_tool.py
│   ├── tests/
│   │   ├── test_output_safety.py
│   │   └── test_validator.py
│   └── pyproject.toml
├── docker/
│   ├── backend/
│   │   └── Dockerfile
│   └── postgres/
│       ├── init/
│       │   └── 01-init.sql
│       └── healthcheck.sh
├── docs/
│   ├── design/
│   │   ├── db/
│   │   │   ├── analytics_app.md
│   │   │   ├── analytics_rag.md
│   │   │   └── vietket_analytics.md
│   │   ├── BACKEND_UC01_PLAN.md
│   │   ├── BACKEND_UC01.md
│   │   ├── CHAT_HELP_AND_TIMELINE_PLAN.md
│   │   ├── CHAT_HELP_AND_TIMELINE.md
│   │   ├── ISSUE_GUIDELINES.md
│   │   ├── ISSUE_TEMPLATE.md
│   │   ├── Nhom24_de_tai_09_analytics_agent.md
│   │   ├── project-structure.md
│   │   ├── SCHEMA_dataset.md
│   │   ├── TRACE_SCHEMA.md
│   │   └── UC01_RECONCILIATION.md
│   └── guide/
│       ├── BACKEND_REFERENCE.md
│       ├── BACKEND_VERIFICATION.md
│       ├── BACKEND.md
│       ├── Ingestion_data.md
│       └── POSTGRESQL.md
├── evals/
│   ├── uc01/  # Nam · UC-01 · Phase 1
│   │   ├── questions/
│   │   │   ├── correction_eval.jsonl
│   │   │   ├── full_benchmark.jsonl
│   │   │   ├── phase1_eval.jsonl
│   │   │   └── pii_rbac_eval.jsonl
│   │   ├── __init__.py
│   │   ├── comparator.py
│   │   └── runner.py
│   └── __init__.py
├── frontend/
│   ├── docs/
│   │   ├── API_INTEGRATION.md
│   │   ├── DOCKER_INTEGRATION_PLAN.md
│   │   ├── LOGIN_API.md
│   │   └── SESSION_API.md
│   ├── public/
│   │   └── favicon.svg
│   ├── src/
│   │   ├── api/
│   │   │   ├── client.ts
│   │   │   ├── contracts.ts  # [chung] kiểu dữ liệu API
│   │   │   ├── endpoints.ts
│   │   │   ├── reports.ts
│   │   │   └── run-events.ts
│   │   ├── app/
│   │   │   ├── AppLayout.tsx
│   │   │   ├── auth.tsx
│   │   │   ├── legacyRoutes.ts
│   │   │   ├── router.tsx
│   │   │   └── useRun.ts  # [chung] trạng thái và sự kiện run
│   │   ├── components/
│   │   │   ├── analysis.tsx
│   │   │   ├── BrandMark.tsx
│   │   │   ├── ProgressiveText.tsx
│   │   │   └── ui.tsx
│   │   ├── features/
│   │   │   ├── approvals/
│   │   │   │   ├── ApprovalContent.tsx
│   │   │   │   ├── approvalModel.ts
│   │   │   │   ├── approvals.css
│   │   │   │   └── ApprovalsPage.tsx
│   │   │   ├── chat/
│   │   │   │   ├── ChatPage.tsx  # [chung] hiển thị hội thoại và tương tác
│   │   │   │   ├── chatTimeline.ts
│   │   │   │   ├── ConversationNavigator.tsx
│   │   │   │   ├── SessionActionDialog.tsx
│   │   │   │   └── SessionHistoryItem.tsx
│   │   │   ├── evaluations/
│   │   │   │   └── EvaluationsPage.tsx
│   │   │   ├── identity/
│   │   │   │   ├── demoCredentials.ts
│   │   │   │   ├── login.css
│   │   │   │   └── LoginPage.tsx
│   │   │   ├── knowledge/
│   │   │   │   └── KnowledgePage.tsx
│   │   │   ├── memories/
│   │   │   │   └── MemoryDialog.tsx
│   │   │   ├── reports/
│   │   │   │   ├── period.ts
│   │   │   │   ├── ReportCreateDialog.tsx
│   │   │   │   ├── ReportDetails.tsx
│   │   │   │   ├── reportModel.ts
│   │   │   │   ├── ReportMonthPicker.tsx
│   │   │   │   ├── reports.css
│   │   │   │   ├── ReportsPage.tsx
│   │   │   │   └── useReportHistory.ts
│   │   │   └── root-cause/
│   │   │       ├── ContributionTable.tsx
│   │   │       ├── root-cause.css
│   │   │       ├── rootCauseModel.ts
│   │   │       └── RootCausePage.tsx
│   │   ├── mocks/
│   │   │   ├── controls.ts
│   │   │   └── server.ts
│   │   ├── styles/
│   │   │   └── index.css
│   │   ├── main.tsx
│   │   └── vite-env.d.ts
│   ├── tests/
│   │   ├── api.test.ts
│   │   ├── approvals.test.ts
│   │   ├── chat-timeline.test.ts
│   │   ├── clarification-refresh.test.ts
│   │   ├── demo.test.ts
│   │   ├── design-api.test.ts
│   │   ├── legacy-routes.test.ts
│   │   ├── login-presets.test.ts
│   │   ├── mock-controls.test.ts
│   │   ├── period.test.ts
│   │   ├── progressive-text.test.ts
│   │   ├── reports.test.ts
│   │   ├── root-cause.test.tsx
│   │   └── uc01-answer.test.tsx
│   ├── .env.example
│   ├── .gitignore
│   ├── .prettierrc.json
│   ├── index.html
│   ├── package-lock.json
│   ├── package.json
│   ├── README.md
│   ├── tsconfig.json
│   └── vite.config.ts
├── policies/
│   └── rbac.yaml
├── scripts/
│   └── init-env.ps1
├── skills/
│   └── text-to-sql/  # Nam · UC-01 · Phase 1
│       └── SKILL.md
├── tests/
│   ├── conftest.py
│   ├── test_api_postgres.py
│   ├── test_connection_postgres.py
│   └── test_tools_postgres.py
├── .dockerignore
├── .env.example
├── .gitattributes
├── .gitignore
├── .gitleaks.toml
├── compose.yaml
├── Jenkinsfile
├── pytest.ini
└── README.md
```

## Cập nhật triển khai UC04 (06/11/2026)

Cây ở phần đầu là snapshot của nhánh tại thời điểm viết tài liệu, không phải danh sách file bất biến. Phần UC04 hiện mở rộng đúng vị trí `memories/` đã dự kiến. Hai phần dùng chung mới là `llm/client.py` và `agents/model.py`; đây là module trong cùng backend, không thêm service/package triển khai riêng. `llm/client.py` được cả adapter UC01 và UC04 sử dụng nên đáp ứng nguyên tắc chỉ tách khi có nội dung dùng chung thực tế.

```text
backend/src/analytics_backend/
├── memories/                         # Phú · nghiệp vụ UC04
│   ├── analysis_state.py             # State và ghép thay đổi theo lượt
│   ├── compaction.py                 # Ngưỡng, nén và bảo toàn state
│   ├── context.py                    # Metadata đưa vào context UC04
│   ├── preferences.py                # Quản lý bộ nhớ theo người dùng
│   ├── presentation.py               # Profile cách trả lời
│   ├── safety.py                     # Kiểm tra nội dung bộ nhớ sở thích
│   ├── tools.py                      # Tool lưu sở thích
│   ├── prompts.py                    # Prompt riêng UC04: English, nội dung đầu ra Vietnamese
│   └── model.py                      # Adapter UC04; không sinh SQL
├── agents/
│   ├── model.py                      # [chung] AnalyticsModel ghép UC01/UC04 cho worker
│   └── text_to_sql/
│       ├── model.py                  # UC01: parse/route/generate_sql/compose_answer
│       ├── prompts.py                # UC01: prompt nền, giữ import cũ OpenAIModel
│       ├── graph.py                  # [chung] Vòng đời lượt phân tích
│       ├── state.py                  # [chung] State truyền qua graph
│       └── nodes.py                  # [chung] Nối context UC04 vào luồng SQL
├── llm/
│   └── client.py                     # [chung] Provider, structured output, usage, repair
├── api/routes/memories.py             # API UC04: xem/sửa/xóa bộ nhớ
├── database/checkpoints.py           # [chung] Snapshot qua PostgreSQL checkpointer
├── database/setup_memory.py          # Setup schema/checkpointer UC04
├── main.py                           # [chung] Đăng ký route và reviewer bộ nhớ
└── worker.py                         # [chung] Nạp context, chạy graph, công bố state
```

Các vị trí còn lại giữ theo phân công: giao diện UC04 ở `frontend/src/features/memories/`, bộ eval ở `evals/uc04/`, unit test ở `backend/tests/`, tích hợp PostgreSQL ở `tests/test_uc04_postgres.py`, migration ở `data/ingestion/migrations/`. Module kiểm tra nội dung bộ nhớ thuộc UC04, không thay thế chính sách quyền/masking UC08 trong `policies/` và `db-tools/`.

| Ranh giới | Phần riêng UC04 | Phần cần phối hợp khi merge |
|---|---|---|
| Prompt/model | `memories/prompts.py`, `memories/model.py` | UC01 giữ adapter/prompt riêng; `agents/model.py` nối chúng, `llm/client.py` giữ một provider/usage/repair budget. |
| State và xử lý lượt | State phân tích, summary, sở thích, xác nhận thay đổi bộ nhớ | Worker, graph/nodes/state, repository và schema run có phần dùng chung UC01/UC02/UC06/UC07. Không copy graph thành một luồng SQL riêng của UC04. |
| API/giao diện | `/memories`, `MemoryDialog` | Contracts và tương tác run phải giữ các loại clarification/approval khác. `memory_confirmation` chỉ dùng cho sở thích, không phải phê duyệt truy vấn UC07. |
| Dữ liệu | `session_memory`, `user_memories`, schema `agent_checkpoints` | Migration/checkpointer cần cùng vòng đời run; không thay bảng dữ liệu nghiệp vụ hoặc nguồn RAG. |

**Giới hạn kết luận về ảnh hưởng:** test liên quan đã kiểm tra adapter UC01 độc lập, import tương thích, chọn đúng prompt, dùng chung token/repair, checkpoint và luồng UC04; ca SQL UC01 qua HTTP model giả/DB thử đã qua. Đây không phải bằng chứng các nhánh UC02/03/05/06/07/08/09/11 của thành viên khác đã tích hợp và được kiểm chứng. Chưa có full eval mới sau đổi prompt; không được dùng số EX cũ để cam kết không có hồi quy. Theo yêu cầu hiện tại, người dùng demo trước rồi mới chốt full eval.

Khi ghép nhánh, review riêng các file được đánh dấu `[chung]` và giữ nguyên hợp đồng gọi model/SQL, ngân sách repair và các loại interaction. Việc thêm các file theo UC04 không đồng nghĩa có thể merge đè worker/graph của thành viên khác.

## Cây bổ sung dự kiến

Đường dẫn dưới đây tính từ gốc repo. Mỗi nhánh con liệt kê file tiêu biểu để chia việc. Tên file và ranh giới module là đề xuất, có thể cập nhật khi owner chốt thiết kế. Các mục trong cây hiện tại tiếp tục dùng theo đường dẫn đang có.

### Phase 2

```text
AnalyticAIAgent/
├── backend/src/analytics_backend/
│   ├── retrieval/                     # Hân · UC-02
│   │   ├── indexing.py                 # Lập và cập nhật chỉ mục tri thức
│   │   ├── retriever.py                # Truy xuất định nghĩa, JOIN và ví dụ
│   │   └── citations.py                # Tạo và kiểm tra trích dẫn
│   ├── memories/                       # Phú · UC-04
│   │   ├── analysis_state.py           # Trạng thái phân tích qua các lượt hỏi
│   │   ├── compaction.py               # Nén ngữ cảnh hội thoại
│   │   ├── prompts.py                  # Prompt UC04 đã tách, chỉ dẫn English/đầu ra Vietnamese
│   │   ├── model.py                    # Adapter UC04 dùng client model chung
│   │   └── preferences.py              # Bộ nhớ dài hạn theo người dùng
│   ├── agents/reviewer/                # Vũ · UC-06
│   │   ├── reviewer.py                 # Kiểm tra SQL, kết quả và kết luận
│   │   └── schemas.py                  # ReviewReport và bằng chứng
│   └── approvals/                      # Khải · UC-07
│       ├── cost.py                     # Áp ngưỡng chi phí từ EXPLAIN
│       ├── decisions.py                # Duyệt, từ chối và quyết định tiếp tục
│       └── audit.py                    # Ghi nhật ký quyết định
├── db-tools/src/analytics_db_tools/
│   ├── server.py                       # Nam · UC-09 · MCP server local
│   └── mcp_tools.py                    # Nam · UC-09 · bọc DB tools và resource
├── semantic/                           # Hân · UC-02 · catalog, KPI, JOIN và ví dụ
├── skills/sql-review/SKILL.md           # Vũ · UC-06 · hướng dẫn Reviewer
└── evals/
    ├── uc02/                           # Hân · retrieval, citation và SQL
    ├── uc04/                           # Phú · hội thoại, checkpoint và memory
    ├── uc06/                           # Vũ · phát hiện lỗi và cảnh báo sai
    ├── uc07/                           # Khải · chi phí, duyệt và resume
    └── uc09/                           # Nam · thử MCP bằng client độc lập
```

Tích hợp UI vào các thư mục hiện có. UC-02 có `features/knowledge/` và citation trong chat, UC-04 dùng `features/memories/` và lịch sử chat, UC-07 dùng `features/approvals/` và trạng thái run. Test module đặt trong thư mục test của thành phần tương ứng, test xuyên API, worker và DB đặt ở `tests/`.

### Phase 3

```text
AnalyticAIAgent/
├── backend/src/analytics_backend/
│   ├── agents/
│   │   ├── insights/                   # Khải · UC-03 · insight và dữ liệu biểu đồ
│   │   ├── root_cause/                 # Hân · UC-05 · phân tích nhiều bước
│   │   └── business_report/            # Phú · UC-11 · tổng hợp báo cáo
│   └── mcp_client/                     # Nam · UC-09 · adapter McpSchemaTool, McpExecutorTool
│       ├── __init__.py
│       ├── schema_adapter.py            # McpSchemaTool · giữ interface GetTableSchemaTool.run()
│       └── executor_adapter.py          # McpExecutorTool · giữ interface ExecuteSQLTool.run()/cancel()
├── policies/                           # Vũ · UC-08 · mở rộng chính sách hiện có
├── skills/
│   ├── pii-safe-query/SKILL.md           # Vũ · UC-08
│   ├── root-cause-analysis/SKILL.md      # Hân · UC-05
│   └── weekly-report/SKILL.md            # Phú · UC-11
└── evals/
    ├── uc03/                           # Khải · insight và biểu đồ
    ├── uc05/                           # Hân · phân tích nguyên nhân
    ├── uc08/                           # Vũ · quyền truy cập và che PII
    └── uc11/                           # Phú · báo cáo và phạm vi dữ liệu
```

UC-08 mở rộng SQL guard và chính sách có sẵn. Vị trí tách thư viện dùng chung và tên file của các module Phase 3 sẽ cập nhật khi chốt thiết kế.

## Các đoạn dễ sửa chồng

| Vị trí hiện tại | UC và người phối hợp | Hành vi cần giữ sau merge |
|---|---|---|
| `llm/client.py`, `agents/model.py`, `agents/text_to_sql/model.py` và `memories/model.py` | UC-01 Nam, UC-04 Phú; các UC dùng model về sau | Prompt thuộc đúng module nghiệp vụ; một provider/usage/repair budget trong lượt. Import UC01 cũ và contract parse/route/generate/compose giữ tương thích. |
| [graph.py](../../backend/src/analytics_backend/agents/text_to_sql/graph.py) · đoạn nối `parse_intent`, `generate_sql`, `validate_sql`, `execute_sql`, `compose_answer` | UC-01 Nam, UC-02 Hân, UC-06 Vũ, UC-07 Khải. Khải điều phối routing, Nam rà UC-01. | RAG trước sinh SQL. Kiểm tra quyền và chi phí trước thực thi. Reviewer kiểm tra kết quả và kết luận nháp. SQL mới sau review quay qua các bước kiểm tra. |
| [state.py](../../backend/src/analytics_backend/agents/text_to_sql/state.py) · `UC01State` và [nodes.py](../../backend/src/analytics_backend/agents/text_to_sql/nodes.py) · `generate_sql()` | UC-01 Nam, UC-02 Hân, UC-04 Phú | Ngữ cảnh hội thoại và tri thức RAG cùng được đưa vào sinh SQL theo hợp đồng thống nhất. Luồng tự sửa SQL vẫn hoạt động. |
| [graph.py](../../backend/src/analytics_backend/agents/text_to_sql/graph.py) · `compile().invoke(...)` và [worker.py](../../backend/src/analytics_backend/worker.py) · `checkpoint()`, `run_once()` | UC-04 Phú và UC-07 Khải | Mở lại phiên giữ được ngữ cảnh cho lượt mới. Duyệt run đang chờ tiếp tục đúng SQL tại điểm dừng. Chốt cơ chế checkpoint và định danh phiên/run trước khi triển khai hai luồng. |
| [runs.py](../../backend/src/analytics_backend/api/routes/runs.py) · nhận input và phát SSE, [contracts.ts](../../frontend/src/api/contracts.ts), [useRun.ts](../../frontend/src/app/useRun.ts) và [ChatPage.tsx](../../frontend/src/features/chat/ChatPage.tsx) | UC-04 Phú và UC-07 Khải. Hân phối hợp nếu thay đổi payload citation UC-02. | API và UI thống nhất loại input, sự kiện và trạng thái chờ. Chat hiển thị đúng tương tác cho từng run. |
| [output_safety.py](../../db-tools/src/analytics_db_tools/output_safety.py) · `SAFE_TRACE_FIELDS` | UC-01 Nam, UC-09 Nam | Bổ sung allowlist audit-safe cho MCP nhưng giữ mọi field trace UC-01 đang dùng; không để SQL thô, token, literal hoặc dữ liệu kết quả vào trace. Kiểm tra bằng `db-tools/tests/test_output_safety.py` và canary trace. |
| [rbac.yaml](../../policies/rbac.yaml) · mapping `mcp_clients` | UC-08 Vũ, UC-09 Nam | Đặt mapping scope MCP ở section riêng; không sửa `roles:`. Validator và policy UC-01/07/08 giữ nguyên hành vi field-level, row-scope và masking. Kiểm tra validator unit và PII/RBAC unit eval. |
| [01-init.sql](../../docker/postgres/init/01-init.sql), `002_mcp_app_access.sql` · role và grants | Backend/DB owner, UC-09 Nam | Bootstrap DB mới tạo login role/CONNECT; migration DB hiện hữu cấp đúng object grants trên `demo_users` và `audit_events`. Role không được đọc dữ liệu khác trong `analytics_app` hoặc ghi DB nghiệp vụ. Kiểm tra trên PostgreSQL cluster tạm. |
| [validator_tool.py](../../db-tools/src/analytics_db_tools/validator_tool.py) · `ValidateSQLTool.run(..., max_rows=1000)` | UC-01 Nam, UC-07 Khải, UC-09 Nam | Hiện validator đã nhận `max_rows`; MCP server truyền giới hạn client yêu cầu qua `ValidatedQuery`. Giữ mặc định UC-01 là 1000 và chữ ký/xác minh query. Chỉ sửa validator nếu test chứng minh cần thiết; kiểm tra unit và PostgreSQL row-cap tests. |
| [worker.py](../../backend/src/analytics_backend/worker.py) · khởi tạo `UC01Agent` | UC-01 Nam, UC-09 Nam · Phase 3 | Thay schema tool/executor trực tiếp bằng MCP adapters sau khi Phase 2 bàn giao server. Giữ nguyên interface `run()` mà `UC01Agent` gọi, validator vẫn ở Agent. Kiểm tra backend tests và một run E2E qua `python -m analytics_backend.dev`. |

Nếu nhiều PR cần sửa cùng phần routing hoặc checkpoint, nhóm có thể đưa phần dùng chung vào một PR nền nhỏ. Sau merge, chạy một ca kết hợp câu hỏi nối tiếp có RAG, truy vấn chờ duyệt và Reviewer yêu cầu sửa SQL để kiểm tra các bước vẫn nối đúng.
