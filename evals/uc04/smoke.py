"""Two small real planner calls. This is not an end-to-end EX benchmark."""
import json
from pathlib import Path
from analytics_backend.config import Settings, ROOT
from analytics_backend.memories.model import MemoryModel
from analytics_backend.memories.analysis_state import TurnPlan, merge_intent
from analytics_backend.memories.compaction import tokens


def main():
    model = MemoryModel(Settings.read())
    model.model.max_tokens = 200
    model.output_repairs = 2  # No repair calls: keep the smoke test strictly bounded.
    original = model._call
    calls = 0
    def limited(schema, data):
        nonlocal calls
        # Leave margin for the compact system message and structured tool schema.
        estimate = tokens(data) + tokens(schema.model_json_schema()) + 250
        if calls >= 2 or estimate > 3000:
            raise ValueError('SMOKE_TOKEN_BUDGET_EXCEEDED')
        calls += 1
        return original(schema, data)
    model._call = limited
    previous = {}
    results = []
    for question, expected in [('Đếm tổng số đơn hàng trong năm 2025.', '2025-01-01'),
                               ('Còn năm 2026 thì sao?', '2026-01-01')]:
        try:
            plan = TurnPlan.model_validate(model.plan_turn(question,
                {'analysis_state': previous, 'preferences': {}, 'summary': None, 'recent_turns': []},
                'orders(order_id text PRIMARY KEY, order_purchase_timestamp timestamp, order_status text)'))
            intent = merge_intent(previous, plan.changes, fresh=plan.kind == 'new')
            passed = intent.time_range.start == expected and intent.metric is not None
            if previous:
                passed = passed and plan.kind == 'followup' and intent.metric == previous['metric']
            previous = intent.model_dump()
            results.append({'passed': passed, 'kind': plan.kind, 'intent': previous})
        except Exception as exc:
            # HTTP/provider exceptions can include headers or payloads; never print them.
            results.append({'passed': False, 'error_type': type(exc).__name__})
            break
    report = {'scope': 'planner_only_not_EX', 'model': Settings.read().get('AGENT_MODEL'),
              'calls': calls, 'tokens': model.tokens, 'results': results}
    path = ROOT / '_local/artifacts/uc04/planner-smoke.json'
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps(report, ensure_ascii=True), flush=True)


if __name__ == '__main__':
    main()
