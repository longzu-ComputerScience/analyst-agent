"""Bounded semantic memory-intent eval; never executes SQL or writes preferences."""
import json
from datetime import datetime
from zoneinfo import ZoneInfo
from analytics_backend.config import Settings, ROOT
from analytics_backend.memories.model import MemoryModel
from analytics_backend.memories.analysis_state import TurnPlan
from analytics_backend.memories.compaction import tokens
from analytics_backend.memories.tools import preference_write_decision


def main():
    model = MemoryModel(Settings.read())
    model.model.max_tokens = 250
    model.output_repairs = 2  # One request per case, no automatic repair calls.
    original = model._call
    calls = 0
    def limited(schema, data):
        nonlocal calls
        estimate = tokens(data) + tokens(schema.model_json_schema()) + 300
        if calls >= 7 or model.tokens['total_tokens'] + estimate + 250 > 16000:
            raise ValueError('PREFERENCE_SMOKE_BUDGET_EXCEEDED')
        calls += 1
        return original(schema, data)
    model._call = limited
    context = {'analysis_state': {'metric': 'gmv', 'dimensions': [], 'filters': {},
                   'time_range': {'start': '2025-01-01', 'end': '2026-01-01'}},
               'preferences': {'display_unit': 'vnd'}, 'summary': None,
               'recent_turns': [{'run_id': 'example', 'question': 'Lần này hiển thị GMV theo triệu đồng.',
                                 'answer': 'Đã hiển thị GMV theo triệu đồng cho lượt này.'}]}
    cases = [('Nhớ.', 'persistent'), ('Luôn nhớ.', 'persistent'), ('Sau này luôn.', 'persistent'),
             ('Sau này luôn thực hiện như vậy.', 'persistent'),
             ('Nhớ lần này hiển thị triệu đồng thôi.', 'turn'),
             ('Đừng ghi nhớ đơn vị triệu đồng.', 'none'), ('Luôn như vậy.', 'uncertain')]
    records = []
    for question, expected in cases:
        current = context if expected != 'uncertain' else {'analysis_state': {}, 'preferences': {}, 'summary': None, 'recent_turns': []}
        try:
            plan = TurnPlan.model_validate(model.plan_turn(question, current,
                'orders(order_id text, order_purchase_timestamp timestamp); order_items(order_id text, price bigint)'))
            persistent = [p for p in plan.preferences if p.scope == 'persistent']
            if expected == 'persistent':
                passed = (len(persistent) == 1 and persistent[0].key == 'display_unit'
                          and persistent[0].value == 'million_vnd'
                          and preference_write_decision(persistent[0], question) is None)
            elif expected == 'uncertain':
                passed = not persistent and bool(plan.clarification_question or plan.kind == 'clarification')
            elif expected == 'turn':
                passed = not persistent and (plan.display_unit == 'million_vnd' or any(p.scope == 'turn' and p.value == 'million_vnd' for p in plan.preferences))
            else:
                passed = not persistent
            record = {'question': question, 'expected': expected, 'passed': passed, 'plan': plan.model_dump()}
        except Exception as exc:
            record = {'question': question, 'expected': expected, 'passed': False, 'error_type': type(exc).__name__}
        records.append(record)
        print(json.dumps({'case': len(records), 'passed': record['passed']}, ensure_ascii=True), flush=True)
        if record.get('error_type'):
            break
    report = {'scope': 'semantic_preference_intent_only', 'model': Settings.read().get('AGENT_MODEL'),
              'date': datetime.now(ZoneInfo('Asia/Saigon')).isoformat(),
              'context_description': 'Cases 1-6: previous turn displayed GMV in million_vnd for that turn, existing default vnd. Case 7: no prior context or preferences.',
              'model_calls': calls, 'tokens': model.tokens, 'cases': records,
              'passed': sum(r['passed'] for r in records), 'expected_cases': len(cases),
              'sql_calls': 0, 'preference_writes': 0, 'budget_total_tokens': 16000}
    path = ROOT / '_local/artifacts/uc04/preference-semantic-smoke.json'
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps({k: report[k] for k in ('passed', 'expected_cases', 'model_calls', 'tokens')}, ensure_ascii=True))


if __name__ == '__main__':
    main()
