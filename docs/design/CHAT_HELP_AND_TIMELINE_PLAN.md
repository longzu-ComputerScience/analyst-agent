# Chat help và timeline — implementation plan

> Use superpowers:executing-plans. Spec: CHAT_HELP_AND_TIMELINE.md.

Goal: chào hỏi/hỗ trợ app không bị coi là thiếu dữ liệu; chat liên tục, thanh điều hướng lượt.
Constraints: giữ schema DB; giữ SQLAnswer thật; không general chat, memory UC4 hoặc MCP.

1. Tests router và contract hỗ trợ: xem fail, thêm RequestRoute/AssistantMessage,
   route_request structured output và reply templates, graph routing. Giữ fail closed và budgets.
2. Tests worker persistence: hỗ trợ không tạo result rows, hydrate/reload và scope checks;
   worker/serializer hiểu union và dùng snapshots/messages hiện có. Chạy tests.
3. Tests timeline data model: ordering, stale snapshots/live run, clarification/fallback,
   không lặp đáp án. Implement frontend helper và AssistantMessage renderer.
4. Thay ChatPage bằng message timeline, composer dưới cùng, navigator hover/focus/click,
   nút về cuối, giữ session actions/idempotency. Unit/UI tests và xem browser.
5. Cập nhật mock/docs; Python, frontend typecheck/tests/build; review độc lập và sửa lỗi.

Progress: yêu cầu và phạm vi được chốt trong cuộc trò chuyện; chưa sửa product code lúc tạo plan.

Implementation ledger:
- Tasks 1–2: route/support contract and graph implemented; original SQL branch retained.
  77 unit/regression tests and 14 isolated PostgreSQL integration tests passed.
- Task 3: timeline tests cover clarification, stale session/live result, fallback and deduplication.
- Task 4: continuous chat, fixed composer, turn ticks/previews, keyboard navigation and return-to-latest implemented.
- Task 5: docs/mock updated; frontend 152 tests, typecheck and build passed before final UI checks.
- Ruling: preserve existing checkout and preexisting edits; no commits requested. No DB schema changes.

Final verification:
- Independent review: two P2 findings in clarification refresh and stale live snapshot precedence.
- Fixed clarification refresh: clarification-refresh.test.ts observed RED then GREEN;
  session is refreshed after input submit and input.required.
- Fixed stale snapshot precedence: chat-timeline.test.ts observed RED then GREEN;
  completed session state wins for both timeline and current run controls.
- Final suite: Python 92 passed (including 14 disposable PostgreSQL integration tests);
  frontend 154 passed; TypeScript and production build passed; git diff --check clean.
- Browser demo: capability/help and analytics in one session, full history, tick navigation,
  focus preview and return-to-latest verified visually. Real provider was not called.
- Original data/sql and migration files unchanged. Existing checkout kept to preserve user edits;
  changes are uncommitted and must be reviewed together with preexisting work.

Follow-up: user approved LLM-written query answers, gradual character display, and smaller turn ticks.
- Added compose_answer after successful query formatting. Provider sees labels, value/unit hints,
  and placeholders; raw result cells are bound locally, not sent to this model step.
- Invalid references/numeric literals/provider failures fall back to the checked SQL formatter.
- Frontend progressively reveals only fresh answers, with stable keys across live/session snapshots;
  reduced-motion and historical messages display immediately. This is checked-text animation, not raw token SSE.
- Independent review: no confirmed important defects. Limitation retained: reference checks establish
  value origin, not the semantic correctness of all model prose; table/SQL remain available for verification.
- Synthetic configured-model smoke test succeeded; caught and fixed duplicate units and scope punctuation.
  No business database values or schema sent in this smoke test.

Presentation follow-up:
- SQL pretty printing occurs only in API run_view, preserving stored/executed signed SQL.
  Parse/pretty/parse equality and SQL literals checked, including legacy parse fallback.
- Table/chart/actions wait for text completion; historical and reduced-motion views stay immediate.
- Tick rows are 14px on mouse devices (24px touch); hover/focus widths are 30/22/15px by proximity.
- Browser checked typing=true/table=false at 110 and 117 characters, then typing=false/table=true.
  Neighbor widths observed as 22/30/22px with 14px spacing.
- Verification: Python 111 passed; frontend 158 passed; typecheck/build passed; diff check clean.
