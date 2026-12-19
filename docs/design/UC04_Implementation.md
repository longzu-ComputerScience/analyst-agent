# UC04 — Kết quả triển khai và phần cần review

**Nghiệm thu cuối ngày 06/11/2026: đạt 39/39 lượt trong một lần full trên bản đã sửa.** Core 27/27, EX 20/20 = 100%; compaction 8/8; hỏi làm rõ/resume 4/4. Hồi quy nguồn hiện tại 214/214 test Python qua. Dữ liệu nghiệp vụ không được sửa/nạp lại để eval; kiểm tra quyền chỉ đọc trên 15 bảng và 37/37 gold SQL/kết quả giữ nguyên.

[Review và bằng chứng cuối](../../evals/uc04/results/final-review-20261106.md), [JSON nghiệm thu](../../evals/uc04/results/acceptance-final-20261106.json), [so sánh trước/sau](../../evals/uc04/results/final-state-20261106/comparison.json). Câu hỏi/gold SQL/rubric ở `evals/uc04/question/`. Các đợt kiểm chứng bên dưới là ghi chú lịch sử theo phiên bản; file kết quả cũ đã dọn theo yêu cầu, chỉ giữ bằng chứng cuối.

Thiết kế gốc: [UC04_Design.md](UC04_Design.md). Chi tiết sửa: catalog/structured output (báo cáo cũ đã dọn), ghép bộ lọc (báo cáo cũ đã dọn).

## Đã triển khai

- Prompt đã tách theo UC: `memories/prompts.py` chứa planner, compaction, kiểm tra nội dung và quy tắc cá nhân hóa UC04; `memories/model.py` là adapter gọi chúng. `text_to_sql/prompts.py` và `model.py` giữ UC01. `llm/client.py` dùng chung phần gọi provider, schema/repair và thống kê usage. Worker dùng `agents/model.py:AnalyticsModel` để ghép hai adapter trên một provider/bộ đếm token/ngân sách repair. API kiểm tra bộ nhớ và smoke UC04 dùng `MemoryModel` trực tiếp, không qua UC01.
- Theo yêu cầu bổ sung, prompt UC04 và mô tả field riêng UC04 dùng tiếng Anh; goal/conclusions/open_questions, câu hỏi làm rõ và giá trị sở thích tự do được yêu cầu viết tiếng Việt. Evidence/equivalent_value giữ nguyên trích dẫn, không dịch; keys/enums/ID giữ contract. Lời văn mặc định tiếng Việt, vẫn tôn trọng lựa chọn vi/en rõ ràng đã được hỗ trợ. Đây là thay đổi prompt UC04, không triển khai nghiệp vụ UC03/UC07.

