# Đề xuất tích hợp Amazon Bedrock cho AnalyticAIAgent

## Dự án hỗ trợ gì hiện tại?

Backend đã cho phép đổi nhà cung cấp chat bằng `AGENT_API_KEY`, `AGENT_ENDPOINT` và `AGENT_MODEL`. Cơ chế này dùng `ChatOpenAI`, nên key phải hợp lệ với endpoint đã chọn và endpoint phải triển khai giao thức OpenAI Chat Completions. Với các luồng cần dữ liệu có cấu trúc, model và endpoint còn phải hỗ trợ gọi hàm theo schema mà dự án sử dụng. Một key hợp lệ chỉ giải quyết bước xác thực. [Cấu hình mẫu](../../../.env.example) · [Client hiện tại](../../../backend/src/analytics_backend/llm/client.py)

| Luồng | Cấu hình và yêu cầu hiện tại |
| --- | --- |
| UC-01 (Text-to-SQL), UC-03 (insight), UC-04 (memory) | Dùng chung `AnalyticsModel`. Client yêu cầu output theo schema Pydantic và theo dõi số lần sửa output, token usage. [AnalyticsModel](../../../backend/src/analytics_backend/agents/model.py) · [Client hiện tại](../../../backend/src/analytics_backend/llm/client.py) |
| UC-02 (RAG) | Bộ viết lại truy vấn và bộ sinh câu trả lời cũng dùng `ChatOpenAI`. `UC02_CHAT_MODEL` và `UC02_CHAT_ENDPOINT` cho phép đổi model và endpoint, còn key vẫn lấy từ `AGENT_API_KEY`. Luồng trả lời có schema citation và có thể gọi `search_knowledge` để bổ sung ngữ cảnh. [Query transformer](../../../backend/src/analytics_backend/retrieval/query_transform.py) · [RAG answerer](../../../backend/src/analytics_backend/retrieval/semantic_answer.py) |
| Embedding và lập chỉ mục | Truy vấn và lập chỉ mục dùng `OpenAIEmbeddings`. Nên cấu hình riêng `EMBEDDING_API_KEY`, `EMBEDDING_ENDPOINT`, `EMBEDDING_MODEL`, `EMBEDDING_DIMENSIONS` khi chat và embedding chạy ở hai dịch vụ. Hiện cấu hình thiếu key hoặc endpoint riêng có thể lấy từ chat. Schema pgvector hiện hỗ trợ 768 hoặc 1536 chiều. [Cấu hình embedding](../../../backend/src/analytics_backend/config.py) · [Semantic layer](../../../backend/src/analytics_backend/retrieval/semantic_layer.py) · [Index worker](../../../backend/src/analytics_backend/retrieval/index_worker.py) |

## Có dùng được Bedrock API key với Claude Haiku 4.5 không?

