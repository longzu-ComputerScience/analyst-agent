# Tham khảo kỹ thuật backend và UC1

Bắt đầu tại [hướng dẫn chạy nhanh](BACKEND.md). Tài liệu này dành cho cách chạy Docker, thử API trực tiếp, test/eval và chi tiết kỹ thuật. Các bước cài đặt chỉ dùng khi cần thiết; giữ cổng và mật khẩu DB đã cấu hình.

Backend gồm FastAPI, worker LangGraph, LangChain gọi dịch vụ tương thích OpenAI
và thư viện Python `db-tools` kết nối PostgreSQL. Đợt này **không có MCP**.
Các lệnh PowerShell bên dưới chạy từ gốc repo, trừ khi ghi khác.

## 1. Chuẩn bị database và Python

Cần Python 3.11/3.12, Docker Desktop chạy Linux containers, PostgreSQL và dữ liệu
đã nạp theo [POSTGRESQL.md](POSTGRESQL.md), [Ingestion_data.md](Ingestion_data.md).
Không xóa volume hoặc dùng `docker compose down -v` để nâng cấp backend.

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\init-env.ps1
docker compose config --quiet
docker compose up -d --wait postgres

py -3.12 -m venv _local/venv
_local/venv/Scripts/python.exe -m ensurepip --upgrade
_local/venv/Scripts/python.exe -m pip install -e ./db-tools -e './backend[test]'
```

Nếu dùng uv: `uv venv --python 3.12 _local/venv`, sau đó
`uv pip install --python _local/venv/Scripts/python.exe -e ./db-tools -e './backend[test]'`.
Không cần activate để dùng các lệnh venv trong hướng dẫn này.

`backend/requirements-tested.txt` ghi phiên bản dependency của môi trường đã
kiểm thử (bao gồm test/ingestion tools). Có thể dùng làm constraints khi cài:
`python -m pip install -c backend/requirements-tested.txt -e ./db-tools -e './backend[test]'`.
Kết quả và phần chưa kiểm chứng ở [BACKEND_VERIFICATION.md](BACKEND_VERIFICATION.md).

Chạy `data.ingestion check/load/seed-app` theo guide ingestion nếu chưa có đủ
schema, dữ liệu và sáu demo user. Backend không tự tạo/nạp các bảng nghiệp vụ.

## 2. Điền `.env` gốc

Giữ các mật khẩu PostgreSQL và cổng đã dùng khi ingestion, thêm cấu hình agent.
Ví dụ bên dưới dùng cổng host 5433; không thay cổng hiện có chỉ để giống ví dụ:

```dotenv
AGENT_API_KEY=your-local-key
AGENT_MODEL=your-provider-model-id
AGENT_ENDPOINT=https://your-provider.example/v1
POSTGRES_HOST=127.0.0.1
POSTGRES_PORT=5433
API_HOST=127.0.0.1
API_PORT=8000
CORS_ORIGINS=http://127.0.0.1:5173,http://localhost:5173
RESULT_TTL_HOURS=24
EVENT_TTL_HOURS=24
LANGSMITH_TRACING=false
```

Endpoint là **base URL**, không thêm `/chat/completions`. Provider phải hỗ trợ
Chat Completions và function/tool calling; không bắt buộc native `json_schema`.
Backend không tự fallback sang mock/model/provider khác khi dịch vụ lỗi.
Không đặt API key vào biến `VITE_*`, commit `.env` hoặc đưa file này vào Docker image.

API dùng `app_runtime`/`APP_RUNTIME_PASSWORD` với `analytics_app`; tools dùng
`mcp_reader`/`MCP_READER_PASSWORD` với `vietket_analytics`. Tên role mcp_reader
được giữ từ bootstrap cũ, không có nghĩa MCP đang được dùng.
Backend dùng nguyên schema DB gốc và không có bước migration riêng. Bảng
`demo_user_credentials` do migration 001 có sẵn của repo/ingestion chuẩn bị từ trước;
file này được giữ nguyên, không thuộc phần bổ sung UC1.

## 3. Chạy local trên DB hiện có

Cách gọn nhất tại gốc repo, bằng Python đã cài backend:

```powershell
python -m analytics_backend.dev
```

Lệnh này chạy API và worker trong cùng terminal, dùng API_HOST/API_PORT từ `.env`.
Log có nhãn riêng; Ctrl+C dừng cả hai; một tiến trình thoát thì tiến trình còn lại
cũng được dừng. Không chạy đồng thời với các lệnh tách riêng dưới đây.

Nếu cần chạy tách riêng để debug:

```powershell
_local/venv/Scripts/python.exe -m uvicorn analytics_backend.main:app --host 127.0.0.1 --port 8000 --no-access-log
```

Mở terminal thứ hai ở gốc repo:

```powershell
_local/venv/Scripts/python.exe -m analytics_backend.worker
```

Không thêm bảng/cột/index. Trạng thái UC1 dùng bản ghi nội bộ `uc01.state` trong
`run_events.payload_safe`; kết quả và văn bản đáp án dùng `results`/`messages`;
thao tác ghim phiên ghi trong `audit_events` với action `session.pin`. SSE loại
bỏ bản ghi trạng thái nội bộ. Ingestion và các file SQL gốc được giữ nguyên.
Các tham số `--host/--port` của uvicorn là giá trị thực khi chạy local; nếu đổi
API_HOST/API_PORT trong `.env`, truyền cùng giá trị ở CLI và API_PROXY_TARGET frontend.

Swagger: [http://127.0.0.1:8000/docs](http://127.0.0.1:8000/docs).
Liveness: `/api/v1/health/live`; readiness: `/api/v1/health/ready`.
Readiness kiểm tra DB/schema ứng dụng, không gọi model tốn phí và không chứng
minh worker/provider đang hoạt động. Thiếu worker thì run vẫn ở queued.

## 4. Chạy API/worker bằng Compose

PostgreSQL mặc định vẫn chạy riêng như trước. Profile backend bật các thành phần mới:

```powershell
docker compose --profile backend build
docker compose --profile backend up -d backend worker
docker compose --profile backend logs -f backend worker
```

Trong container, host DB là `postgres`, port 5432; mapping port trên máy host
không áp vào kết nối container. `.env` được Compose đọc để truyền từng biến cần
thiết; API/worker không được cấp mật khẩu migrator. Base schema phải được
ingestion chuẩn bị theo guide hiện có. Không chạy thêm API local cùng port 8000.

## 5. Demo user và frontend

Chạy `npm run dev` trong `frontend/`. Vite chuyển `/api` đến backend port 8000.
`npm run dev:demo` vẫn chỉ dùng mock và không kiểm chứng backend/model thật.

Đăng nhập bằng username và mật khẩu đã seed qua ALL_PASSWORD hoặc biến riêng.
`GET /api/v1/demo-users` công khai danh sách user enabled. Login xác minh Argon2id,
trả user; request sau dùng header `X-Demo-User-Id` với UUID từ DB.
Đây là **danh tính demo**, không phải authentication production: ai biết UUID
có thể chọn danh tính đó. Không có token/cookie. Mặc định chỉ expose loopback.
Backend vẫn tra role/scope/region từ DB và kiểm tra ownership cho mọi tài nguyên.

Mapping legacy scopes: data:read -> business:read cho marketing/regional;
data:sensitive của HR -> hr:read + hr:compensation:read, không cấp PII khách hàng
hoặc liên hệ nhân viên; admin giữ quyền metadata/duyệt, không tự được PII.
Miền DB BAC/TRUNG/NAM tương ứng north/central/south hiển thị ở frontend.

## 6. Thử API bằng PowerShell

```powershell
$base = 'http://127.0.0.1:8000/api/v1'
$users = Invoke-RestMethod "$base/demo-users"
$demo = $users.items | Where-Object role -eq 'marketing_analyst' | Select-Object -First 1
$headers = @{ 'X-Demo-User-Id' = $demo.id }
$session = Invoke-RestMethod "$base/sessions" -Method Post -Headers $headers -ContentType 'application/json' -Body '{"title":"Thử UC1"}'
$headers['Idempotency-Key'] = [guid]::NewGuid().ToString()
$body = @{ question = 'Có bao nhiêu đơn hàng?'; mode = 'chat' } | ConvertTo-Json
$run = Invoke-RestMethod "$base/sessions/$($session.session_id)/runs" -Method Post -Headers $headers -ContentType 'application/json' -Body ([Text.Encoding]::UTF8.GetBytes($body))
Invoke-RestMethod "$base/runs/$($run.run_id)" -Headers $headers
```

POST run trả 202, không chờ SQL xong. Đọc GET run hoặc SSE
`GET /runs/{run_id}/events`, header Accept: text/event-stream. Nối lại gửi
Last-Event-ID; cursor hết hạn trả 409 EVENT_CURSOR_EXPIRED để tải snapshot.
Idempotency key giống nhau + body giống nhau trả response tạo run cũ; khác body
trả 409. Một phiên chỉ có một active run.

Các endpoint khác: PATCH sessions/{id} (title/pinned), DELETE sessions/{id},
GET results/{id}, POST runs/{id}/cancel, POST runs/{id}/inputs.
Cancel trả 202; chờ GET run xác nhận cancelled rồi mới xóa phiên đang chạy.
Khi waiting_input, gửi `{interaction_id,answer}` lấy từ run.interaction;
các câu làm rõ trong cùng run được tích lũy, tổng tối đa 8.000 ký tự.
Không có memory dùng chung giữa các run trong đợt này.

## 7. Kết quả và giới hạn

Run envelope giữ `request_id,session_id,run_id,status,result,interaction,error`.
`result.sql_answer` theo UC1: intent, sql, tables_used, attempts, result_preview
(list object), answer_text, status, execution_time_ms; có thêm result_id khi lưu bảng.

| SQLAnswer.status | Ý nghĩa |
|---|---|
| ok | Query thành công, có dòng |
| no_data | Query thành công, không có dòng; không tự retry |
| cannot_answer | Thiếu nguồn dữ liệu; không bịa số |
| ambiguous | Chờ làm rõ, run chuyển waiting_input |
| permission_denied | Bị chặn quyền; candidate bị chặn không được chạy |
| error | Lỗi kỹ thuật/an toàn hoặc hết ngân sách |

Business outcome kết thúc run ở succeeded, lỗi kỹ thuật ở failed. Không dùng
Run.status thay SQLAnswer.status. Query tối đa 30 giây, trả tối đa 1.000 dòng,
preview tối đa 50. Executor có thể đọc thêm một dòng probe để xác định truncated;
SQL cuối có LIMIT 1001 khi áp server cap. Top-N nhỏ hơn giữ nguyên giới hạn/thứ tự.
Đáp án được format từ rows thật; không có reviewer/chart/insight giả.

Tối đa 3 candidate SQL/run; output repair tối đa 2 lần riêng biệt. Policy deny,
dangerous SQL không đi vòng correction. Identifier chỉ được COUNT/join theo policy,
không được MIN/ARRAY_AGG để lộ ID. Validator bảo thủ có thể từ chối projection
identifier trung gian trong CTE dù mục tiêu cuối là aggregate; cần xem xét case cụ thể.
Regional scope áp vào từng nguồn bảng qua AST; trường hợp chưa chứng minh an toàn
bị chặn. Masking mặc định tắt; fixture test không trở thành quyền production.

Kết quả full hết hạn mặc định 24 giờ (410); đổi role/scope làm mất quyền đọc
kết quả cũ (403), kể cả preview trong run/session. SSE chỉ replay event 24 giờ.
Worker có lease/fencing; sau crash có thể phải gọi lại model/SELECT, không hứa
exactly-once external calls. Attempt đã persist trước call không được reset.

## 8. Test và eval

```powershell
_local/venv/Scripts/python.exe -m pytest -q
# Regression ingestion, cần requirements hiện có:
_local/venv/Scripts/python.exe -m pip install -r data/ingestion/requirements.txt
_local/venv/Scripts/python.exe -m unittest data.ingestion.test_ingestion -q
```

PostgreSQL integration mặc định skip. Chỉ cấu hình UC01_TEST_ADMIN_DSN tới
**cluster test riêng** có quyền CREATE DATABASE/ROLE; fixture tạo/xóa database
ngẫu nhiên `uc01_test_*`, cấp role test read-only, không dùng DB dataset thật:

```powershell
$env:UC01_TEST_ADMIN_DSN = 'host=127.0.0.1 port=55439 user=test_admin dbname=postgres'
_local/venv/Scripts/python.exe -m pytest -q
Remove-Item Env:UC01_TEST_ADMIN_DSN
```

Business eval cần dataset snapshot thật và cấu hình model. Gold không đi vào prompt:

```powershell
_local/venv/Scripts/python.exe -m evals.uc01.runner --suite full --snapshot dataset-v2-local --materialize
_local/venv/Scripts/python.exe -m evals.uc01.runner --suite full --snapshot dataset-v2-local
_local/venv/Scripts/python.exe -m evals.uc01.runner --suite smoke --snapshot dataset-v2-local --materialize
_local/venv/Scripts/python.exe -m evals.uc01.runner --suite smoke --snapshot dataset-v2-local
_local/venv/Scripts/python.exe -m evals.uc01.runner --suite pii --snapshot dataset-v2-local --unit-only
```

Smoke 10, full 33, PII/RBAC 20 case được giữ từ đặc tả. `--unit-only` chạy 8
case validator/masking/output/trace và đánh dấu skip các case cần model. Các
case E2E có synthetic fixture được đánh dấu chưa kiểm chứng khi chưa provision
fixture; không tính là pass. Correction deterministic >=10 case chạy trong pytest,
không phải số đo chất lượng self-correction của provider thật. Report ở
`_local/artifacts/uc01/`, ghi snapshot/schema/model/policy, EX, latency, token;
cost để null khi chưa có bảng giá provider. Chưa chạy live model thì chưa được
khẳng định đạt EX >=70%, easy >=85% hoặc acceptance E2E PII 100%.

## 9. Xử lý lỗi

- 503 readiness: kiểm tra PostgreSQL, APP_RUNTIME_PASSWORD, schema gốc và seed user.
- Run queued mãi: worker chưa chạy hoặc không kết nối được analytics_app.
- Run failed: kiểm tra AGENT_* và provider function calling; log chỉ có error code an toàn.
- Permission denied: kiểm tra demo role/scopes/region trong DB và policies/rbac.yaml;
  không đổi prompt để lách validator.
- Docker không kết nối được: mở Docker Desktop/Linux engine; `compose config` pass
  chỉ xác nhận cấu hình, không xác nhận image đã build hoặc container chạy.
- Port khác: POSTGRES_PORT cho local; API_PROXY_TARGET trong frontend cho API port khác.
- Windows đường dẫn Unicode: Python hỗ trợ; kiểm thử PostgreSQL native nên dùng
  data directory tên ASCII. Database chính vẫn dùng Docker volume theo repo.

UC-07 đã có API approval và pause/resume; xem [hướng dẫn UC-07](UC07.md).
Các màn tri thức, memory, root-cause, report và API tương ứng thuộc UC
khác chưa được triển khai. Frontend có thể hiển thị lỗi 404 ở các màn này khi dùng
API thật; không trả dữ liệu giả để che chức năng còn thiếu.

## Trò chuyện hỗ trợ và cấu hình prompt

Ngoài hỏi dữ liệu UC1, chat chỉ hỗ trợ **chào hỏi, giới thiệu khả năng và hướng dẫn dùng app**.
Các câu chuyện đời thường/kiến thức chung khác sẽ được nhắc về phạm vi hỗ trợ.
Ví dụ: `Xin chào`, `Bạn có thể làm gì?`, `Hướng dẫn dùng app`.
Nếu câu hỏi vừa chào vừa yêu cầu phân tích, yêu cầu vẫn đi qua UC1 và kiểm tra quyền.

- System prompt và phân loại yêu cầu: `backend/src/analytics_backend/agents/text_to_sql/prompts.py`.
- Adapter UC01: `agents/text_to_sql/model.py`. Prompt/model UC04 (ghi nhớ, compaction, kiểm tra nội dung): `memories/prompts.py` và `memories/model.py`.
- Phần gọi provider/token/repair dùng chung: `llm/client.py`; worker ghép UC01/UC04 qua `agents/model.py:AnalyticsModel`. Sửa prompt UC04 tại module UC04; không đặt thêm prompt ghi nhớ trong module UC01.
- Nội dung trả lời hỗ trợ đã định sẵn: `backend/src/analytics_backend/agents/text_to_sql/support.py`.
- Luồng: `route_request → support_reply` hoặc `route_request → parse_intent → ...`.
- Mỗi lượt thêm một lời gọi model để phân loại; lỗi phân loại không tự chuyển thành câu trả lời hỗ trợ.
- API key, model, endpoint vẫn lấy từ `AGENT_API_KEY`, `AGENT_MODEL`, `AGENT_ENDPOINT` trong `.env` gốc.

Kết quả dữ liệu giữ nguyên `result.sql_answer`. Kết quả hỗ trợ có dạng:

```json
{
  "status": "succeeded",
  "result": {
    "assistant_message": {
      "kind": "capabilities",
      "answer_text": "..."
    }
  }
}
```

`kind` gồm `greeting`, `capabilities`, `app_help`, `out_of_scope`.
Nhánh này không đọc metadata/nghiệp vụ hoặc tạo bảng kết quả SQL.
Tin nhắn và metadata dùng các bảng/snapshot có sẵn; không cần migration hay nạp lại DB.
Frontend hiển thị đầy đủ tin nhắn; các mốc bên phải cho phép xem trước và cuộn tới câu hỏi.
Khi đang xem tin cũ, bấm **Về tin mới nhất** để tiếp tục theo dõi cuối hội thoại.

### Quyền đếm đơn và câu hỏi mẫu

- Khi sinh SQL, model nhận `policy_context` lấy từ chính validator đang chạy,
  ngoài `principal` (role, scopes, assigned_region). Validator vẫn quyết định SQL được chạy.
- Quản lý miền (`regional_manager`, `business:read`) được đếm/tổng hợp đơn trong miền
  được cấp (BAC/TRUNG/NAM). Không được truy vấn PII/lương hay mở phạm vi sang miền khác.
- “Có bao nhiêu đơn hàng?” không chỉ định thời gian thì đếm toàn bộ thời gian trong phạm vi
  tài khoản. Kết quả của quản lý miền ghi rõ miền được áp dụng.
- “Cho vài ví dụ về khả năng” trả các câu hỏi mẫu khác với phần giới thiệu;
  không trình bày ví dụ như số liệu đã truy vấn. Gửi một câu cụ thể để chạy truy vấn.

### Cách diễn đạt kết quả truy vấn

`backend/src/analytics_backend/agents/text_to_sql/answer_text.py` viết phần trả lời
bằng tiếng Việt từ kết quả đã thực thi: số lượng, tiền, nhiều chỉ số và kết quả theo nhóm.
Ví dụ `order_count = 624474` với tài khoản miền Nam được diễn đạt thành
“Hiện có 624.474 đơn hàng ở miền Nam trong dữ liệu hiện có.”

Tên chỉ số quen thuộc được đổi sang nhãn dễ đọc; số dùng dấu phân cách kiểu Việt Nam.
Phạm vi miền và mốc thời gian được đưa vào câu trả lời; mốc kết thúc vẫn là ngày loại trừ.
Giá trị thiếu không đổi thành 0, tỷ lệ không tự nhân 100, kết quả bị cắt được nhắc rõ.
Bản tóm tắt nhiều dòng lấy tối đa ba dòng mẫu, không tự suy ra xu hướng hay nguyên nhân.
Formatter này được dùng làm phương án dự phòng nếu bước LLM diễn đạt không hoàn tất hoặc không qua kiểm tra.
SQLAnswer và các bảng DB vẫn giữ contract hiện tại. Gửi câu hỏi mới sau khi khởi động lại
API/worker để nhận cách diễn đạt mới; tin nhắn đã lưu không được viết lại.

Nhãn cột hiển thị tiếng Việt được backend gửi trong `SQLAnswer.column_labels` và
`QueryResult.columns[].label`; key dữ liệu/SQL giữ nguyên. Nhãn được dùng chung cho
câu tóm tắt và bảng kết quả, kể cả khi mở kết quả đã lưu. Model được hướng dẫn sinh
alias tiếng Việt có dấu. Alias tiếng Anh chưa nhận diện dùng nhãn “Chỉ số N” để
không đoán sai ý nghĩa; xem SQL để kiểm tra biểu thức gốc khi cần.

### LLM viết câu trả lời và hiệu ứng chữ

Sau khi truy vấn thành công, LangGraph chạy `compose_answer`: LLM viết lời văn tiếng Việt.
Backend gửi nhãn cột và tham chiếu `[[v1]]`, `[[v2]]` thay cho giá trị ô dữ liệu;
phạm vi/thời gian cũng dùng tham chiếu `[[context]]`. Không gửi giá trị ô thực tế cho bước này.
Backend kiểm tra tham chiếu, chặn chữ số không gắn tham chiếu rồi điền giá trị đã lấy từ SQL
và kiểm tra đầu ra trước khi lưu/hiển thị. Cách này bảo vệ nguồn của số liệu; vẫn cần
đối chiếu bảng/SQL vì kiểm tra tham chiếu không chứng minh toàn bộ nhận xét của LLM là đúng.
Nếu model lỗi, trả sai tham chiếu hoặc bỏ phạm vi, giữ kết quả SQL và dùng câu dự phòng.

Mỗi lượt dữ liệu thành công có thêm một lời gọi model qua AGENT_* hiện có.
Chào hỏi/hướng dẫn app vẫn dùng nội dung hỗ trợ đã duyệt; từ chối quyền không gửi tới bước viết lại.
SSE tiếp tục báo tiến trình node; không truyền token model chưa kiểm tra.
Giao diện hiện dần câu trả lời mới sau khi đã nhận nội dung hoàn chỉnh và kiểm tra an toàn.
Đây là hiệu ứng hiển thị từng chữ, không phải token streaming từ provider.
Các câu trả lời lịch sử mở ngay; chế độ giảm chuyển động cũng bỏ hiệu ứng.

### Trình bày SQL, bảng và mốc hội thoại

API định dạng SQL xuống dòng/thụt lề khi trả snapshot cho giao diện, gồm cả các lượt đã lưu.
SQL thực thi và chữ ký xác thực không bị thay đổi bởi bước trình bày này.
Với câu trả lời mới, giao diện chờ phần chữ hiện xong mới mở bảng, biểu đồ và các nút chi tiết.
Hội thoại cũ và chế độ giảm chuyển động hiển thị đủ ngay.
Các mốc hội thoại dùng khoảng cách dày hơn; hover/focus mở rộng mốc hiện tại và hai mốc
lân cận theo khoảng cách. Thiết bị chạm giữ vùng bấm cao hơn để dễ chọn.

### Top N, phần tóm tắt và thứ tự tháng

`truncated` chỉ phản ánh giới hạn thực thi SQL (cắt kết quả bởi backend).
`summary_sampled` cho biết lời văn chỉ được cung cấp vài dòng mẫu; bảng vẫn chứa đủ các dòng
đã trả. Hai cờ này độc lập. Top 10 trả đủ 10 dòng không được gọi là “một phần kết quả”.
Mô tả có thể dùng `[[rows]]` để nhắc đúng số dòng của truy vấn và hướng người dùng xem bảng.

Bảng nhận diện cột tháng và hiển thị tăng dần theo tháng trước khi phân trang,
giữ nguyên các dòng được chọn bởi truy vấn top N. Không thêm tháng ngoài tập top N.
Footer ghi “Tháng tăng dần”; các bảng không có cột tháng hợp lệ giữ thứ tự từ truy vấn.
Với yêu cầu cả năm, TimeRange dùng mốc kết thúc loại trừ vào ngày 01/01 năm sau;
backend hiệu chỉnh trường hợp model nhầm 31/12 khi không có khoảng ngày/tháng/quý cụ thể.