- `memories/analysis_state.py`: state phân tích, kế hoạch lượt hỏi có schema, thao tác giữ/đặt/thêm/xóa; câu độc lập tạo state mới. Loại giá trị và xóa bộ lọc là hai thao tác khác nhau.
- Graph UC01 nhận context của phiên; phân loại lượt mới/nối tiếp/ghi nhớ/hỗ trợ/làm rõ; intent đã ghép được chuyển cho luồng sinh và kiểm tra SQL hiện có. Không áp lại miền mặc định sau khi người dùng xóa bộ lọc ở lượt nối tiếp.
- Worker nạp checkpoint đã công bố, kiểm tra principal hiện hành, lưu snapshot đã lọc literal SQL, và công bố state cùng giao dịch lưu kết quả/hoàn tất run. Lỗi hoặc chờ làm rõ không thay state phiên. Mỗi run vẫn có ngân sách thử SQL riêng.
- PostgreSQL `session_memory` lưu con trỏ checkpoint, principal snapshot, summary và watermark. Chọn bảng mở rộng riêng thay vì thêm cột trực tiếp vào `sessions` để giữ schema nền tương thích. `agent_checkpoints` giữ bảng do thư viện LangGraph quản lý, tách khỏi public schema của bộ ingestion.
- Compaction có ngưỡng 6 lượt chưa nén hoặc 60% ngân sách đầu vào; đủ 4 mục, backend sao chép state, watermark tăng đơn điệu, chỉ giữ tối đa 2 lượt gần nhất sau nén. Có fallback khi summary sai; state đã chốt luôn là nguồn chính xác. Ước tính token gồm system/skill/schema; dùng cl100k hoặc số byte bảo thủ nếu tokenizer không khả dụng.
- Tool `save_user_preference`: nhận sáu khóa chuẩn hoặc sở thích cách trả lời `presentation.*`, cùng phạm vi và bằng chứng do AI suy luận từ tin nhắn hiện tại; danh tính lấy từ worker. Retry theo run/khóa trong cùng giao dịch upsert và idempotency. TTL 90 ngày, chỉnh sửa bằng version. Phiên mới nạp mặc định trong quyền hiện hành.
- API thật `GET /memories`, `PATCH /memories/{id}`, `DELETE /memories/{id}`, tương thích MemoryDialog. Khác tài khoản trả 404; version cũ 409; giá trị sai 422. Hiển thị triệu đồng đổi phần diễn đạt, giữ dữ liệu kết quả gốc; fallback lời văn cũng giữ đơn vị.
- MemoryDialog hiển thị nhãn và phạm vi bằng tiếng Việt, ví dụ **Đơn vị hiển thị tiền — Triệu đồng**, và dùng danh sách lựa chọn khi sửa các khóa được hỗ trợ. DB vẫn lưu mã có cấu trúc `display_unit= million_vnd` theo `user_id`; không cần dùng model để sinh câu mô tả cho mỗi lần mở danh sách.
- Migration cho DB đã có dữ liệu, đường bootstrap/upgrade ingestion và lệnh khởi tạo checkpointer. Migration UC04 đã áp dụng vào DB cục bộ; không sửa bảng dữ liệu nghiệp vụ.
- Bộ 5 hội thoại/27 lượt, gold SQL, runner API–worker–PostgreSQL, báo cáo EX và smoke planner tiết kiệm token.

## Kiểm chứng thực tế

**Sau tách module và dịch prompt UC04 ngày 06/11:** 87 test liên quan qua (unit/provider giả, cơ chế UC04, reporting, 20 PostgreSQL UC04); thêm ca wire UC01 qua HTTP model giả/DB thử cũng qua. Ca wire dùng mật khẩu tạm cho role test do fixture tạo vì môi trường Docker yêu cầu xác thực; không sửa logic UC01 hoặc role thật. Smoke UC04 import đúng module, không thực thi main/gọi provider. Không chạy full eval/model thật; người dùng demo trước rồi mới chốt eval.

Ước tính tokenizer `cl100k_base` cho năm đoạn prompt UC04 không chồng lặp: **2.742 → 1.145 token (-58,2%)**. Đo riêng văn bản prompt, không gồm câu hỏi, lịch sử, schema/tools hoặc lớp bọc provider; không phải usage/hóa đơn của model đang chọn. Lưu bằng chứng kích thước prompt (báo cáo cũ đã dọn). Nội dung prompt đổi ngôn ngữ cần được demo với model thật; test giả kiểm tra luồng, schema và chỉ dẫn ngôn ngữ, không chứng minh mọi đầu ra model đều bằng tiếng Việt.

- **126 test Python qua**, gồm backend/SQL tools/schema ingestion/PostgreSQL UC04/API/launcher Windows.
- Frontend `npm run typecheck`: qua; **159 test trên 14 file qua**.
- PostgreSQL: khôi phục state từ worker mới, không công bố khi lỗi, rollback checkpoint cùng con trỏ, ghi nhớ và API, retry không ghi đè chỉnh sửa mới, hết hạn/cách ly, nén theo lượt/token, fallback summary, graph thật hỏi làm rõ rồi resume đúng run: qua. Model trong các ca cơ chế là model giả, không gọi provider.
- Smoke 9router thật: **2/2 lượt đạt**, lượt sau giữ chỉ số và đổi từ năm 2025 sang 2026. Tổng provider báo **1.986 token** (1.751 input, 235 output); không chạy lại smoke. Báo cáo smoke cũ đã được dọn theo yêu cầu; bộ nghiệm thu cuối được giữ riêng.
- Đã materialize **26 gold SQL** trên snapshot nhãn `local-20261105`, không có gold rỗng/aggregate toàn null hoặc 0 trong lần kiểm tra này. Không gọi model trong bước tạo gold.
- Eval đầy đủ: **5 hội thoại, 27/27 lượt đạt; EX = 20/20 lượt nối tiếp SQL = 100%**, vượt ngưỡng 80%. Lượt đầu của phân tích mới (kể cả đổi chủ đề trong cùng phiên) không thuộc mẫu số.
- Model thật kiểm chứng mở lại phiên, kế thừa state, thay kỳ, phân nhóm, thêm/loại/xóa bộ lọc, đổi chủ đề và sở thích ở phiên mới.
- Ca 8 câu ngắn: **8/8 đạt**. Lượt 1–6 chưa nén; **lượt 7 nén đúng một lần**, nén 4 lượt cũ và giữ 2 lượt gần nhất; đủ bốn mục và state bằng snapshot trước nén. Lượt 8 không nén lại, kết quả SQL đúng.
- Ca làm rõ model thật: **4/4 đạt**, chưa thực thi SQL ở lượt mơ hồ, state không đổi; câu trả lời tiếp tục **cùng run_id** và kết quả khớp gold.
- Eval dùng `--economy`: planner, SQL và summary vẫn gọi model thật; lời văn kết quả dùng renderer xác định để bỏ lời gọi model diễn đạt không cần thiết. Không lấy gold làm context agent.

