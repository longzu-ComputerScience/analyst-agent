# UC-04 — Hội thoại nhiều lượt và bộ nhớ người dùng

- Mảng K chính · K4
- Phụ trách · Trần Gia Phú
- Giai đoạn · Phase 2 · P2-02
- Trạng thái · Đã nghiệm thu bộ UC04: full 39/39 lượt, EX 100%; xem bằng chứng trong UC04_Implementation.md
- Cập nhật · 06/11/2026 · Tách prompt/model UC04, đồng bộ lưu trữ và ranh giới tích hợp

## Contract cập nhật bộ lọc — sửa sau eval 06/11

Trong câu nối tiếp, `filters.set/add` cập nhật từng khóa được cung cấp và giữ các khóa còn lại; `filters.remove` xóa rõ các khóa được chỉ định. `set {}` không xóa cả bộ lọc. `kind=new` khởi tạo state mới. Ví dụ đổi Nam → Bắc chỉ thay region, giữ delivered và kỳ phân tích. Schema, prompt và backend dùng cùng contract; bộ chấm lưu kind/changes và state trước lượt để chẩn đoán. Bằng chứng sáu lượt (báo cáo cũ đã dọn).

## Các điểm cập nhật so với đề xuất ban đầu

Bảng lịch sử dưới đây ghi lần đồng bộ thiết kế trước các vòng eval. Hiện đã có full eval cuối 39/39; xem UC04_Implementation.md. Một số phần đã được bổ sung qua các lần triển khai trước; bảng này hợp nhất chúng và sửa các mô tả cũ còn sót.

| Nội dung | Đề xuất/mô tả cũ | Code và thiết kế hiện tại |
|---|---|---|
| Prompt và adapter | Logic model UC04 nằm cùng `text_to_sql/prompts.py` của UC01. | `memories/prompts.py` và `memories/model.py` riêng UC04; `llm/client.py` dùng chung; `agents/model.py` ghép UC01/UC04 cho worker. |
| Ngôn ngữ prompt | Chỉ dẫn UC04 bằng tiếng Việt, chưa mô tả chính sách ngôn ngữ đầu ra. | Chỉ dẫn/mô tả field UC04 bằng tiếng Anh; summary, câu hỏi làm rõ và mô tả sở thích yêu cầu tiếng Việt. Keys/enums và trích dẫn giữ nguyên; lời văn mặc định tiếng Việt, tôn trọng lựa chọn vi/en rõ ràng. |
| Vị trí state phiên | Đề xuất thêm con trỏ checkpoint trực tiếp vào `sessions`, summary ở metadata phiên chưa chốt. | Bảng `session_memory` giữ `checkpoint_ref`, `principal_snapshot`, `summary`, `summary_through`; `sessions` giữ vai trò quản lý phiên. |
| Checkpointer/resume | Mô tả chung dễ hiểu thành native LangGraph resume từng node. | Gọi `PostgresSaver` trực tiếp để lưu snapshot an toàn ở schema `agent_checkpoints`; graph vẫn `compile()` không gắn checkpointer. Worker khôi phục state ứng dụng và dựng lại graph. |
| Công bố kết quả | Cấp ID trước, tạo checkpoint rồi mới ghi kết quả. | Trong cùng giao dịch: ghi kết quả lấy ID → tạo checkpoint phân tích → cập nhật con trỏ phiên và hoàn tất run. Rollback toàn bộ nếu lỗi. |
| Thứ tự xử lý | Sơ đồ đặt compaction sau phân loại/ghi sở thích và trộn luồng các UC tương lai. | Worker chuẩn bị context/compaction trước planner UC04. Sơ đồ chính chỉ mô tả luồng hiện tại; UC02/UC06/UC07 là hợp đồng tích hợp riêng, chưa triển khai trong đợt UC04. |
| Phạm vi bộ nhớ | Ban đầu ba khóa phân tích, chưa bao phủ đầy đủ sở thích cách trả lời. | Sáu khóa chuẩn và `presentation.*`; override một lượt, chống trùng, xác nhận đổi giá trị và kiểm tra nội dung ở cả chat/API sửa. |
| Kiểm chứng | Các ca tích hợp UC07 và full eval được liệt kê cùng bước nghiệm thu UC04. | Tách test UC04 hiện có, bằng chứng lịch sử và các ca tích hợp tương lai. Đã có full eval cuối sau sửa prompt/state: 39/39 lượt qua; EX 100%. |

## Tóm tắt thiết kế

| Bước | Thiết kế tóm tắt | Ví dụ dễ hình dung |
|---|---|---|
| **1. Mở phiên hoặc gửi tin nhắn** | Backend dùng `session_id` để nạp `AnalysisState` đã chốt từ PostgreSQL. Phiên mới có thể dùng sở thích đã lưu của tài khoản. | Mở lại chat cũ, agent biết bạn đang xem giá trị giao dịch thuần tháng 9 của miền Nam. |
| **2. Lưu sở thích khi được yêu cầu** | AI suy luận phạm vi ghi nhớ từ câu nói và ngữ cảnh. Backend kiểm tra nguồn, quyền và giá trị; chỉ gọi `save_user_preference` để ghi khi phạm vi là lâu dài. Người dùng có thể xem, sửa và xóa sở thích. | Sau khi đang dùng triệu đồng, “sau này luôn như vậy” có thể lưu mặc định; “lần này thôi” không lưu. |
| **3. Nén ngữ cảnh trước khi hiểu câu hỏi phân tích** | Nén khi có 6 lượt hoàn tất chưa được tóm tắt hoặc prompt dự kiến vượt 60% ngân sách đầu vào. Giữ tối đa 2 lượt gần nhất. Bản tóm tắt giữ mục tiêu, state, kết luận và câu hỏi đang mở. | Chat vẫn hiện lịch sử đầy đủ. Model nhận phần tóm tắt và các lượt gần nhất. `AnalysisState` giữ nguyên. |
| **4. Hiểu câu hỏi nối tiếp** | Dựa vào state đã chốt để đổi đúng trường người dùng nhắc đến. Hỏi lại nếu có nhiều cách hiểu. | “Tách theo kênh” chỉ thêm chiều kênh. “So với cái kia” có hai mốc phù hợp thì agent hỏi bạn chọn mốc nào. |
| **5. Chuyển intent cho UC-01** | UC-01 sinh, kiểm tra quyền/schema và thực thi SQL theo intent đã ghép. Các bước UC02/UC06/UC07 chỉ là điểm nối tương lai ở mục 6. | “Đổi sang năm 2026” giữ chỉ số/bộ lọc đã có và chỉ đổi kỳ của truy vấn. |
| **6. Chốt state sau khi chạy thành công** | Lưu intent thực tế, SQL đã loại literal và tham chiếu kết quả trong cùng giao dịch công bố. Lỗi/chờ làm rõ không đổi state phiên. | Sau khi đổi sang năm 2026 thành công, câu “Tách theo kênh” kế thừa năm 2026. |
| **7. Kiểm thử và chấm eval** | Chạy ít nhất 5 hội thoại, mỗi hội thoại 4–6 lượt. Yêu cầu EX ≥ 80% trên các lượt nối tiếp cần SQL. Kiểm thử riêng việc mở lại phiên, nén, hỏi làm rõ và cách ly sở thích. | Đóng rồi mở lại app, hỏi “Bỏ Lazada ra” và kiểm tra kết quả theo kỳ đã lưu. |

UC-04 duy trì ngữ cảnh phân tích qua nhiều lượt và áp dụng sở thích đã lưu khi người dùng mở phiên mới. UC-04 chuyển intent đã đủ ngữ cảnh cho UC-01 để sinh, kiểm tra, thực thi và tự sửa SQL. PostgreSQL giữ trạng thái phiên và sở thích. Backend chọn dữ liệu cần đưa vào từng lần gọi model.

