# Analytics AI Agent

**SE373 — Agentic AI Engineering · Nhóm 24 · Đề tài 09**

Trợ lý phân tích dữ liệu bằng tiếng Việt cho doanh nghiệp thương mại điện tử mô phỏng **Việt Kết Commerce**. Hệ thống hướng đến việc chuyển câu hỏi nghiệp vụ thành SQL, trả bảng kết quả, biểu đồ và diễn giải có số liệu dẫn chứng, đồng thời kiểm soát quyền truy cập và chi phí truy vấn.

> **Trạng thái dự án:** có frontend/demo, Docker PostgreSQL, ingestion/seed, backend FastAPI và worker LangGraph; đã có các module hội thoại/bộ nhớ, insight, reviewer, phân tích nguyên nhân, duyệt chi phí, phân quyền, MCP và báo cáo HTML. Chất lượng từng UC cần đối chiếu test/eval tương ứng. Dữ liệu local và `.env` không đi kèm khi clone repository. Bắt đầu từ các bước khởi chạy bên dưới

## Mục lục

- [Phạm vi đồ án](#phạm-vi-đồ-án)
- [Kiến trúc và công nghệ](#kiến-trúc-và-công-nghệ)
- [Khởi chạy](#khởi-chạy)
- [Cấu trúc repository](#cấu-trúc-repository)
- [Đánh giá, Checklist an toàn và Video demo](#đánh-giá-checklist-an-toàn-và-video-demo)
- [Tài liệu và cách đóng góp](#tài-liệu-và-cách-đóng-góp)
- [Thành viên và phân công](#thành-viên-và-phân-công)

## Phạm vi đồ án

Dữ liệu mục tiêu được Việt hóa và mở rộng từ Olist, phục vụ mô phỏng giao dịch giai đoạn 2025–2026, với 15 bảng và ít nhất một triệu dòng `order_items`. Đây là dữ liệu phục vụ học tập và đánh giá, không đại diện cho thị trường Việt Nam. Quy tắc chuyển đổi, nguồn dữ liệu và yêu cầu đánh giá được trình bày trong [mô tả đề tài](docs/design/Nhom24_de_tai_09_analytics_agent.md).

| Use case | Chức năng mục tiêu |
| --- | --- |
| UC-01 | Hỏi bằng tiếng Việt, sinh SQL và tự sửa khi lỗi |
| UC-02 | Tra cứu semantic layer: bảng, cột và định nghĩa chỉ số |
| UC-03 | Vẽ biểu đồ và diễn giải insight có bằng chứng |
| UC-04 | Hội thoại nhiều lượt và bộ nhớ người dùng |
| UC-05 | Lập kế hoạch và phân tích nguyên nhân biến động |
| UC-06 | Reviewer agent kiểm tra SQL và kết luận |
| UC-07 | Ước tính chi phí, dừng chờ duyệt truy vấn tốn kém |
| UC-08 | Phân quyền theo vai trò/phạm vi và che dữ liệu cá nhân |
| UC-09 | Cung cấp công cụ truy cập CSDL qua MCP server |
| UC-11 | Tạo và xuất báo cáo kinh doanh định kỳ dạng HTML |

Nhóm đăng ký 10 use case trên; **UC-10 không thuộc danh sách đăng ký**. Người dùng mục tiêu gồm quản lý khu vực, chuyên viên marketing, nhân sự và quản trị dữ liệu.

## Kiến trúc và công nghệ

Luồng xử lý: **Web app → FastAPI → Worker / LangGraph → `db-tools` → PostgreSQL**, kết hợp truy xuất semantic layer, reviewer, kiểm tra SQL và chính sách truy cập. Khi bật `MCP_EXECUTOR_ENABLED=true`, worker dùng MCP client/server qua stdio để lấy schema và thực thi truy vấn; khi tắt, dùng thư viện `db-tools` trực tiếp.

| Thành phần | Công nghệ | Hiện trạng trong repository |
| --- | --- | --- |
| Web app | React 19, TypeScript, Vite, Tailwind CSS, TanStack Query, Plotly | Có giao diện, HTTP client, luồng sự kiện và API mock |
| Agent / backend | Python, FastAPI, LangGraph, LangChain | Có workflow hỏi đáp, memory, insight, reviewer, duyệt, phân tích nguyên nhân và báo cáo; cần cấu hình provider cho luồng gọi model |
| Công cụ SQL / MCP | psycopg, SQLGlot, MCP Python SDK | Có `db-tools` read-only/validator/policy, MCP server stdio và client tích hợp worker |
| Cơ sở dữ liệu | PostgreSQL 17, pgvector | Có Compose, bootstrap roles/database và healthcheck |
| Chuẩn bị dữ liệu | Python 3.11/3.12, psycopg, COPY | Có SQL, ingestion CSV, seed user và kiểm tra dữ liệu; dữ liệu nghiệp vụ/RAG cần chuẩn bị trên từng máy |
| Kiểm thử | Vitest, pytest, Python unittest, eval runners | Có test frontend, backend, DB tools, PostgreSQL integration và eval theo UC |

PostgreSQL được tách thành ba database: `vietket_analytics` cho dữ liệu nghiệp vụ, `analytics_app` cho trạng thái ứng dụng và `analytics_rag` cho kho truy xuất. Agent dùng tài khoản đọc nghiệp vụ; tầng dịch vụ áp quyền theo người dùng, kiểm tra SQL và masking. MCP dùng thêm role `mcp_app_access` cho danh tính, audit và approval.

## Khởi chạy

Các lệnh bên dưới chạy bằng **PowerShell tại thư mục gốc repository** (nơi có `compose.yaml`, `backend/`, `frontend/`). Yêu cầu **Node.js 22.12+** kèm npm, **Docker với Linux containers và Compose**, **Python 3.11 hoặc 3.12** cho ingestion/backend/MCP.

> **Muốn xem nhanh giao diện bằng dữ liệu mẫu (không cần Docker/PostgreSQL/AI)?** Chạy `npm.cmd --prefix frontend ci` rồi `npm.cmd --prefix frontend run dev:demo` và mở [http://127.0.0.1:5173](http://127.0.0.1:5173). Chế độ demo mô phỏng API trong trình duyệt (lưu localStorage). Xem [hướng dẫn frontend](frontend/README.md) và [thông tin đăng nhập demo](frontend/docs/LOGIN_API.md).

### A. Khởi chạy lần đầu (tái lập đầy đủ trên máy mới)

Thực hiện lần lượt 4 bước chuẩn bị dưới đây (chỉ cần làm **một lần** trên mỗi máy):

#### 1. Chuẩn bị dữ liệu local (`_local/`) và tệp cấu hình `.env`

Thư mục `_local/` và `.env` được bỏ qua trong `.gitignore` (không đi kèm khi clone repo). Tạo và đặt các dữ liệu cục bộ vào đúng vị trí:

| Đường dẫn | Mục đích & cách chuẩn bị |
| --- | --- |
| `_local/data-v2/processed/` | **Bắt buộc.** Tải bộ dữ liệu **Việt Kết V2** (15 tệp CSV: `vietket_orders.csv`, `vietket_order_items.csv`, `vietket_business_events.csv`, …) từ mục **GitHub Releases** của repository và giải nén vào thư mục này trước khi chạy ingestion. |
| `_local/venv/` | Môi trường ảo Python 3.11/3.12 (tạo ở bước 3). |
| `_local/artifacts/dashboard/` | Nơi các bộ `evals/` tự xuất snapshot JSON để hiển thị trên màn hình **Đánh giá**. |
| `data/kb_embedding/` | **Đã có sẵn trong repo** gồm `knowledge.json` và `events.json` (gói vector embedding dựng sẵn cho kho tri thức và nhật ký sự kiện). |

Tạo tệp `.env` từ script (không ghi đè file đã có):

```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\init-env.ps1
```

Mở `.env` ở thư mục gốc và điền tối thiểu các nhóm biến sau trước khi khởi chạy:
- **Mật khẩu tài khoản demo:** đặt `ALL_PASSWORD` (hoặc điền riêng từng `DEMO_*_PASSWORD`).
- **Nguồn dữ liệu CSV:** `INGESTION_SOURCE=_local/data-v2/processed`.
- **LLM provider:** điền `AGENT_API_KEY`, `AGENT_MODEL`, `AGENT_ENDPOINT` (base URL, không thêm `/chat/completions`).
- **Embedding (dùng cho UC-02 & UC-11):** đặt cùng cấu hình với gói embedding sẵn trong `data/kb_embedding/` (`EMBEDDING_MODEL=gemini-embedding-2`, `EMBEDDING_ENDPOINT=https://generativelanguage.googleapis.com/v1beta/openai/`, `EMBEDDING_DIMENSIONS=768`, và điền `EMBEDDING_API_KEY`).
- **Cờ tính năng & ngưỡng chi phí:** `MCP_EXECUTOR_ENABLED=true`, `UC02_ENABLED=true`, `UC02_INDEXER_ENABLED=true`, `UC06_REVIEWER_ENABLED=true`, `UC07_COST_THRESHOLD=150000`, `UC07_SCAN_ROWS_THRESHOLD=1500000`. Nếu cổng `5432` bị trùng, đổi `POSTGRES_PORT` (ví dụ `5433`).

#### 2. Khởi tạo PostgreSQL 17 (Docker Compose)

```powershell
docker compose config --quiet
docker compose up -d --wait postgres
docker compose ps postgres
```

Nếu bật `MCP_EXECUTOR_ENABLED=true`, chạy thêm script cấp quyền role MCP cho PostgreSQL (xem chi tiết tại [hướng dẫn PostgreSQL–MCP](docs/guide/UC9_LOCAL_TESTS_POSTGRES_WINDOWS.md)):

```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\apply-uc09-role.ps1
```

Xem [hướng dẫn PostgreSQL](docs/guide/POSTGRESQL.md) để kết nối, quản lý migration và kiểm tra phân quyền DB.

#### 3. Tạo venv, nạp dữ liệu Việt Kết V2 và seed tài khoản demo

Tạo môi trường ảo một lần (nếu dùng Python 3.11, thay `py -3.12` bằng `py -3.11`; bỏ qua lệnh tạo nếu đã có `_local/venv`):

```powershell
py -3.12 -m venv _local/venv
.\_local\venv\Scripts\python.exe -m ensurepip --upgrade
.\_local\venv\Scripts\python.exe -m pip install -e ./db-tools -e './backend[test]' -r data/ingestion/requirements.txt
```

Sau khi đã đặt đủ 15 tệp CSV vào `_local/data-v2/processed/`, chạy lần lượt 4 lệnh nạp dữ liệu và seed tài khoản:

```powershell
.\_local\venv\Scripts\python.exe -m data.ingestion check
.\_local\venv\Scripts\python.exe -m data.ingestion load
.\_local\venv\Scripts\python.exe -m data.ingestion validate
.\_local\venv\Scripts\python.exe -m data.ingestion seed-app
```

Chạy từng lệnh và dừng nếu có lỗi. Xem [guide ingestion](docs/guide/Ingestion_data.md) khi cần thử mẫu hoặc xử lý lỗi. Sau `seed-app`, hệ thống tạo sẵn các tài khoản demo (dùng mật khẩu đã đặt trong `.env`):
- **Trang** (`trang.nguyen@vietket.vn`) — Marketing, toàn quốc
- **Nam** (`nam.le@vietket.vn`) — Quản lý miền Nam
- **Đức** (`duc.vu@vietket.vn`) — Quản trị dữ liệu (duyệt truy vấn, quản lý tri thức, giám sát & đánh giá)
- **Lan** (`lan.tran@vietket.vn`) — Nhân sự (đã có sẵn `hr:contact:read` để xem liên hệ nhân viên dạng che)

#### 4. Nạp kho tri thức (UC-02) và nhật ký sự kiện (UC-11) bằng gói embedding sẵn

Repository đã đi kèm sẵn hai gói vector trong `data/kb_embedding/` (`knowledge.json` và `events.json`). Chạy 2 lệnh sau để nạp vào database `analytics_rag`:

```powershell
$env:PYTHONPATH = 'backend/src;db-tools/src;.'
.\_local\venv\Scripts\python.exe -m analytics_backend.retrieval.knowledge_index data/semantic/knowledge.jsonl --include-db-schema
.\_local\venv\Scripts\python.exe -m evals.uc11.index_events
```

Hai lệnh sẽ **tự động tái sử dụng vector đã tính sẵn** trong `data/kb_embedding/` và chỉ gọi API embedding cho phần nội dung mới (như bảng/cột sinh thêm từ schema DB hoặc tài liệu đã sửa). Nếu cần tạo lại gói embedding từ đầu bằng model khác, xem [hướng dẫn gói embedding seed](data/kb_embedding/README.md).

Cuối cùng cài thư viện frontend một lần:

```powershell
npm.cmd --prefix frontend ci
```

Sau khi xong bước 4, chuyển sang mục **B. Tái khởi chạy** để bật dịch vụ và sử dụng.

### B. Tái khởi chạy (cho các lần mở lại sau — không cần nạp lại dữ liệu)

Khi máy đã hoàn tất mục A, các lần sau bạn **không cần** tạo lại venv, nạp lại CSV hay index lại tri thức. Chỉ cần bật PostgreSQL và mở 2 terminal tại thư mục gốc repository:

```powershell
# 1. Bật PostgreSQL (nếu container đang dừng)
docker compose up -d --wait postgres
```

**Terminal 1** — chạy đồng thời FastAPI và worker LangGraph:

```powershell
.\_local\venv\Scripts\python.exe -m analytics_backend.dev
```

**Terminal 2** — chạy frontend kết nối backend thật:

```powershell
npm.cmd --prefix frontend run dev
```

Mở [http://127.0.0.1:5173](http://127.0.0.1:5173). Vite tự chuyển tiếp `/api` sang `http://127.0.0.1:8000` (có thể chỉnh qua `frontend/.env.local` theo [file mẫu](frontend/.env.example)). Nhấn `Ctrl+C` để dừng từng terminal. Xem thêm [guide backend](docs/guide/BACKEND.md) nếu muốn chạy bằng Docker profile `backend`.

### C. Kiểm tra nhanh (Test & Eval)

Kiểm tra frontend tại gốc repository:

```powershell
npm.cmd --prefix frontend run typecheck
npm.cmd --prefix frontend test
npm.cmd --prefix frontend run build
```

Kiểm tra Python offline tại gốc repository:

```powershell
.\_local\venv\Scripts\python.exe -m pytest -q -m 'not postgres'
```

Các bộ eval theo từng UC nằm trong `evals/` (ví dụ `evals.uc01.runner`, `evals.uc08.runner`, `evals.uc11.acceptance`). Khi chạy xong, runner tự động xuất snapshot vào `_local/artifacts/dashboard/` để hiển thị trên màn hình **Đánh giá** của tài khoản **Đức**. Các test PostgreSQL tích hợp cần DB đã seed và/hoặc cụm test riêng; xem [hướng dẫn PostgreSQL–MCP](docs/guide/UC9_LOCAL_TESTS_POSTGRES_WINDOWS.md).

## Jenkins CI (local)

Nhóm có Jenkins pipeline tại `Jenkinsfile` và hướng dẫn chạy trên Windows/Docker Desktop trong [ci/jenkins/README.md](ci/jenkins/README.md). Pipeline quét Gitleaks, kiểm thử/build frontend và chạy Pytest với PostgreSQL 17 trong các container riêng; Jenkins hiển thị kết quả và JUnit report tại `http://127.0.0.1:8088` trên máy đã cài.

Jenkins **lấy source từ Git repository local**. Kết quả build xem trên Jenkins local. Việc gửi trạng thái PR lên GitHub cần cấu hình tích hợp riêng.

## Cấu trúc repository

Cây triển khai dựa trên cấu trúc repo hiện tại. **[Phase 2]** và **[Phase 3]** ghi
giai đoạn phân công ban đầu; **[chung]** đánh dấu nơi nhiều nhánh có thể sửa cùng một phần.
Các thư mục có sẵn có thể vẫn chứa giao diện mẫu hoặc mới hỗ trợ một phần use case.

```text
AnalyticAIAgent/
├── AGENTS.md                              # Chuẩn công nghệ, quy cách đặt tên và quy tắc an toàn cho coding agents
├── README.md                              # Tài liệu tổng quan và hướng dẫn khởi chạy dự án
├── compose.yaml                           # Cấu hình Docker Compose cho PostgreSQL 17 + pgvector
├── .env.example                           # Mẫu biến môi trường (không chứa secret thật)
├── frontend/                              # Giao diện web (React 19, TypeScript, Vite, Tailwind, Plotly)
│   ├── public/                            # Tài nguyên tĩnh công khai
│   ├── docs/                              # Hướng dẫn frontend và hợp đồng API
│   ├── src/
│   │   ├── app/                           # Router, xác thực và vòng đời run
│   │   ├── api/                           # Hợp đồng API (contracts.ts), endpoints và luồng SSE
│   │   ├── components/                    # Thành phần UI tái sử dụng và TraceTimeline
│   │   ├── features/
│   │   │   ├── approvals/                 # UC-07 · hàng đợi phê duyệt truy vấn tốn kém
│   │   │   ├── chat/                      # UC-01 · hỏi đáp, lịch sử, trích dẫn và bảng/biểu đồ
│   │   │   ├── evaluations/               # Dashboard xem kết quả đánh giá và so sánh Regression
│   │   │   ├── identity/                  # Đăng nhập và chuyển đổi vai trò người dùng
│   │   │   ├── knowledge/                 # UC-02 · quản lý kho tri thức, lịch sử phiên bản và sự kiện
│   │   │   ├── memories/                  # UC-04 · xem, sửa, xóa sở thích cá nhân
│   │   │   ├── observability/             # Giám sát run, lỗi công cụ và trace thời gian thực
│   │   │   ├── reports/                   # UC-11 · tạo, xem và tải báo cáo kinh doanh HTML
│   │   │   └── root-cause/                # UC-05 · lập kế hoạch và phân tích nguyên nhân biến động
│   │   ├── mocks/                         # Dữ liệu mẫu phục vụ chế độ demo frontend
│   │   └── styles/                        # Style dùng chung
│   └── tests/                             # Kiểm thử frontend (Vitest)
├── backend/                               # Dịch vụ FastAPI và worker LangGraph
│   ├── src/
│   │   └── analytics_backend/
│   │       ├── agents/
│   │       │   ├── model.py               # Lớp ghép model dùng chung, đếm token và repair budget
│   │       │   ├── text_to_sql/           # UC-01 · workflow sinh SQL, kiểm tra và tự sửa lỗi
│   │       │   ├── reviewer/              # UC-06 · Reviewer agent kiểm tra SQL, kết quả và kết luận
│   │       │   ├── insights/              # UC-03 · chọn biểu đồ Plotly và kiểm chứng số liệu insight
│   │       │   ├── root_cause/            # UC-05 · phân rã nhiều bước tìm nguyên nhân gốc
│   │       │   └── business_report/       # UC-11 · tổng hợp KPI, sự kiện và xuất báo cáo HTML
│   │       ├── api/routes/                # Các REST/SSE endpoint cho phiên, run, báo cáo, duyệt và eval
│   │       ├── approvals/                 # UC-07 · luật phê duyệt, quyết định và ghi audit
│   │       ├── database/                  # Lưu trạng thái phiên, run, checkpoint và repository
│   │       ├── llm/                       # Wrapper gọi LLM structured output và theo dõi usage
│   │       ├── mcp_client/                # Client MCP stdio và adapter schema/executor cho worker
│   │       ├── memories/                  # UC-04 · AnalysisState, context compaction và bộ nhớ dài hạn
│   │       ├── retrieval/                 # UC-02 · lập chỉ mục, hybrid retrieval và trích dẫn nguồn
│   │       ├── schemas/                   # Pydantic v2 schema cho API và từng use case
│   │       ├── services/                  # Tiện ích nghiệp vụ dùng chung
│   │       ├── observability.py           # Ghi nhận và làm sạch trace metadata (clean_span)
│   │       └── evaluation_dashboard.py    # Đọc snapshot đánh giá an toàn cho trang /evaluations
│   └── tests/                             # Kiểm thử đơn vị backend (pytest)
├── db-tools/                              # Thư viện công cụ SQL an toàn và MCP server (UC-09)
│   ├── src/analytics_db_tools/            # SQL validator (sqlglot), RBAC/masking, EXPLAIN, executor, MCP server
│   └── tests/                             # Kiểm thử công cụ SQL, policy và MCP
├── data/                                  # Dữ liệu khởi tạo và quy trình nạp CSDL
│   ├── ingestion/                         # Pipeline kiểm tra, nạp CSV, migration và seed tài khoản
│   ├── kb_embedding/                      # Gói vector embedding dựng sẵn cho tri thức và sự kiện
│   ├── semantic/                          # Từ điển dữ liệu và định nghĩa chỉ số (knowledge.jsonl)
│   └── sql/                               # Script SQL khởi tạo 3 database PostgreSQL
├── policies/                              # Chính sách phân quyền RBAC theo dòng/cột và masking (rbac.yaml)
├── skills/                                # Hợp đồng hướng dẫn Markdown cho các agent skill
│   ├── text-to-sql/                       # Skill sinh và tự sửa SQL (UC-01)
│   ├── sql-review/                        # Skill kiểm tra SQL và kết luận (UC-06)
│   ├── pii-safe-query/                    # Skill truy vấn an toàn phân quyền & PII (UC-08)
│   ├── root-cause-analysis/               # Skill phân tích nguyên nhân biến động (UC-05)
│   └── weekly-report/                     # Skill tổng hợp báo cáo kinh doanh định kỳ (UC-11)
├── evals/                                 # Bộ đánh giá thống nhất (run.py), checkpoint và kết quả từng UC
│   ├── checkpoint.py                      # Phân loại lỗi hạ tầng/nghiệp vụ, checkpoint và fail-fast
│   ├── dashboard.py                       # Xuất snapshot metadata an toàn lên giao diện /evaluations
│   ├── run.py                             # Bộ điều phối Full Eval (--all, --group, --resume, --assemble)
│   ├── runs/                              # Kết quả chạy đánh giá và Regression (v1-baseline, v2-improved)
│   └── uc01/ .. uc11/                     # Bộ câu hỏi chuẩn, case an toàn và runner cho từng UC
├── tests/                                 # Kiểm thử tích hợp API/worker/PostgreSQL và hợp đồng MCP UC-09
├── docker/                                # Dockerfile backend và script khởi tạo/healthcheck PostgreSQL
├── scripts/                               # Script thiết lập môi trường, demo MCP và tự kiểm (check_project.py)
├── ci/jenkins/                            # Cấu hình pipeline CI cục bộ
├── docs/                                  # Tài liệu thiết kế, hướng dẫn và nghiệm thu
│   ├── checklist/                         # Checklist an toàn/MCP, báo cáo Regression và ảnh MCP Inspector
│   ├── design/                            # Đặc tả đề tài, thiết kế kỹ thuật và thiết kế CSDL
│   ├── guide/                             # Hướng dẫn cài đặt, vận hành và kịch bản demo
│   └── knowledge/                         # Ma trận phân quyền và sơ đồ phụ thuộc use case
├── .github/                               # Mẫu pull request
└── _local/                                # Dữ liệu cục bộ, venv, gold cache và dashboard runtime (gitignore)
```

- **Luồng UC-01 dùng chung.** Nam rà logic sinh và tự sửa SQL. Khải điều phối
  thứ tự ghép tính năng. Hân gắn RAG trước khi sinh SQL, Khải gắn duyệt sau
  kiểm tra quyền và trước thực thi, Vũ gắn Reviewer trước khi trả lời. SQL mới
  sau khi Reviewer yêu cầu sửa phải quay lại bước kiểm tra quyền và chi phí.
- **Checkpoint và resume.** Phú và Khải chốt phần nền chung trước khi nối hai
  UC. UC-04 mở lại phiên để hỏi lượt mới. UC-07 tiếp tục đúng SQL của run
  đang chờ duyệt. Gom thay đổi chung về graph, state và worker vào một PR nền
  nếu các nhánh cần sửa cùng chỗ.
- **API và chat dùng chung.** Khải điều phối thay đổi schema và trạng thái run;
  Phú điều phối phần hiển thị chat. Hai người chốt payload và sự kiện trước khi
  nối UI memory hoặc phê duyệt.

- **Hạ tầng:** dùng `docker/`, `scripts/` và `compose.yaml` hiện có; không cần
  thêm `infra/` trùng chức năng. Khi ghép API/worker/MCP vào Docker, mở rộng cấu
  hình hiện tại. PostgreSQL chạy được chưa đồng nghĩa toàn hệ thống đã được Docker hóa.
- **Tests và evals:** test frontend vẫn ở `frontend/tests/`, test ingestion
  ở `data/ingestion/`. `tests/` gốc dành cho luồng xuyên nhiều thành phần như
  hỏi đáp, duyệt/resume, phân quyền và khôi phục. `evals/` chấm chất lượng agent
  bằng bộ câu hỏi/SQL chuẩn; không đưa gold vào RAG hoặc nguồn agent được đọc.
- **Skills:** theo mục 4.2 bản đăng ký, cần `text-to-sql`, `pii-safe-query`,
  `root-cause-analysis`, `sql-review`, `weekly-report`. Mỗi skill có thư mục
  riêng và file Markdown nêu đầu vào/đầu ra, quy trình, giới hạn, ví dụ và kiểm
  tra cuối. Đây là tài liệu agent sử dụng; mã thực thi vẫn ở backend/db-tools.
- **Contracts và packages:** chỉ tách khi có nội dung dùng chung thực tế;
  không nhân bản schema/validator ở nhiều nơi. Hợp đồng frontend hiện đang ở
  `frontend/src/api/contracts.ts` và `frontend/docs/`, cần đối chiếu khi triển khai backend.
- **Ranh giới UC-04:** nghiệp vụ và prompt nằm trong `backend/src/analytics_backend/memories/`;
  `llm/client.py` là phần gọi model thực sự được UC-01/UC-04 dùng chung, còn
  `agents/model.py` ghép hai adapter cho worker. UC-01 vẫn giữ SQL/routing/lời văn nền
  trong `agents/text_to_sql/`; import cũ `prompts.OpenAIModel` được giữ tương thích.
  Những thay đổi ở worker, graph/state, API/contracts và lớp model chung cần review
  khi merge với nhánh khác. Xem [cây UC04 và phạm vi tác động](docs/design/project-structure.md#cập-nhật-triển-khai-uc04-06112026).
- **Tài liệu và đầu ra:** `docs/design/` chứa thiết kế đã thống nhất,
  `docs/guide/` chứa cách sử dụng. Tài liệu riêng của module có thể ở cạnh module.
  Trace, báo cáo và kết quả eval local để dưới `_local/`, chẳng hạn
  `_local/artifacts/`; không cần thêm `artifacts/` ở gốc lúc này.

Phân bố phần triển khai theo 10 use case đã đăng ký; đây không phải đề xuất
tách thành 10 service hay 10 thư mục gốc:

| Use case | Phần triển khai chính | Phụ trách theo đăng ký |
|---|---|---|
| UC-01 | Backend sinh/sửa SQL; db-tools chạy query; skill text-to-sql | Nam |
| UC-02 | semantic và pipeline RAG/retrieval; quản lý tri thức trên UI | Hân |
| UC-03 | Backend kiểm chứng insight/spec; frontend render chart | Khải |
| UC-04 | Backend session, memory, checkpoint; frontend lịch sử | Phú |
| UC-05 | Backend workflow phân tích nhiều bước; skill root-cause-analysis | Hân |
| UC-06 | Backend reviewer; skill sql-review; bộ eval kiểm chứng | Vũ |
| UC-07 | db-tools EXPLAIN; backend chờ duyệt/resume; UI phê duyệt | Khải |
| UC-08 | policies và mã áp quyền/SQL validator dùng chung; skill pii-safe-query | Vũ |
| UC-09 | MCP server stdio, client độc lập và client tích hợp worker qua cờ MCP_EXECUTOR_ENABLED | Nam |
| UC-11 | Backend sinh báo cáo, retrieval sự kiện; frontend; skill weekly-report | Phú |

Mỗi chủ UC phối hợp UI/API và bàn giao test/eval cho phần của mình; hạ tầng,
contracts và thư viện dùng chung là điểm tích hợp của nhóm. Vai trò người làm
UI/backend toàn hệ thống cần thống nhất riêng, không suy ra chỉ từ chủ UC.

## Đánh giá, Checklist an toàn và Video demo

- **Checklist An toàn & MCP (Đã hoàn thiện 100%):** Đầy đủ bảng phân quyền 4 cột cho từng tool, phân tích **Lethal Trifecta**, kết quả chạy **6/6 PASS** cho kiểm thử an toàn & Prompt Injection, Approval Gate & Audit Log, Allowlist MCP Server và ảnh chụp [MCP Inspector](docs/checklist/mcp_inspector.png). Xem chi tiết tại [PROJECT_CHECKLIST.md](docs/checklist/PROJECT_CHECKLIST.md).
  - Tự kiểm tra toàn bộ repository (CI-compatible, exit code `1` khi có `FAIL`):
    ```powershell
    .\_local\venv\Scripts\python.exe scripts/check_project.py .
    ```
    *(Kết quả hiện tại: **9 PASS · 0 WARN · 0 FAIL** trên toàn bộ repository.)*
- **Báo cáo Full Eval & Regression (`v1-baseline` → `v2-improved` → `v3-final`):** Ba lượt có báo cáo trên cùng 305 ca thuộc 10 UC, với **`250/305 → 275/305 → 281/305 (92,1%)`**. V1 còn `incomplete`. V2 và V3 đã chạy đủ. V3 đạt **`acceptance = passed` · `23/23` task PASS**, với 0 lỗi hạ tầng. Xem chi tiết tại [FULL_EVAL_AND_REGRESSION_REPORT.md](docs/checklist/FULL_EVAL_AND_REGRESSION_REPORT.md).
  - Để nạp lại 3 bản snapshot `FULL` (`v1-baseline`, `v2-improved`, `v3-final`) lên màn hình **Đánh giá (`/evaluations`)** trên máy mới mà không cần gọi lại LLM:
    ```powershell
    $env:PYTHONPATH="backend/src;db-tools/src;."
    .\_local\venv\Scripts\python.exe -m scripts.publish_eval_snapshot evals/runs/v1-baseline/full_report.json --uc FULL
    .\_local\venv\Scripts\python.exe -m scripts.publish_eval_snapshot evals/runs/v2-improved/full_report.json --uc FULL
    .\_local\venv\Scripts\python.exe -m scripts.publish_eval_snapshot evals/runs/v3-final/full_report.json --uc FULL
    ```
  - Để hiện chi phí VND tham khảo trên `/evaluations`, đặt `OBS_INPUT_VND_PER_MILLION` và `OBS_OUTPUT_VND_PER_MILLION` trong `.env` trước khi chạy `--assemble`. Khi publish, hệ thống lưu `cost_vnd` vào snapshot dashboard dưới `_local/artifacts/dashboard/`. UI chỉ tính trung bình trên các ca đủ minh chứng; trace bị cắt hoặc thiếu usage giữ null. Xem [phương pháp và độ phủ của phép tính](docs/checklist/FULL_EVAL_AND_REGRESSION_REPORT.md#61-chi-phí-ước-tính-trên-dashboard).
- Worker tự xuất JSONL đã lọc tại `_local/artifacts/traces/<run_id>.jsonl` sau mỗi job; xem [schema trace](docs/design/TRACE_SCHEMA.md). Không ghi SQL/tham số/kết quả thô.
- UC-08 EX theo độ khó được phân tổ offline từ [artifact V3](evals/runs/v3-final/supplemental/uc08-difficulty.json).
- **Video demo & Bộ dữ liệu (Dataset Việt Kết V2):** Vui lòng kiểm tra trong mục **GitHub Releases** của repository để xem video demo đầy đủ và tải bộ 15 tệp CSV dữ liệu Việt Kết V2.

## Tài liệu và cách đóng góp

| Tài liệu | Mục đích |
| --- | --- |
| [Mô tả đề tài](docs/design/Nhom24_de_tai_09_analytics_agent.md) | Bối cảnh, use case, yêu cầu harness và tiêu chí đánh giá |
| [Phụ thuộc giữa 10 Use Case](docs/knowledge/USE_CASE_DEPENDENCIES.md) | Sơ đồ và ma trận phụ thuộc thực tế giữa UC-01 đến UC-09 và UC-11 |
| [Kịch bản quay demo](docs/guide/DEMO_FULL_INTEGRATION.md) | Kịch bản 7 cảnh bao phủ đầy đủ 10 use case |
| [Hướng dẫn viết issue](docs/design/ISSUE_GUIDELINES.md) | Cách đặt tên đơn giản, 4 mục nội dung và ví dụ áp dụng |
| [Mẫu task / feature](docs/design/ISSUE_TEMPLATE.md) | Nội dung dùng khi tạo issue mới |
| [PostgreSQL](docs/guide/POSTGRESQL.md) | Khởi tạo, kết nối, migration và vòng đời dữ liệu |
| [PostgreSQL–MCP và test UC](docs/guide/UC9_LOCAL_TESTS_POSTGRES_WINDOWS.md) | Điền `.env`, role/grant, user MCP và kiểm tra môi trường trước khi test |
| [Backend UC1](docs/guide/BACKEND.md) | Cài đặt, cấu hình agent, chạy API/worker, Docker, API và eval |
| [Nạp dữ liệu](docs/guide/Ingestion_data.md) | Thử mẫu, nạp CSV Việt Kết, tiếp tục sau lỗi và seed user demo |
| [Frontend](frontend/README.md) | Cài đặt, chạy demo, kiểm tra và build |
| [Tích hợp API](frontend/docs/API_INTEGRATION.md) | Endpoint, dữ liệu, luồng run và sự kiện |
| [Đăng nhập](frontend/docs/LOGIN_API.md) | Hợp đồng đăng nhập và tài khoản demo |
| [Quản lý phiên](frontend/docs/SESSION_API.md) | Lịch sử, ghim, đổi tên và xóa phiên |
| [Kế hoạch Docker](frontend/docs/DOCKER_INTEGRATION_PLAN.md) | Điều kiện và trình tự tích hợp toàn hệ thống |

Trước khi triển khai, tạo issue có phạm vi và tiêu chí nghiệm thu rõ ràng theo hướng dẫn trong `docs/design/`. Pull request liên kết issue liên quan, mô tả thay đổi và cách kiểm tra; cập nhật tài liệu khi thay đổi API, cấu hình hoặc luồng sử dụng.

## Thành viên và phân công

Phân công theo bản đăng ký đề tài:

| MSSV | Thành viên | Use case phụ trách |
| --- | --- | --- |
| 23520981 | Nguyễn Trí Hải Nam | UC-01, UC-09 |
| 24520446 | Huỳnh Bảo Hân | UC-02, UC-05 |
| 24520721 | Hồ Tấn Khải | UC-03, UC-07 |
| 24521365 | Trần Gia Phú | UC-04, UC-11 |
| 24522030 | Đặng Hoàng Long Vũ | UC-06, UC-08 |