## Các lỗi đã sửa trong vòng eval thật

### Cập nhật luồng ghi nhớ ngày 06/11/2026

Luồng ban đầu có model đề xuất sở thích nhưng backend dùng regex để xét lại ý định, gây từ chối các cách nói hợp lệ. Đã bỏ toàn bộ regex/từ khóa quyết định ghi nhớ trong `memories/tools.py`.

Model hiện suy luận phạm vi cho từng sở thích: `persistent` mới lưu; `turn` chỉ áp dụng hiện tại; `uncertain` hỏi làm rõ; `none` không lưu. Câu ngắn như “nhớ”, “sau này luôn” được hiểu theo ngữ cảnh. Backend chỉ kiểm tra xuất xứ từ tin nhắn user, key/value, danh tính, quyền và tính nhất quán giao dịch. Không thêm lời gọi model riêng cho việc xét duyệt: dùng quyết định có cấu trúc từ planner hiện có.

Test cục bộ bổ sung kiểm tra câu không có từ khóa cũ vẫn được lưu khi model quyết định persistent, không gọi writer với scope khác, và ý định được xử lý theo từng sở thích trong câu hỗn hợp. Các số EX phía trên vẫn là bằng chứng ngày 05/11, không phải chạy lại toàn bộ EX sau thay đổi này.

Sau khi người dùng cho phép, đã kiểm tra riêng bằng model thật `cx/gpt-5.6-terra`: **7/7 ca đạt, 7 lời gọi, 9.923 token** (9.160 input, 763 output), dưới ngân sách 16.000. Bốn câu “Nhớ”, “Luôn nhớ”, “Sau này luôn”, “Sau này luôn thực hiện như vậy” được hiểu là persistent khi lượt trước đang dùng triệu đồng; câu chỉ áp dụng lần này có scope turn, phủ định có scope none, thiếu ngữ cảnh thì hỏi rõ. Không chạy SQL hay ghi bộ nhớ thật. Báo cáo: preference-semantic-20261106.json (báo cáo cũ đã dọn). Đây là kiểm tra ý định trên các ca cụ thể, không bảo đảm mọi cách diễn đạt/model đều đúng.

### Chống trùng và hỏi xác nhận cập nhật — 06/11/2026

Đợt đầu bổ sung trên ba khóa sở thích phân tích, sau đó mở rộng cho giọng văn/độ dài/ngôn ngữ và sở thích cách trả lời:

- Cùng key/value còn hiệu lực trả `unchanged`, không thêm dòng, không tăng version hoặc gia hạn TTL. Lưu cùng giá trị qua form UI cũng là no-op sau khi kiểm tra version.
- Khác giá trị trả `confirmation_required`; run chờ interaction `memory_confirmation`, UI có nút **Cập nhật / Giữ nguyên**. Chưa trả lời thì giữ bản cũ; nút gửi quyết định có cấu trúc, không gọi thêm model để phân loại có/không.
- Kế hoạch gốc và snapshot ID/version được lưu theo run. Reload/worker mới tiếp tục đúng run. Nếu bản ghi bị sửa/xóa trong lúc chờ và vẫn khác đề xuất thì hỏi lại với interaction mới, tránh ghi đè từ xác nhận cũ.
- Giữ nguyên/hủy không ghi đè mục đang chờ. Các kết quả saved/unchanged/kept có idempotency theo thao tác để retry không tác động các sửa đổi mới hơn.
- Câu vừa lưu vừa phân tích chờ quyết định trước SQL, rồi tiếp tục phần phân tích gốc. Không triển khai UC07.