**Có thể tích hợp, nhưng cấu hình hiện tại chưa gọi trực tiếp được tổ hợp này.** AWS chấp nhận Bedrock API key dưới dạng Bearer token qua `AWS_BEARER_TOKEN_BEDROCK`. Claude Haiku 4.5 hỗ trợ Converse và Anthropic Messages trên Bedrock Runtime. AWS liệt kê Chat Completions là không hỗ trợ cho model này trên cả Runtime và Mantle, nên điền Bedrock key vào `AGENT_API_KEY` rồi trỏ `AGENT_ENDPOINT` vào AWS sẽ không khớp giao thức. [Cách dùng Bedrock API key](https://docs.aws.amazon.com/bedrock/latest/userguide/api-keys-use.html) · [Model card của Claude Haiku 4.5](https://docs.aws.amazon.com/bedrock/latest/userguide/model-card-anthropic-claude-haiku-4-5.html)

Ví dụ AWS dùng Converse ở `us-east-1` với inference profile `us.anthropic.claude-haiku-4-5-20251001-v1:0`. Khi chọn region khác, cần kiểm tra profile tương ứng, quyền gọi model của tài khoản AWS và phạm vi định tuyến dữ liệu. Profile có thể chuyển request sang region khác trong phạm vi của nó. [Ví dụ Converse của AWS](https://docs.aws.amazon.com/bedrock/latest/userguide/bedrock-runtime_example_bedrock-runtime_Converse_AnthropicClaude_section.html) · [Phạm vi inference profile](https://docs.aws.amazon.com/bedrock/latest/userguide/model-card-anthropic-claude-haiku-4-5.html#programmatic-access)

## Phương án đề xuất

**Chưa cần thêm Bedrock nếu provider hiện tại đã chạy được các use case cần demo.** Nếu nhóm muốn dùng key AWS sẵn có hoặc đánh giá Haiku 4.5, nên bổ sung Bedrock như một lựa chọn cho chat. Mục tiêu là thêm provider theo giao thức và khả năng của model, vì mỗi key chỉ có giá trị trong phạm vi dịch vụ đã cấp nó.

### Cách backend chọn nhánh

Backend đọc `AGENT_PROVIDER` lúc khởi động. Nên dùng biến này làm tín hiệu chọn nhánh vì một tiến trình có thể có sẵn cả Bedrock token lẫn key của provider hiện tại. Cách chọn này cũng hoạt động khi Bedrock dùng IAM role.

| Giá trị `AGENT_PROVIDER` | Cách xử lý |
| --- | --- |
| Bỏ trống hoặc `openai_compatible` | Đi qua `ChatOpenAI` với `AGENT_API_KEY`, `AGENT_ENDPOINT` và `AGENT_MODEL` như hiện tại. File `.env` cũ dùng được ngay. |
| `bedrock` | Đi qua `ChatBedrockConverse`. Bedrock lấy xác thực từ `AWS_BEARER_TOKEN_BEDROCK` hoặc chuỗi xác thực AWS SDK, và lấy cấu hình model từ `AWS_REGION` cùng inference profile trong `AGENT_MODEL`. |
| Giá trị khác | Báo lỗi cấu hình và chỉ ra các giá trị được hỗ trợ. |

Chọn nhánh tại chỗ tạo client để các bước gọi use case, kiểm tra SQL và xử lý citation tiếp tục dùng hợp đồng hiện tại. Khi nhánh Bedrock lỗi xác thực hoặc sai inference profile, trả lỗi theo cấu hình Bedrock để người vận hành sửa đúng chỗ.

### Các điểm cần tích hợp

1. **Tập trung việc chọn chat client ở một chỗ.** Nhánh mặc định giữ cách khởi tạo `ChatOpenAI` và các tùy chọn hiện có. Chỉ khởi tạo connector AWS khi `AGENT_PROVIDER=bedrock`. Bản thử nghiệm có thể dùng Bearer token. Khi triển khai trên AWS, ưu tiên IAM role hoặc thông tin xác thực tạm thời. [LangChain Bedrock](https://docs.langchain.com/oss/python/integrations/chat/bedrock) · [Hướng dẫn xác thực của AWS](https://docs.aws.amazon.com/bedrock/latest/userguide/getting-started-api-keys.html)
2. **Để từng adapter xử lý khác biệt của API.** Luồng nghiệp vụ tiếp tục nhận output đã kiểm tra schema. Adapter xử lý cách yêu cầu structured output, chọn tool, đọc response và lấy token usage. Cần kiểm tra các tùy chọn hiện có như `method='function_calling'`, ép gọi tool theo tên và `include_raw=True` với connector Bedrock trước khi dùng chung chữ ký. Đưa client chính, query rewrite, RAG answerer và UC-02 eval runner về cùng cơ chế. UC-02 mặc định dùng provider chat chung. Các override `UC02_CHAT_MODEL` và `UC02_CHAT_ENDPOINT` cần được kiểm tra theo provider đang chọn. [UC-02 eval runner](../../../evals/uc02/runner.py) · [Khả năng của LangChain Bedrock](https://docs.langchain.com/oss/python/integrations/chat/bedrock#overview)
3. **Kiểm tra cấu hình theo provider khi khởi động.** Dev launcher và worker hiện kiểm tra bộ biến `AGENT_API_KEY`, `AGENT_MODEL`, `AGENT_ENDPOINT`. Với Bedrock, cấu hình hợp lệ cần region, model/profile và cơ chế xác thực AWS tương ứng. Nên xác thực cùng một cách ở các entry point để lỗi báo đúng cấu hình còn thiếu. [Dev launcher](../../../backend/src/analytics_backend/dev.py) · [Worker](../../../backend/src/analytics_backend/worker.py)
4. **Giữ embedding ở provider đang vận hành trong đợt thử.** Khi dùng Bedrock cho chat, yêu cầu cấu hình embedding riêng nếu bật UC-02 để tránh lấy nhầm Bedrock key hoặc endpoint từ chat. Giữ cùng model, endpoint và số chiều cho truy vấn và index worker để tái sử dụng index hiện tại. Nếu sau này đổi sang model embedding của Bedrock, đánh giá số chiều và lập lại chỉ mục theo không gian vector của model mới. [Cấu hình embedding](../../../backend/src/analytics_backend/config.py) · [Nhận diện cấu hình index](../../../backend/src/analytics_backend/retrieval/semantic_layer.py)

Một lựa chọn khác là gateway triển khai OpenAI Chat Completions rồi chuyển request sang Bedrock. Backend có thể tiếp tục dùng `ChatOpenAI` nếu gateway hỗ trợ đúng tool calling, structured output và định dạng phản hồi cần thiết. Cách này phù hợp nếu nhóm đã có gateway dùng chung. Với một backend cần thêm Bedrock, tích hợp Converse trực tiếp ít thêm thành phần triển khai hơn.

## Kiểm chứng khi triển khai

1. Gọi thử Haiku 4.5 qua Converse để xác nhận key, region và inference profile. Sau đó chạy một schema Pydantic thật có ép gọi tool để kiểm tra parse, token usage và ngân sách sửa output.
2. Chạy UC-01 với một câu hỏi có kết quả biết trước, rồi kiểm tra các luồng UC-03 và UC-04 dùng chung client. Với UC-02, kiểm tra query rewrite, `search_knowledge`, citation và trường hợp thiếu dữ liệu phải trả `abstained=true`. Dùng embedding hiện có trong lần kiểm tra này.
3. Chạy lại các luồng tương ứng với `.env` cũ, kể cả khi tiến trình có sẵn Bedrock token. Xác nhận backend vẫn chọn `ChatOpenAI`. Kiểm tra thêm trường hợp chọn `bedrock` nhưng cấu hình sai để xác nhận backend báo đúng lỗi. So sánh tỷ lệ đúng schema, kết quả SQL, citation, độ trễ và token usage trước khi chọn provider dùng cho demo.

Đây là đề xuất dựa trên source hiện tại và tài liệu AWS, LangChain. Tích hợp và kiểm thử với tài khoản AWS của dự án vẫn là bước triển khai sau.