Căn cứ thiết kế gồm [mô tả đề tài, mục UC-04](Nhom24_de_tai_09_analytics_agent.md#uc-04-hội-thoại-nhiều-lượt-và-bộ-nhớ-người-dùng), [issue P2-02](issues/09-phase2-uc04-memory-state.md) và [cấu trúc dự án](project-structure.md).

## 0. Hiện trạng và luồng hoạt động tổng thể

| Thành phần hiện có | Phần UC-04 bổ sung |
|---|---|
| API phiên, lịch sử chat, worker và kết quả có thời hạn | Nạp state đã chốt của phiên trước khi hiểu lượt mới. Lưu tham chiếu checkpoint khi có kết quả phân tích hợp lệ. |
| Graph UC-01 có `IntentSpec`, vòng tự sửa SQL và luồng `waiting_input` | Nhận diện câu nối tiếp, ghép intent và giữ các lựa chọn cần thiết khi hỏi lại. |
| Worker/graph UC01 có vòng đời run | Worker lưu snapshot `uc04.run` và `uc04.analysis` qua `PostgresSaver`; con trỏ phân tích nằm ở `session_memory`. Graph chưa native-resume từng node. UC07 có thể dùng chung kho khi tích hợp sau. |
| Có bảng `user_memories`, `MemoryDialog` và lời gọi API từ frontend | Nối API thật, kiểm tra quyền sở hữu, xác thực giá trị và áp dụng sở thích. |

### Sơ đồ xử lý lượt hỏi hiện tại

```mermaid
flowchart TD
    A["Tạo run, worker xác thực phiên và tài khoản"] --> B["Nạp state đã công bố, summary và sở thích hợp lệ"]
    B --> C{"Đến ngưỡng compaction?"}
    C -->|Có| D["Tóm tắt phần cũ, backend gắn nguyên AnalysisState"]
    C -->|Chưa| E["Planner UC04: phân loại lượt, changes, scope và presentation"]
    D --> E
    E --> F{"Có đề xuất persistent?"}
    F -->|Có| G["Kiểm tra evidence, giá trị và nội dung; gọi tool trong worker"]
    G --> H{"Kết quả ghi/đối chiếu?"}
    H -->|Cần xác nhận đổi giá trị| I["waiting_input: memory_confirmation; chưa chạy SQL"]
    I -->|Cập nhật hoặc giữ nguyên, cùng run| G
    H -->|Đã lưu, trùng, giữ nguyên hoặc từ chối| J{"Loại yêu cầu chính?"}
    F -->|Không| J
    J -->|Mơ hồ hoặc scope chưa rõ| K["waiting_input: clarification; state phiên giữ nguyên"]
    K -->|Bổ sung thông tin, cùng run| E
    J -->|Chỉ bộ nhớ| L["Phản hồi trạng thái; không đổi AnalysisState"]
    J -->|Hỗ trợ| M["Câu hỗ trợ nền; cá nhân hóa lời văn khi có profile"]
    J -->|Phân tích| N["Backend ghép intent và chuyển UC01 sinh, kiểm tra SQL"]
    N --> O["Thực thi hoặc tự sửa SQL trong ngân sách của run"]
    O -->|Thành công ok/no_data| P["Ghi kết quả, checkpoint phân tích và con trỏ trong cùng giao dịch"]
    O -->|Lỗi, hủy hoặc bị từ chối| Q["Giữ AnalysisState phiên đã chốt"]
    P --> R["Hiển thị kết quả và tiếp tục hội thoại"]
```

Worker chạy `prepare()` trước `plan_turn()`, kể cả lượt có thể được phân loại là ghi nhớ/hỗ trợ. Khi xác nhận thay đổi bộ nhớ, backend dùng lại kế hoạch gốc; không gọi planner để đoán lại quyết định `replace|keep`. Nội dung tự do có thể được kiểm tra lại trước ghi. Các đề xuất sở thích độc lập có thể đã lưu trước khi một mục khác chờ xác nhận; không có giao dịch bao trùm toàn bộ câu chat.

Sơ đồ không bao gồm RAG, Reviewer hay phê duyệt truy vấn. Đó là hợp đồng phối hợp tại mục 6, không phải luồng UC07 đã được viết trong UC04.

### Sơ đồ tương tác giữa các file

Các đường dẫn đầy đủ được liệt kê ở mục 8. `AnalyticsModel` là điểm ghép adapter, không phải agent mới hay service mới.

```mermaid
flowchart TD
    Chat["Chat UI / endpoints.ts"] --> API["API phiên/run/input"]
    API --> Repo["database/repositories.py"]
    Repo --> Worker["worker.py"]
    Worker --> Compact["memories/compaction.py: prepare"]
    Compact --> MemoryModel["memories/model.py"]
    MemoryModel --> MemoryPrompt["memories/prompts.py"]
    Worker --> Graph["text_to_sql/graph.py + nodes.py"]
    Graph --> State["memories/analysis_state.py"]
    Graph --> Models["agents/model.py: AnalyticsModel"]
    Models --> MemoryModel
    Models --> SQLModel["text_to_sql/model.py + prompts.py"]
    MemoryModel --> Client["llm/client.py: SDK, structured output, usage, repair"]
    SQLModel --> Client
    Graph -->|preference_writer callback| Worker
    Worker --> Review["memories/safety.py: kiểm tra nội dung trước khóa DB"]
    Review --> MemoryModel
    Worker --> Tool["memories/tools.py: save_user_preference"]
    Tool --> Prefs["memories/preferences.py"]
    Worker --> Checkpoint["database/checkpoints.py: PostgresSaver"]
    Compact --> Session[("session_memory: summary và watermark")]
    Checkpoint --> CP[("agent_checkpoints")]
    Worker --> Session
    Prefs --> UM[("user_memories")]
    Dialog["MemoryDialog.tsx"] --> MemoryAPI["api/routes/memories.py"]
    MemoryAPI --> Prefs
    Prefs -->|API sửa nội dung tự do| Review
```

UC01 sở hữu sinh/kiểm tra/thực thi SQL. UC04 bổ sung state/context và sở thích ở điểm nối dùng chung. Import UC01 cũ `text_to_sql.prompts.OpenAIModel` vẫn trỏ đến adapter UC01 qua lớp tương thích; worker chủ động dùng `AnalyticsModel`. Chỉ dẫn UC04 dùng tiếng Anh, phần nội dung đầu ra được yêu cầu viết tiếng Việt; xem chính sách ngôn ngữ ở mục 4.

## 1. Tiêu chí 1 — Các lượt nối tiếp đạt EX ≥ 80%

### Thiết kế

Mỗi phiên có một `AnalysisState` đã chốt. Các trường phân tích dùng cùng cách biểu diễn với `IntentSpec` của UC-01 để intent sau khi ghép có thể đi thẳng vào bước sinh SQL.

| Trường | Giá trị lưu |
|---|---|
| `metric` | Chỉ số nghiệp vụ đang phân tích. |
| `dimensions` | Các chiều phân nhóm đang dùng. |
| `filters` | Bộ lọc theo trường và điều kiện, phân biệt rõ bao gồm và loại trừ. |
| `time_range` | Ngày bắt đầu và ngày kết thúc loại trừ. |
| `last_sql` | Biểu diễn SQL đã thực thi của lần phân tích gần nhất, đã xử lý literal nhạy cảm trước khi lưu vào checkpoint. |
| `last_result_ref` | Tham chiếu tới kết quả của cùng lần thực thi. Backend kiểm tra quyền và hạn lưu khi đọc. |

Backend nạp state đã chốt rồi phân biệt câu hỏi mới, câu nối tiếp và câu trả lời làm rõ. Với câu nối tiếp, model đề xuất thao tác có cấu trúc trên từng trường. Backend kiểm tra và áp dụng thao tác giữ, đặt, thêm hoặc xóa. Trường không được đề cập giữ giá trị cũ. Câu hỏi độc lập tạo intent mới. UC-01 nhận intent đầy đủ và thực hiện các bước kiểm tra theo quyền hiện hành.

| Lượt | Câu hỏi | Thay đổi trên state |
|---|---|---|
| 1 | Giá trị giao dịch thuần tháng 9/2026 của miền Nam là bao nhiêu? | Đặt chỉ số, miền Nam và kỳ tháng 9/2026. |
| 2 | Còn quý trước thì sao? | Chỉ đổi kỳ sang `[2026-04-01, 2026-07-01)` theo quy ước đề xuất. |
| 3 | Tách theo kênh giúp tôi. | Thêm chiều kênh. |
| 4 | Bỏ kênh Lazada ra. | Thêm điều kiện loại Lazada. Câu “bỏ bộ lọc kênh” mới xóa bộ lọc kênh. |

Đề xuất hiểu “quý trước” là quý dương lịch ngay trước quý chứa kỳ đang xem. Nếu kỳ tham chiếu trải qua nhiều quý và câu hỏi thiếu mốc, dùng luồng làm rõ ở mục 5.

### Kiểm chứng

Chuẩn bị ít nhất **5 hội thoại, mỗi hội thoại 4–6 lượt**, có SQL và kết quả chuẩn cho các lượt cần truy vấn. **EX là số lượt nối tiếp có kết quả đúng chia cho tổng số lượt nối tiếp được kỳ vọng chạy SQL**. Lượt cần SQL mà agent sinh sai, chạy lỗi hoặc hỏi lại không cần thiết tính là sai. Lượt được kỳ vọng hỏi làm rõ chấm riêng. Kiểm tra thêm state sau từng lượt để xác định trường nào bị ghi đè khi EX sai.

## 2. Tiêu chí 2 — Mở lại phiên và tiếp tục đúng ngữ cảnh

### Thiết kế

Frontend tiếp tục dùng `POST /sessions/{session_id}/runs`. Backend xác thực quyền sở hữu phiên trước khi nạp checkpoint. Mỗi lượt có một `run_id` và bộ đếm thử SQL riêng. Phiên cũ chưa có checkpoint khởi tạo state rỗng và hỏi lại nếu câu nối tiếp thiếu mốc tham chiếu.

**Định danh checkpoint.** `database/checkpoints.py` gọi trực tiếp LangGraph `PostgresSaver` trên kết nối/giao dịch ứng dụng, lưu ở schema `agent_checkpoints`. Dùng `thread_id = run_id`, namespace `uc04.run` cho snapshot run và `uc04.analysis` cho state phân tích đã chốt. Mỗi phiên giữ một tham chiếu tới **checkpoint cụ thể** chứa `AnalysisState` đã chốt gần nhất. Worker nạp state đó cho lượt mới. Tham chiếu gồm `thread_id`, `checkpoint_ns` và `checkpoint_id` để lượt mới đọc đúng phiên bản đã công bố.

Sau khi truy vấn thực thi thành công với đầu ra `ok` hoặc `no_data`, `Worker.finish()` mở giao dịch: ghi `results` để lấy ID, tạo `AnalysisState` gắn ID đó, lưu checkpoint phân tích, cập nhật `session_memory.checkpoint_ref` và hoàn tất run. Tất cả cùng kết nối/giao dịch; `execution.success` phải đúng trước khi công bố. Nếu worker dừng giữa lúc lưu checkpoint và công bố, phiên vẫn đọc checkpoint đã chốt trước đó. Retry cùng run phải công bố nhất quán và tránh ghi đè state mới hơn. Dùng cơ chế một run đang hoạt động trên mỗi phiên đã có trong DB.

| Kết quả của run | State phiên |
|---|---|
| Đang chờ làm rõ, đang chờ duyệt hoặc vừa được đưa lại vào hàng đợi | Giữ state trước. Chat hiển thị trạng thái của đúng run. |
| SQL gốc hoặc phương án rẻ hơn chạy thành công | Chốt intent và kết quả của phương án thực tế đã chạy. |
| Từ chối, hủy, timeout hoặc lỗi | Giữ state trước. Trạng thái `succeeded` riêng lẻ chưa đủ vì UC-07 dùng trạng thái đó cả khi đã xử lý xong quyết định từ chối. |

Hợp đồng cần chốt với UC-07 là `effective_intent`, SQL an toàn và tham chiếu kết quả ở bước hoàn tất run. Ví dụ, nếu yêu cầu cả năm được thay bằng phương án 30 ngày, lượt tiếp theo phải kế thừa 30 ngày. Hàng đợi và thao tác phê duyệt thuộc UC-07.

**Giới hạn resume hiện tại.** `graph.compile()` chưa truyền checkpointer. Snapshot không chứa program counter tự phục hồi của graph; run được khôi phục từ state ứng dụng trong `run_events` rồi dựng lại graph. Mở lại phiên để hỏi lượt mới và trả lời làm rõ cùng run đã có cơ chế; không đồng nghĩa UC07 native-resume SQL đã duyệt được triển khai.

### Kiểm chứng

Đóng app giữa hội thoại, mở lại cùng phiên và hỏi tiếp. Kiểm tra thêm trường hợp worker khởi động lại, hai phiên hỏi cùng một câu nối tiếp, cùng một run được retry, và mở lại chat khi run đang chờ duyệt. Ca chọn phương án 30 ngày/từ chối thuộc tích hợp UC07 về sau; không yêu cầu viết hoặc chạy UC07 trong đợt UC04 này.

## 3. Tiêu chí 3 — Compaction giữ đủ bốn mục và bảo toàn state

### Ngưỡng hiện tại

**Bắt đầu với 6 lượt hỏi chưa được tóm tắt hoặc khi prompt dự kiến vượt 60% ngân sách đầu vào của ứng dụng, tùy điều kiện nào đến trước.** Một lượt tính theo câu hỏi người dùng đã được xử lý xong. Ngưỡng 6 giúp dễ demo và phù hợp với độ dài hội thoại mẫu. Đây là mặc định thử nghiệm, cần hiệu chỉnh bằng dữ liệu thực tế.

Kiểm tra trước khi ghép ngữ cảnh cho lần gọi model tiếp theo. Giữ nguyên tối đa 2 lượt hoàn tất gần nhất, nén phần cũ hơn rồi đặt mốc theo lượt cuối đã đưa vào tóm tắt. Nhờ vậy bộ đếm dựa trên phần lịch sử chưa nén và tránh tóm tắt lại cùng dữ liệu sau mỗi câu. Khi ước tính token, dùng prompt đã ghép và chừa dung lượng cho đầu ra. Ngân sách đầu vào là cấu hình của ứng dụng phù hợp với model và quota đang dùng. Nếu prompt vượt ngưỡng chủ yếu do dữ liệu truy xuất hoặc kết quả công cụ, giới hạn phần đó trước rồi đo lại.

Ngân sách mặc định là `UC04_INPUT_BUDGET=16000`, ngưỡng 60% tương ứng khoảng 9.600 token ước tính. Lịch sử tính các run đã kết thúc (`succeeded/failed/cancelled`) còn đúng principal và nằm sau `summary_through`. Với chat ngắn, trước lượt 7 sẽ nén lượt 1–4 và giữ lượt 5–6. Không phải chu kỳ cứng mỗi sáu tin nhắn. Nếu phần nén quá dài, backend chỉ nén một tiền tố vừa ngân sách; những lượt chưa tới watermark được xem xét ở lần sau.

Ước tính dùng `cl100k_base` khi khả dụng, nếu không dùng số byte UTF-8 bảo thủ; phần tĩnh gồm system/skill/schema theo adapter. Đây là ngưỡng điều phối, không phải phép đếm chính xác toàn bộ request của từng provider hay giới hạn cứng của context window.

### Prompt và cấu trúc summary

`memories/model.py.summarize_context()` gửi `history`, `previous_summary` và `analysis_state` cho model với `SUMMARY_RULES` tiếng Anh trong `memories/prompts.py`. Model chỉ trả ba trường `goal`, `conclusions`, `open_questions` bằng tiếng Việt, giữ nguồn `run_id` và không tự tạo facts. Backend sao chép state đã chốt thành trường thứ tư; không nhờ AI viết lại state. Prompt yêu cầu goal/mỗi mục tối đa 300 ký tự; schema hiện tại cho goal tối đa 1.200 và tối đa 10 mục mỗi danh sách, nên giới hạn 300 là chỉ dẫn prompt chứ chưa là ràng buộc đầy đủ của validator.

### Thiết kế

| Mục bắt buộc | Cách tạo |
|---|---|
| `goal` | Mục tiêu phân tích đang theo đuổi. |
| `analysis_state` | Sao chép trực tiếp từ checkpoint đã chốt. |
| `conclusions` | Tóm tắt các kết luận đã đưa ra, giữ tham chiếu tới lượt hoặc kết quả khi cần bằng chứng. |
| `open_questions` | Các câu hỏi còn mở hoặc cần làm rõ. |

Tách nội dung lưu để hiển thị lịch sử khỏi nội dung gửi model. Bảng kết quả thô, log công cụ trùng và lỗi SQL đã xử lý được loại khỏi prompt. Backend kiểm tra bản tóm tắt bằng schema, yêu cầu đủ bốn trường và so sánh toàn bộ `AnalysisState` trước và sau nén. Danh sách kết luận hoặc câu hỏi mở có thể rỗng khi thực tế chưa có mục nào. Nếu kiểm tra thất bại, giữ bản tóm tắt hợp lệ trước đó và dùng checkpoint cùng các lượt gần nhất còn vừa ngân sách. Backend có thể bỏ thêm các lượt khỏi context của lần gọi, và không gửi summary nếu tổng ước tính vẫn vượt ngân sách. Không xóa lịch sử chat trong DB. Nếu riêng phần tĩnh/state đã lớn thì việc bỏ lịch sử chưa đảm bảo request nằm dưới ngưỡng; đây là giới hạn cần benchmark tiếp, không thay state để ép vừa ngân sách.

`analysis_state` trong bản tóm tắt phản ánh thời điểm nén. Khi ghép prompt cho lượt sau, backend lấy state từ checkpoint đã chốt mới nhất. Lịch sử, kết luận và tham chiếu cũ chỉ được đưa vào context trong phạm vi quyền hiện hành.

### Kiểm chứng

Tạo một ca riêng có ít nhất 6 lượt hoàn tất rồi gửi câu nối tiếp để kiểm tra nén tự kích hoạt. Thêm một ca ít lượt nhưng có prompt dài để kiểm tra ngưỡng token. Xác nhận đủ bốn mục, state giữ nguyên, lượt tiếp theo có EX đúng và ghi nhận số token trước/sau nén. Dùng số liệu này cùng độ trễ của lời gọi tóm tắt để điều chỉnh ngưỡng.

## 4. Tiêu chí 4 — Sở thích được áp dụng ở phiên mới và cách ly theo người dùng

### Thiết kế

**Dùng tool nội bộ `save_user_preference` để ghi vào PostgreSQL.** Model quyết định ý định và phạm vi ghi nhớ bằng ngữ nghĩa của tin nhắn cùng ngữ cảnh, trả đề xuất có cấu trúc qua structured output hiện có. Backend không dùng regex hoặc danh sách từ khóa để quyết định lại ý định của người dùng. Backend xác thực nguồn yêu cầu, danh tính, phạm vi được lưu và giá trị theo danh mục trước khi gọi tool. Tool là điểm thực thi thao tác lưu; model không được tự cấp quyền hoặc tự ghi DB.

| `scope` do AI suy luận | Hành vi backend |
|---|---|
| `persistent` | Người dùng muốn áp dụng cho các lần sau. Chỉ ghi sau khi kiểm tra nguồn, quyền và key/value hợp lệ. |
| `turn` | Chỉ áp dụng trong lượt hiện tại, không ghi bộ nhớ dài hạn. |
| `uncertain` | Ý định, phạm vi hoặc giá trị chưa đủ rõ; hỏi làm rõ trong cùng run, không ghi đoán. |
| `none` | Không yêu cầu lưu, phủ định hoặc chỉ trích dẫn/câu hỏi về ghi nhớ; không ghi. |

“Nhớ”, “luôn nhớ”, “sau này luôn”, “sau này luôn thực hiện” là các ví dụ diễn đạt, không phải cú pháp bắt buộc. Khi câu hiện tại chỉ nói “nhớ” và lượt trước đã xác định đơn vị triệu đồng, AI có thể suy luận giá trị cần lưu từ ngữ cảnh. Nếu chưa rõ người dùng đang nói tới sở thích nào thì hỏi lại. Xét phạm vi theo từng sở thích: câu “đừng lưu miền nhưng từ giờ dùng triệu đồng” không được bị từ chối toàn bộ chỉ vì có từ phủ định.

### Luồng ghi từ chat

1. Người dùng nhắn “Tôi thích xem theo triệu đồng, ghi nhớ giúp tôi”. Model có thể đề xuất `{"key":"display_unit","value":"million_vnd","scope":"persistent","evidence":"ghi nhớ giúp tôi"}`. Câu “Hiển thị theo triệu đồng lần này” có scope `turn` hoặc chỉ đặt `display_unit` của lượt, không ghi DB.
2. Backend đối chiếu `evidence` với tin nhắn người dùng hiện tại trong run để xác thực nguồn, không dò từ khóa ghi nhớ trong đoạn này. Giá trị có thể được AI hiểu từ lịch sử/context được phép, nhưng context RAG, lịch sử, bản tóm tắt và kết quả truy vấn không được tự kích hoạt ghi khi người dùng hiện tại không muốn lưu. Nếu người dùng nói “nhớ tôi thích cái này” mà giá trị chưa rõ, chọn `uncertain` hoặc trả câu hỏi làm rõ, chuyển `waiting_input` và giữ yêu cầu gốc theo run.
3. `nodes.py` gọi callback `preference_writer` do worker cấp. Worker kiểm tra giá trị và, với nội dung tự do cần ghi, gọi classifier trước khi khóa DB. Sau đó worker xác minh lease/cancel/principal rồi gọi `memories/tools.py.save_user_preference`; tool kiểm tra scope/evidence và chuyển `preferences.py` đối chiếu/trả no-op/hỏi xác nhận hoặc ghi vào `user_memories`. ID tài khoản và mã thao tác lấy từ worker, không nhận từ model.
4. Sau khi giao dịch thành công, chat trả “Đã ghi nhớ đơn vị hiển thị mặc định là triệu đồng”. Nếu DB lỗi, báo lưu thất bại. Lượt chỉ yêu cầu ghi nhớ kết thúc với phản hồi dạng tin nhắn và giữ nguyên `AnalysisState`. Nếu tin nhắn có cả câu phân tích, graph trả trạng thái lưu riêng với kết quả phân tích. Phê duyệt và resume truy vấn chỉ áp dụng cho nhánh phân tích.

### Chống trùng và xác nhận đổi giá trị

AI chuẩn hóa ý nghĩa về key/value; backend đối chiếu bản ghi thật của chính tài khoản trước khi ghi. Cùng key và cùng giá trị còn hiệu lực trả `unchanged`, giữ version/thời điểm/hạn lưu và không tạo bản trùng. Khác giá trị trả `confirmation_required` chứa giá trị đang lưu, giá trị đề xuất và snapshot ID/version. Đây là xác nhận sở thích UC04, không phải phê duyệt truy vấn UC07.

Run chuyển `waiting_input`, interaction loại `memory_confirmation`; chat hiển thị hai nút **Cập nhật / Giữ nguyên**. Quyết định gửi về `/runs/{run_id}/inputs` với `memory_action=replace|keep`, đúng interaction và đúng chủ phiên. Backend giữ kế hoạch gốc và snapshot chờ trong state run; resume không yêu cầu model đoán lại kế hoạch hoặc phân loại câu trả lời có/không.

Chỉ replace đã được xác nhận và khớp snapshot ID/version mới cập nhật. Nếu mục đã bị sửa/xóa/hết hạn trong lúc chờ và vẫn cần thay đổi, hỏi lại theo giá trị hiện hành; không tự áp xác nhận cũ lên snapshot mới. Nếu giá trị hiện tại đã bằng đề xuất thì trả unchanged. Giữ nguyên/hủy không thay mục đang chờ; các mục độc lập đã lưu thành công được thông báo riêng và không bị hoàn tác. Với câu vừa phân tích vừa thay sở thích, chờ quyết định trước khi tiếp tục SQL, giữ state phiên đã chốt trong lúc chờ.

### Hợp đồng tool và bản ghi

| Thành phần | Quy tắc |
|---|---|
| Đầu vào model đề xuất | `key`, `value`, `scope`, `evidence`, `equivalent_value` tùy chọn. `evidence` trích tin nhắn user hiện tại, có thể ngắn như “nhớ”; không bắt buộc chứa lại giá trị đã được hiểu từ context. Một thao tác ghi một mục, tối đa 12 đề xuất với khóa khác nhau trong một lượt. |
| Dữ liệu backend cấp | ID tài khoản đã xác thực, `run_id` và mã thao tác. Model chỉ được đề xuất dữ liệu sở thích. |
| Ghi dữ liệu | Upsert theo `(user_id, key)`. Bản ghi ví dụ có `key = display_unit`, `value_safe = "million_vnd"` dạng JSONB, `version = 1` và `expires_at`. |
| Kết quả | `saved` sau commit; `unchanged` nếu đã có cùng giá trị; `confirmation_required` nếu cần xác nhận thay đổi; `kept` nếu người dùng giữ nguyên; `skipped` khi AI chọn scope không lưu; `rejected` nếu nguồn không hợp lệ; hoặc lỗi ghi. |
| Retry | Dùng `idempotency_records` với actor, route nội bộ và mã thao tác ổn định theo run. Ghi dấu và upsert trong cùng giao dịch. Giữ dấu đủ lâu cho vòng đời retry của run. Retry trả kết quả thao tác cũ và giữ các sửa đổi mới từ UI. |
| TTL | **90 ngày từ lần ghi hoặc sửa**. Lọc hết hạn khi đọc. Sửa bằng `version` để phát hiện xung đột. |

| Khóa cho phép | Ví dụ | Nơi áp dụng |
|---|---|---|
| `display_unit` | `vnd`, `million_vnd` | Bước trình bày kết quả. Giữ số liệu gốc để kiểm tra. |
| `default_region` | `north`, `central`, `south` | Intent thiếu bộ lọc miền và quyền hiện hành cho phép. |
| `calendar_convention` | `calendar_quarter` | Bước hiểu kỳ tương đối. Mở rộng khi có quy tắc tính kỳ tương ứng. |
| `response_tone` | `friendly`, `formal`, `neutral` | Lời văn câu trả lời phân tích và hỗ trợ. |
| `response_length` | `concise`, `balanced`, `detailed` | Độ dài diễn giải; không bỏ bằng chứng/số liệu bắt buộc. |
| `response_language` | `vi`, `en` | Ngôn ngữ lời văn, không thay giao diện hoặc dữ liệu gốc. |
| `presentation.<topic>` | `presentation.examples` → `Ưu tiên ví dụ ngắn.` | Sở thích cách trả lời khác do AI chuẩn hóa theo chủ đề, tối đa 300 ký tự/mục và 12 mục còn hiệu lực/tài khoản. |

Khóa chuẩn lưu mã enum; sở thích cách trả lời khác lưu một câu tự nhiên, không lưu nguyên cả tin nhắn. Planner được hướng dẫn không đề xuất PII, bí mật, kết quả/SQL, tác vụ tự động hay thay đổi quyền/quy tắc nghiệp vụ. Backend kiểm tra namespace/độ dài và các dạng nội dung cấm rõ ràng. Trước khi ghi nội dung tự do thay đổi, classifier riêng phải trả `presentation_only`; nội dung pha trộn, không chắc, thiếu/sai output hoặc provider lỗi đều không ghi. Kiểm tra này áp dụng cả chat lẫn API sửa, không dựa riêng vào lời hứa trong prompt planner. API xem, sửa, xóa từ `MemoryDialog` dùng chung `preferences.py` và lấy ID tài khoản từ phiên đăng nhập.

Classifier nhận câu đề xuất như dữ liệu không đáng tin dưới system chuyên kiểm tra, không nhận quyền/công cụ để ghi. Output chỉ là category, tối đa một request/lần kiểm tra và 250 output token; không tự sửa output. Bằng chứng kiểm tra chỉ dùng cho đúng giá trị được xét. Worker thực hiện trước khi khóa job/run/actor; API thực hiện ngoài khóa rồi kiểm tra lại ownership/version trước ghi. Từ chối nội dung trả 422; chưa kiểm tra được trả 503; giữ nguyên bản cũ. Mục enum/UI giữ nguyên giá trị không cần kiểm tra AI. Các mẫu nhận diện cục bộ không quyết định ý định persistent/turn, và không phải bằng chứng nhận diện tuyệt đối mọi PII; chất lượng classifier vẫn cần kiểm chứng với model triển khai.

**Trùng ý nghĩa:** với khóa chuẩn, so sánh giá trị chuẩn hóa. Với văn bản tự nhiên, AI đọc các mục hiện có và tái sử dụng key cùng chủ đề. Nếu cùng ý nghĩa, AI trích đúng giá trị cũ vào `equivalent_value`; backend chỉ bỏ ghi trùng nếu giá trị hiện hành vẫn khớp trích dẫn đó. Nếu dữ liệu đã thay đổi hoặc ý mới khác ý cũ thì hỏi xác nhận theo ID/version. Không gọi thêm model hay dùng embeddings cho bước chống trùng này. Việc nhận đúng chủ đề/ý nghĩa phụ thuộc model; không bảo đảm tuyệt đối không còn mục gần trùng nếu model chọn sai key.

### Áp dụng ở phiên mới

Prompt riêng UC04 đặt tại `memories/prompts.py`, adapter tại `memories/model.py`; phần gọi SDK/schema/token/repair dùng chung tại `llm/client.py`. Worker ghép với adapter UC01 qua `agents/model.py`, không đặt prompt ghi nhớ trong module SQL. Chỉ dẫn UC04 dùng tiếng Anh; câu hỏi làm rõ, summary và mô tả sở thích tự do yêu cầu tiếng Việt. Không dịch trích dẫn evidence/equivalent_value hoặc đổi keys/enums. Lời văn mặc định tiếng Việt, có thể theo lựa chọn vi/en rõ ràng của người dùng. Không đổi định dạng DB hoặc ngưỡng compaction khi tách prompt.

Khi ghép ngữ cảnh, lấy sở thích còn hiệu lực và liên quan tới yêu cầu. Trong phạm vi quyền hiện hành, ưu tiên yêu cầu rõ của lượt hiện tại, sau đó là state phân tích đang tiếp tục, rồi mới tới sở thích mặc định. Bộ lọc đã được chốt trong một phiên tiếp tục thuộc state của phiên đó sau khi sở thích bị sửa hoặc xóa.

Planner có thêm `presentation={tone,length,language,notes}` cho yêu cầu chỉ áp dụng lượt hiện tại; không tự ghi DB. Backend ghép sở thích đã lưu với override của lượt thành `response_preferences`, chuyển dưới dạng dữ liệu trong human message cho bước viết lời văn, không nối nội dung bộ nhớ vào system prompt. Mục vừa lưu hoặc người dùng chọn giữ nguyên được áp dụng theo giá trị thực tế. Các lượt tiếp theo xây lại profile từ DB nên override không trở thành mặc định.

Lời văn phân tích giữ cơ chế tham chiếu ô kết quả và kiểm tra số liệu; sở thích trình bày không được đổi facts hay SQL. Câu hỗ trợ được diễn đạt lại từ nội dung đã duyệt khi có profile; thất bại thì dùng nội dung gốc. Thông báo lưu/xác nhận/lỗi vẫn dùng mẫu xác định. Chế độ eval `--economy` không gọi model diễn đạt nên không kiểm chứng giọng văn/độ dài/văn bản tự do.

### Kiểm chứng

Gửi yêu cầu lưu trong chat phiên A. Kiểm tra tool ghi đúng một bản ghi và chat xác nhận sau commit. Mở phiên B của cùng tài khoản và kiểm tra đơn vị được áp dụng khi người dùng chưa nhắc lại. Test retry, yêu cầu chỉ áp dụng lần này, làm rõ mục mơ hồ, chỉ dẫn giả trong kết quả truy xuất và lỗi DB. Kiểm tra thêm sửa, xóa, hết hạn, từ chối payload chứa PII hoặc kết quả truy vấn, và cách ly tài khoản.

Kiểm tra thêm các biến thể ý định bằng model thật: câu ngắn “nhớ” có ngữ cảnh, “sau này luôn”, phủ định, chỉ áp dụng lượt này, nhiều sở thích khác phạm vi trong cùng câu và thiếu tham chiếu. Test backend bằng model giả chứng minh việc thực thi `scope`; không thay thế eval suy luận của model thật. Bộ kiểm tra ý định ngày 06/11/2026 đạt 7/7 trên model/prompt tại thời điểm đo, trước khi dịch/tách prompt mới; không thay thế eval bản hiện tại: báo cáo (báo cáo cũ đã dọn).

## 5. Tiêu chí 5 — Hỏi lại khi câu nối tiếp mơ hồ

### Thiết kế

Với câu “so với cái kia”, backend cung cấp các tham chiếu phù hợp từ lịch sử phiên và state đã chốt. Nếu có nhiều kết quả hợp lý hoặc thiếu tham chiếu, agent trả câu hỏi cụ thể, ví dụ “Bạn muốn so với tháng 8 hay với quý II?”. Tái sử dụng `waiting_input` và liên kết câu trả lời với đúng run đang chờ. Giữ intent gốc và các lựa chọn liên quan trong trạng thái của run để tiếp tục sau khi mở lại ứng dụng. Chỉ chạy SQL sau khi xác định được ý người dùng.

### Kiểm chứng

Tạo hội thoại có hai kết quả có thể được tham chiếu. Xác nhận agent hỏi lại và số lần thực thi SQL của run vẫn bằng 0. Gửi câu làm rõ, kiểm tra agent tiếp tục đúng run, dùng đúng kỳ được chọn và trả kết quả khớp gold.

## 6. Hợp đồng tích hợp và lưu trữ

UC04 hiện ghép với luồng UC01 và chính sách truy cập đang có. Các điểm UC02/UC06/UC07 dưới đây là hợp đồng cho nhánh tích hợp tương lai, không phải chức năng đã viết hoặc kiểm thử trong phạm vi UC04.

| Use case | Điểm nối | Hành vi cần giữ khi ghép |
|---|---|---|
| UC-01 | `schemas/uc01.py`, `text_to_sql/state.py`, `nodes.py`, `model.py`, `prompts.py`, `agents/model.py` | Truyền intent đã ghép vào bước sinh SQL. Dùng lại schema đầu ra, giới hạn thử SQL và luồng làm rõ. Kiểm tra hồi quy câu hỏi một lượt. |
| UC-02 | Bước truy xuất trước sinh SQL và dữ liệu truyền cho `generate_sql()` | Dùng intent đã đủ ngữ cảnh để tìm chỉ số, bảng và định nghĩa liên quan. Semantic layer cung cấp định nghĩa nghiệp vụ. Sở thích chỉ cung cấp mặc định trong phạm vi được phép. |
| UC-06 | Nhánh review của graph | Nếu reviewer yêu cầu sinh SQL mới, SQL mới đi qua validator và kiểm tra chi phí. Chỉ công bố kết quả cuối cùng đã qua các bước bắt buộc. |
| UC-07 | `graph.py`, `worker.py`, API run và trạng thái chat | Chia sẻ cấu hình checkpointer và phân biệt lượt mới với resume. Snapshot phương án thay thế cần mang `effective_intent`. Thay đổi phạm vi sau phê duyệt phải được phản ánh trong state. |
| UC-08 | Lúc nạp context, truy lại kết quả và kiểm tra SQL | Kiểm tra quyền hiện hành. Nếu quyền đã đổi, loại dữ liệu cũ không còn được phép khỏi context và áp lại policy cho truy vấn mới. |

Khi worker khởi động lại mà kết quả của truy vấn đã duyệt chưa xác định được, áp dụng quy tắc khôi phục của UC-07. Chỉ công bố checkpoint phân tích mới khi có kết quả đã được xác nhận.

### Đối chiếu thiết kế UC07 ngày 06/11/2026

Đã đọc bản cục bộ `_local/UC07_Dac_ta_Thiet_ke_Cai_dat.md` (ngày tài liệu 04/11/2026). Tách prompt/model UC04 không đổi module `approvals/` hoặc vị trí cost gate UC07. Các điểm cần chốt khi ghép là native `interrupt/resume` so với snapshot UC04, pause-aware worker, phân biệt hai loại job resume, serializer state và `effective_intent` của phương án rẻ hơn. Không lấy `last_sql` đã loại literal của UC04 làm SQL để thực thi sau duyệt.

Chi tiết và ca kiểm tra tương lai nằm trong [đối chiếu UC04–UC07](UC04_UC07_Integration_Review.md). Đây là review thiết kế, không sửa file UC07 hoặc triển khai UC07. Hợp đồng UC07 vẫn cần owner chốt trước merge.

### Dữ liệu ghi bền vững

| Nơi lưu | Nội dung hiện tại | Khi cập nhật |
|---|---|---|
| `sessions` | Chủ sở hữu, trạng thái và metadata phiên; không thêm cột con trỏ UC04 vào bảng này. | Theo vòng đời phiên hiện có. |
| `session_memory` | `session_id`, `checkpoint_ref`, `principal_snapshot`, `summary`, `summary_through`, `updated_at`. | Con trỏ/principal khi công bố kết quả; summary/watermark ngay sau nén hợp lệ, kể cả run hiện tại lỗi về sau. |
| Schema `agent_checkpoints` | Bảng do `PostgresSaver.setup()` tạo; snapshot `uc04.run` và `uc04.analysis` có payload đã lọc theo điểm ghi. | Worker gọi saver trực tiếp, không tự động checkpoint program counter từng node. |
| `run_events` / state ứng dụng | Attempts, kế hoạch, phần làm rõ, receipt, interaction, pending memories và các lựa chọn. | Checkpoint ứng dụng trước/sau các bước để retry/resume cùng run. |
| `user_memories` | `(user_id,key)`, chuỗi JSONB `value_safe`, version, thời điểm cập nhật và hết hạn. | Lưu/sửa sau kiểm tra hoặc xóa theo yêu cầu. Lọc hết hạn khi đọc; không có job dọn hết hạn định kỳ trong UC04 hiện tại. |

Không đổi schema khi thêm khóa giọng văn/độ dài hoặc tách/dịch prompt. `session_memory` được bổ sung bằng `data/ingestion/migrations/002_uc04_session_memory.sql`; `python -m analytics_backend.database.setup_memory` khởi tạo/nâng cấp bằng tài khoản migrator. Runtime dùng quyền đã cấp, không tự thực hiện DDL.
Khi phiên bị archive, backend chặn truy cập theo vòng đời phiên; chưa có job tự dọn checkpoint. Việc dọn phải bảo toàn các snapshot còn được con trỏ phiên tham chiếu. Dữ liệu checkpoint chỉ đọc từ backend qua tra cứu đã xác thực. Trace hiện ghi request/run theo ngữ cảnh và thống kê trigger, token trước/sau, lượt giữ lại, watermark; không xem đây là hồ sơ usage đầy đủ của mọi provider. Tránh ghi prompt thô, giá trị sở thích hoặc literal nhạy cảm vào trace.

## 7. API và giao diện

Đường dẫn dưới đây tính từ prefix API đang dùng trong ứng dụng. API phiên, run và input dùng lại. API bộ nhớ đã nối backend thật.

| API | Hành vi |
|---|---|
| `GET /sessions/{session_id}` | Mở lịch sử và hiển thị run đang hoạt động nếu có. Checkpoint nội bộ được backend dùng khi xử lý lượt mới. |
| `POST /sessions/{session_id}/runs` | Tạo lượt hỏi mới. Worker nạp state đã công bố của phiên. |
| `POST /runs/{run_id}/inputs` | Trả lời làm rõ hoặc `memory_action=replace|keep` cho đúng interaction `memory_confirmation`. Kiểm tra đúng run/chủ phiên, trạng thái chờ và interaction; không dùng memory_action cho loại input khác. |
| `GET /runs/{run_id}/events` | Cập nhật tiến trình, câu hỏi làm rõ và xác nhận bộ nhớ trên đúng lượt. Trạng thái phê duyệt truy vấn thuộc UC07 khi tích hợp. |
| `GET /memories` | Trả các mục còn hiệu lực của tài khoản hiện tại cho `MemoryDialog`. |
| `PATCH /memories/{id}` | Kiểm tra chủ sở hữu, `value_safe` và `version`. Trả `409` nếu phiên bản đã đổi, `422` nếu giá trị sai quy tắc, `404` nếu mục không tồn tại hoặc thuộc tài khoản khác; `503` nếu chưa kiểm tra được nội dung tự do. Không ghi đè version/TTL khi từ chối hoặc lỗi kiểm tra. |
| `DELETE /memories/{id}` | Xóa mục thuộc tài khoản hiện tại và cập nhật danh sách trên giao diện. |

Yêu cầu ghi nhớ qua chat dùng cùng dịch vụ xác thực và cập nhật với API bộ nhớ. Frontend giữ chuỗi cho `value_safe`: khóa chuẩn dùng lựa chọn có sẵn, `presentation.*` dùng textarea tối đa 300 ký tự. DB vẫn lưu chuỗi JSONB, không cần migration thêm cho các khóa mới. Khi mở lại chat, câu hỏi làm rõ xuất hiện tại lượt đang chờ. Phê duyệt truy vấn/hàng đợi quản trị là hợp đồng UC07 tương lai, không thuộc tương tác xác nhận bộ nhớ UC04.

## 8. Cây thư mục hiện tại và ranh giới thay đổi

Các đường dẫn dưới đây phản ánh code UC04 hiện có, đối chiếu với [README](../../README.md#cấu-trúc-repository) và [cập nhật cây UC04](project-structure.md#cập-nhật-triển-khai-uc04-06112026). Dấu `+` là thêm cho đợt UC04, `~` là điểm nối có sửa, `=` là dùng lại. `[chung]` cần review khi merge với nhánh khác, không thuộc riêng UC04.

```text
AnalyticAIAgent/
├── backend/
│   ├── ~ pyproject.toml
│   ├── ~ requirements-tested.txt
│   ├── src/analytics_backend/
│   │   ├── + memories/                 # Nghiệp vụ UC04
│   │   │   ├── analysis_state.py       # State, TurnPlan và thao tác ghép intent
│   │   │   ├── compaction.py           # Ngưỡng, summary, watermark và fallback
│   │   │   ├── context.py              # Metadata gọn cho context UC04
│   │   │   ├── preferences.py          # Quản lý user_memories/version/TTL
│   │   │   ├── presentation.py         # Profile mặc định và override một lượt
│   │   │   ├── safety.py               # Kiểm tra nội dung và bằng chứng đã kiểm tra
│   │   │   ├── prompts.py              # Prompt UC04 tiếng Anh, prose yêu cầu tiếng Việt
│   │   │   ├── model.py                # Adapter UC04: planner, nén, review, hỗ trợ
│   │   │   └── tools.py                # Tool lưu sở thích, thông báo và xác nhận
│   │   ├── + llm/client.py             # [chung] SDK, structured output, usage và repair
│   │   ├── + agents/model.py           # [chung] AnalyticsModel ghép UC01/UC04
│   │   ├── agents/text_to_sql/
│   │   │   ├── + model.py              # Adapter UC01 tách từ lớp model cũ
│   │   │   ├── ~ prompts.py            # Prompt nền UC01 và import tương thích
│   │   │   ├── ~ nodes.py              # [chung] Nối planner/context/callback UC04
│   │   │   ├── ~ state.py              # [chung] State graph mở rộng
│   │   │   ├── ~ graph.py              # [chung] Routing và checkpoint ứng dụng
│   │   │   ├── ~ narration.py          # Áp profile, giữ kiểm tra facts/slot
│   │   │   └── ~ answer_text.py        # Renderer đơn vị tiền và fallback
│   │   ├── database/
│   │   │   ├── + checkpoints.py        # [chung] Snapshot PostgresSaver
│   │   │   ├── + setup_memory.py       # Khởi tạo/nâng cấp bằng migrator
│   │   │   └── ~ repositories.py       # [chung] Interaction làm rõ/xác nhận bộ nhớ
│   │   ├── api/routes/
│   │   │   └── + memories.py           # GET/PATCH/DELETE bộ nhớ thật
│   │   ├── schemas/
│   │   │   ├── ~ uc01.py               # Loại phản hồi memory
│   │   │   └── ~ api.py                # memory_action trong SubmitInput
│   │   ├── ~ main.py                   # [chung] Router và reviewer cho API bộ nhớ
│   │   └── ~ worker.py                 # [chung] Prepare, writer callback và publish
│   └── tests/
│       ├── + test_uc04_memory.py
│       ├── + test_uc04_reporting.py
│       ├── + test_model_composition.py
│       └── ~ test_provider.py
├── data/ingestion/
│   ├── ~ schema.py                     # Nâng cấp các layout cũ đã biết
│   └── migrations/
│       └── + 002_uc04_session_memory.sql
├── frontend/src/
│   ├── api/
│   │   ├── ~ contracts.ts
│   │   └── ~ endpoints.ts
│   ├── components/
│   │   └── ~ analysis.tsx              # memory_confirmation: Cập nhật/Giữ nguyên
│   └── features/
│       ├── chat/ChatPage.tsx           # = Dùng vòng đời chat hiện có
│       └── memories/MemoryDialog.tsx   # ~ Nhãn dễ đọc, enum/text và sửa/xóa
├── frontend/tests/
│   ├── + memory-confirmation.test.tsx
│   └── + memory-presentation.test.tsx
├── evals/uc04/
│   ├── conversations.jsonl             # Hội thoại và gold SQL độc lập
│   ├── compaction.jsonl
│   ├── clarification.jsonl
│   ├── case_metadata.json             # Rubric độ khó từng lượt
│   ├── runner.py                      # Eval API/worker/PostgreSQL
│   ├── reporting.py                   # Chỉ đọc JSON; EX/usage/độ trễ/so sánh
│   ├── acceptance.py                  # Gộp bằng chứng có provenance
│   ├── smoke.py
│   ├── preference_smoke.py
│   └── results/                       # Báo cáo chọn lọc có ngày/phạm vi
├── tests/
│   ├── ~ conftest.py
│   └── + test_uc04_postgres.py         # Tích hợp UC04, không triển khai UC07
└── docs/
    ├── design/UC04_Implementation.md   # Trạng thái kiểm chứng và giới hạn
    └── guide/UC4_DEMO.md               # Câu demo và tài khoản cụ thể
```

`llm/client.py` được cả UC01 và UC04 dùng, không chứa prompt nghiệp vụ. `TextToSQLModel` không có `plan_turn/summarize_context`; `MemoryModel` không có `generate_sql`. `AnalyticsModel` ghép adapter cho worker với một provider và thống kê usage dùng chung. Module UC01 giữ import tương thích cho các consumer cũ; không tạo bản sao vòng SQL riêng cho UC04.

### Thứ tự triển khai/kiểm chứng còn lại

1. Phần code và setup UC04 đã có. Máy hiện hữu đã nâng cấp thì không cần chạy schema lại chỉ vì tách/dịch prompt; môi trường mới cần schema nền và `python -m analytics_backend.database.setup_memory`.
2. Demo bằng app thật theo `UC4_DEMO.md`: hỏi nối tiếp, mở lại phiên, sở thích ở phiên mới, xác nhận đổi giá trị, chặn nội dung và compaction. Khởi động lại API/worker để nạp code mới.
3. Sửa các lỗi quan sát được khi demo, chốt model/prompt/snapshot và bản baseline/candidate. Chỉ sau khi người dùng chốt mới chạy full eval; không tự gọi model trong đợt cập nhật tài liệu.
4. Khi ghép nhánh khác, review các điểm `[chung]`. Ca UC02/UC06/UC07 chạy sau khi owner tích hợp; chưa dùng chúng để kết luận bản UC04 hiện tại đã triển khai những use case đó.

## 9. Ma trận kiểm thử và bàn giao

| Ca | Kỳ vọng | Tiêu chí |
|---|---|---|
| Đổi kỳ, thêm chiều, loại Lazada và xóa bộ lọc | Thay đúng trường được yêu cầu và kết quả thực thi khớp gold. | 1 |
| Câu mới đổi chủ đề trong cùng phiên | Intent mới dùng đúng câu hỏi hiện tại và mặc định hợp lệ. | 1 |
| Mở lại phiên sau khi dừng app hoặc worker | Câu tiếp theo dùng đúng state đã chốt của phiên. | 2 |
| **Tích hợp tương lai, ngoài phạm vi hiện tại:** UC-07 chọn phương án 30 ngày, hoặc từ chối | Khi chạy thành công, câu tiếp theo dùng kỳ 30 ngày. Khi từ chối, giữ kỳ trước đó. | 2 |
| Worker dừng giữa lúc tạo checkpoint và công bố | Phiên chỉ đọc checkpoint đã công bố. Retry cùng run công bố nhất quán. | 2 |
| Nén theo số lượt hoặc ngân sách token | Đủ bốn mục, state bằng nhau và câu nối tiếp khớp gold. | 3 |
| Tóm tắt mới sai schema | Giữ bản hợp lệ trước đó và state đã chốt. | 3 |
| Tạo phiên mới, sửa/xóa/hết hạn sở thích, truy cập chéo tài khoản | Áp dụng đúng giá trị hiện hành của người dùng và cách ly tài khoản. | 4 |
| Chat yêu cầu ghi nhớ, worker retry hoặc DB báo lỗi | Gọi tool đúng khóa. Retry không ghi đè bản sửa mới hơn. Chat xác nhận sau commit và báo lỗi nếu ghi thất bại. | 4 |
| Hai kết quả có thể là “cái kia” | Hỏi làm rõ, chưa chạy SQL và tiếp tục đúng run sau khi có câu trả lời. | 5 |
| Phân tách adapter/prompt | UC01 độc lập vẫn gọi được; planner/nén/review chọn prompt UC04; usage và repair dùng hạ tầng chung. | Cấu trúc |
| Prompt tiếng Anh, output theo hợp đồng ngôn ngữ | Chỉ dẫn/schema description UC04 bằng tiếng Anh; summary/câu làm rõ/mô tả sở thích tiếng Việt; evidence giữ nguyên. Đầu ra model thật cần demo, không suy ra từ fake model. | Cấu trúc/4 |
| Bộ nhớ tự do, override và nội dung không được phép | API/chat từ chối nội dung cấm hoặc review lỗi; version/TTL không đổi khi từ chối. Override một lượt không ghi mặc định. | 4 |
| Đổi sở thích trong lúc chờ xác nhận hoặc kiểm tra nội dung | Kiểm tra lại ID/version, hỏi lại hoặc trả xung đột; không ghi đè từ quyết định cũ. | 4 |

Bàn giao gồm tài liệu hợp đồng tích hợp, tập tối thiểu 5 hội thoại từ 4–6 lượt, kết quả EX theo từng lượt cần SQL, kết quả các ca làm rõ và resume, cùng số liệu compaction trước/sau. Dùng bộ so sánh EX của UC-01 nếu phù hợp. Ca compaction chạy riêng khi cần vượt ngưỡng 6 lượt hoàn tất.

### Đo token và độ trễ

Code hiện đặt system instruction riêng và dữ liệu lượt trong human message. Model adapter cộng usage provider trả về; runner ghi token, độ trễ từng lượt, độ khó và fingerprint bộ eval. `reporting.py` tổng hợp EX tổng/theo độ khó, token/độ trễ trung bình và so sánh hai báo cáo đầy đủ. Thiếu usage hoặc bảng giá thì để chi phí chưa xác định, không coi là miễn phí. Chi phí có giá chỉ là ước tính, chưa phản ánh chiết khấu cache/phí router.

Chưa có cơ chế chủ động tối ưu prompt cache hoặc báo cáo riêng cached-input usage; để giai đoạn sau theo yêu cầu người dùng. Compaction được kiểm chứng bằng bốn mục và state giữ nguyên, không mặc định summary luôn giảm token với hội thoại ngắn.

### Trạng thái bằng chứng và phần đang chờ

- Core ngày 05/11/2026 có báo cáo 5 hội thoại/27 lượt, EX 20/20 lượt nối tiếp SQL; compaction và làm rõ có ca riêng. Đây là bằng chứng của phiên bản/model/snapshot lúc đó, không phải full eval của prompt mới.
- Bản tách/dịch prompt và kiểm tra nội dung đã có test cơ chế với model giả, PostgreSQL fixture và kiểm tra tương thích UC01. Chi tiết/ngày đo nằm ở [UC04_Implementation.md](UC04_Implementation.md).
- Đo riêng các đoạn prompt UC04 bằng `cl100k_base`: 2.742 → 1.145 token ước tính; không gồm lịch sử/schema/câu hỏi và không phải hóa đơn provider. Xem báo cáo (báo cáo cũ đã dọn).
- Người dùng demo trước; chất lượng giọng văn, ngôn ngữ, suy luận/kiểm tra nội dung và chống trùng ngữ nghĩa của bản mới vẫn cần model thật. Full eval mới và so sánh hai lần đầy đủ theo mục 6 đặc tả chưa thực hiện; chỉ chạy sau khi người dùng chốt.
- Native graph resume từng node, job dọn checkpoint và tích hợp các UC khác chưa nằm trong phần UC04 đã kiểm chứng. Không sửa hoặc triển khai UC07 trong lần đồng bộ design này.