Kiểm tra PostgreSQL thật dùng model giả để không tốn token, gồm không ghi trùng, xung đột giá trị, cạnh tranh hai phiên, bản ghi hết hạn, đổi/xóa trong lúc chờ, quyền sở hữu, interaction cũ, từ chối/hủy, reload và phân tích nối tiếp. Test UI kiểm tra cả hai nút gửi đúng quyết định và làm mới dữ liệu. Đây là kiểm chứng phần cơ chế mới; các số EX/model thật phía trên giữ nguyên ngày đo, không phải chạy lại toàn bộ eval sau thay đổi.

Kết quả hồi quy của thay đổi xác nhận: **153 test Python qua**, **161 test frontend qua** trên 15 file, typecheck qua. Không gọi API model trong đợt này, không thay dữ liệu/bộ nhớ của tài khoản thật; DB tích hợp dùng fixture riêng.

### Giọng văn, độ dài và sở thích cách trả lời — 06/11/2026

Đã mở rộng cùng luồng UC04, không tạo một cơ chế ghi nhớ khác:

- Khóa chuẩn mới: `response_tone=friendly|formal|neutral`, `response_length=concise|balanced|detailed`, `response_language=vi|en`.
- Sở thích trình bày khác lưu ở `presentation.<topic>` bằng câu tự nhiên, tối đa 300 ký tự/mục, 12 mục còn hiệu lực/tài khoản. Ví dụ xưng hô, giải thích thuật ngữ, kèm ví dụ ngắn, gạch đầu dòng. Giữ contract chuỗi JSONB, không cần migration DB mới.
- AI quyết định scope và chuẩn hóa theo ngữ nghĩa; cùng chủ đề tái sử dụng key. Cùng ý nghĩa khác câu chữ dùng `equivalent_value` trích giá trị cũ. Backend chỉ trả unchanged nếu trích dẫn đó còn khớp giá trị hiện hành; khác/stale thì hỏi xác nhận. Không có lời gọi model hay embeddings riêng cho chống trùng.
- Planner trả thêm `presentation` cho yêu cầu chỉ áp dụng một lượt. Backend ghép profile mới từng lượt, ưu tiên override hiện tại; lưu/giữ nguyên dùng đúng giá trị thực tế, không dùng đề xuất đã từ chối.
- Profile đưa vào dữ liệu đầu vào bước viết lời văn phân tích, không nối vào system prompt. Giữ kiểm tra tham chiếu số liệu; model tự viết số không được cung cấp thì fallback. Sở thích trình bày không tham gia sinh SQL hoặc thay quyền.
- Câu hỗ trợ có profile được diễn đạt lại từ câu trả lời nền. Thất bại dùng câu nền. Thông báo lưu/lỗi/xác nhận giữ mẫu cố định. `--economy` cố ý bỏ qua cá nhân hóa lời văn qua model.
- MemoryDialog hiển thị tên/giá trị dễ đọc cho khóa mới; mục tự do hiện đầy đủ câu mô tả và sửa bằng textarea tối đa 300 ký tự.

**Kiểm chứng bản mở rộng:** 159 test Python qua (backend, SQL tools, ingestion, PostgreSQL UC04/API); 163 test frontend trên 16 file qua; typecheck và kiểm tra whitespace qua. Test mới bao gồm lưu nhiều sở thích, nạp qua phiên mới/worker mới, override một lượt rồi trở về mặc định, xác nhận thay giọng văn, không rò tài khoản, semantic duplicate với trích dẫn cũ/stale, giới hạn số mục, sửa API văn bản dài và chặn email. Kiểm tra lời văn giữ số liệu dùng model giả; không gọi provider và không dùng thêm token API trong đợt này.

**Cần tự review với model demo:** chất lượng giọng văn/độ dài, nhận chủ đề và ý nghĩa tương đương của sở thích tự do. AI vẫn có thể chọn sai chủ đề hoặc diễn đạt chưa đúng ý; cơ chế backend không chứng minh mọi câu tự nhiên đều được hiểu đúng. Bộ EX ngày 05/11 và 7 ca đơn vị tiền ngày 06/11 ở trên là bằng chứng lịch sử, chưa phải eval live cho prompt/schema mở rộng này. Các câu thử và tài khoản cụ thể đã có trong [UC4_DEMO.md](../guide/UC4_DEMO.md).

### Kiểm tra nội dung bộ nhớ và chuẩn bị báo cáo — sau đối chiếu đặc tả 06/11

Đã khắc phục đường ghi tự do chỉ kiểm tra email/điện thoại và độ dài:

- `memories/safety.py` kiểm tra các dạng rõ ràng: ngày/số định danh, thông tin liên hệ, tên/ngày sinh, bí mật, SQL và số liệu kinh doanh. Luật này chỉ kiểm tra nội dung, không quyết định ý định ghi nhớ.
- Nội dung tự do thay đổi phải qua classifier `MemoryReview`: chỉ `presentation_only` được chấp nhận. Các loại personal_data/query_result/secret/policy_override/other/uncertain đều chưa lưu. Output chỉ là loại, không lặp lại nội dung. Tối đa một request mỗi lần kiểm tra, 250 output token, không tự sửa output.
- API sửa kiểm tra quyền sở hữu/version trước gọi model; kiểm tra ngoài khóa DB, rồi khóa và kiểm tra lại version trước cập nhật. Sai nội dung trả 422, không kiểm tra được trả 503, mục cũ/version/TTL giữ nguyên. Enum và thao tác UI giữ nguyên giá trị không cần classifier.
- Worker kiểm tra nội dung trước khi giữ khóa job/run/actor, để heartbeat và hủy vẫn chạy được. Kết quả kiểm tra gắn với đúng giá trị chuẩn hóa; tầng ghi từ chối nếu thiếu hoặc không khớp. Backend vẫn kiểm tra scope, evidence, người dùng, lease/cancel và version khi ghi. Chat báo chưa lưu khi từ chối/lỗi, không xác nhận thành công giả.
- Bộ nhớ cũ không bị tự xóa hoặc sửa. Mục vi phạm kiểm tra cục bộ bị bỏ qua khi dựng mặc định. Model phân loại vẫn có thể sai, cần demo/live eval; đây không phải bằng chứng phát hiện tuyệt đối mọi PII.

Test riêng phần UC04 dùng model giả và DB fixture: chặn tên/ngày sinh/SQL/kết quả; từ chối nội dung cá nhân không có số qua classifier; lỗi/thiếu classifier không ghi; UI không được giả verdict; bảo toàn version/TTL; đổi phiên bản trong lúc chờ kiểm tra thì trả 409; graph thật không lưu đề xuất bị từ chối; mục cũ không hợp lệ không được dùng lại qua nhánh chống trùng/giữ nguyên. **83 test liên quan qua** (63 unit/provider giả/báo cáo, 20 PostgreSQL UC04). Không chạy full suite các UC, không gọi provider hoặc sửa dữ liệu tài khoản thật.

Đã chuẩn bị `evals/uc04/case_metadata.json` và công cụ offline `reporting.py`: EX theo độ khó với rubric cố định, token/độ trễ trung bình, chi phí ước tính chỉ khi có bảng giá/usage, so sánh trước–sau có kiểm tra đủ hai lần full cùng tập dữ liệu. Runner sẽ ghi fingerprint và ID mỗi lần chạy. Không thêm ID giả vào lịch sử; không xem ghép báo cáo/chạy một phần là hai lần full.

**Đang chờ:** người dùng demo bản mới; sau đó chốt baseline/candidate và cho chạy full eval. Đợt này không chạy full, không chạy smoke/provider thật. Chưa tối ưu prompt cache chủ động; không suy đoán cache có/không ở provider/9router. Caching để giai đoạn sau.

### Các sửa lỗi trong đợt đo 05/11 (chi tiết)

1. Chuẩn hóa chiều đơn lẻ như `value="region"` thành `value=["region"]`; tương tự khóa xóa bộ lọc. Không phải gọi lại model chỉ để sửa hình thức.
2. Làm rõ output summarizer chỉ có ba trường do model tạo; backend tự gắn `analysis_state`. Tránh model trả thêm state và rơi vào fallback schema.
3. Sửa gold loại Lazada dùng mã dimension **CH002**, xác minh từ DB là **Lazada Việt Kết**. Gold cũ so với tên `Lazada` không loại dữ liệu thực tế.
4. Sửa evaluator dùng metadata thứ tự SELECT, không dùng thứ tự khóa trong JSONB. Lỗi này trước đó chấm nhầm các bảng GMV/trạng thái dù SQL đúng. Chấm lại SQL đã lưu bằng kết nối read-only, không gọi thêm model.
5. Rút gọn biểu diễn schema trong prompt UC04; validator vẫn dùng metadata đầy đủ. Có thống kê ngưỡng/số lượt/token trước–sau compaction.

Báo cáo gốc được giữ nguyên, không xóa các lần sai. Kết quả cuối gộp lần chạy đầy đủ, lần chấm lại do lỗi evaluator, và lần chạy lại toàn hội thoại UC04-02 sau sửa normalization; không chỉ chọn vài lượt đúng rời rạc. Có SHA256 từng báo cáo nguồn trong kết quả nghiệm thu.

Tổng usage provider của vòng eval mở rộng (kể cả chạy dò lỗi và chạy lại) là **570.654 token**. Bộ nghiệm thu đầy đủ tốn nhiều hơn smoke do schema/quy tắc SQL dù câu chat ngắn. Không suy ra số tiền vì chưa cấu hình bảng giá/cache của 9router. Đã dừng gọi model sau khi các gate đạt.

## Giới hạn và phần review tiếp theo

1. **Kết quả là trên một model và snapshot được kiểm chứng**, không bảo đảm mọi cách diễn đạt đều đạt 100%. Core cần tối thiểu 80%; số đo cuối hiện là 100%.
2. **UC07 ngoài phạm vi nghiệm thu riêng này.** Khi nhóm ghép use case khác mới kiểm thử duyệt/phương án thay thế. Không cần viết UC07 để công nhận các gate UC04 đã đo.
3. **Snapshot run khác native graph resume.** Dùng LangGraph PostgreSQL saver cho snapshot an toàn; chưa truyền checkpointer vào `graph.compile()`. Resume dùng state ứng dụng và dựng lại graph. Mở lại phiên và làm rõ cùng run đã kiểm chứng; khôi phục program counter cho luồng khác là việc tích hợp sau.
4. **Ca compaction ngắn kiểm tra cơ chế, không chứng minh tiết kiệm token.** Estimate ở lượt 7 là 7.770 trước và 7.862 sau: summary có schema/state nên có thể dài hơn vài câu ngắn. Chat dài cần thêm benchmark hiệu năng riêng. Kết luận summary đã được đối chiếu thủ công với lịch sử và các run_id trong ca thực; state được so sánh tự động.
5. **Chưa có demo thao tác trình duyệt bằng tay.** Typecheck, 163 frontend test và luồng API thật đã qua. Trước buổi trình bày nên mở app thao tác xem/sửa/xóa và mở lại chat.
6. **Retention checkpoint chưa có job dọn định kỳ.** Phiên archived bị chặn truy cập bởi backend. Đây là công việc vận hành sau; không tự xóa checkpoint còn được phiên tham chiếu.
7. Comparator đã khắc phục JSONB đổi thứ tự khóa. Vẫn yêu cầu thứ tự SELECT tương ứng gold; chưa tự hoán vị cột theo ngữ nghĩa.

## Chạy môi trường

Sau khi cài dependencies backend, dùng tài khoản migration để khởi tạo một lần hoặc khi nâng cấp thư viện checkpoint:

```powershell
python -m analytics_backend.database.setup_memory
```

API/worker tiếp tục chạy bằng `app_runtime`, không nâng quyền runtime để tạo schema. Thư viện mới: `langgraph-checkpoint-postgres` và `psycopg-pool`. Không cần chạy migration lại ở DB cục bộ vừa được kiểm chứng. Các DB mới hoặc môi trường khác vẫn cần bước setup này, kể cả khi ingestion đã tạo `session_memory`.

Xem [hướng dẫn eval](../../evals/uc04/README.md) để thử ít token hoặc chấm đầy đủ.
