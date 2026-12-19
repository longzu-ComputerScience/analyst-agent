import argparse
import json
from datetime import date
from pathlib import Path
from statistics import mean, median
from time import perf_counter

from pydantic import ValidationError

from analytics_backend.agents.business_report.html import render_html
from analytics_backend.agents.business_report.periods import normalize
from analytics_backend.agents.business_report.policy import REGIONS
from analytics_backend.agents.business_report.report import build_report
from analytics_db_tools.contracts import PrincipalContext, ToolError

from .offline import fixture_query, options
from .scoring import recall_at_5, score_report

ROOT = Path(__file__).resolve().parent
VERSION = 'uc11-v1'
RUN_ID = '00000000-0000-4000-8000-000000000001'


def load_cases(name):
    return [json.loads(line) for line in (ROOT / 'question' / f'{name}.jsonl').read_text(encoding='utf-8').splitlines()]


def principal(case):
    return PrincipalContext(actor_id='eval-uc11', role=case['role'], scopes=['data:read', 'business:read'],
        assigned_region=REGIONS.get(case['scope']) if case['role'] == 'regional_manager' else None)


def offline(case):
    inputs = options(case)
    _, _, periods = normalize(inputs.period)
    query, retrieve = fixture_query(case, periods)

    def run(model=None, inputs=inputs):
        return build_report(RUN_ID, principal(case), inputs, case['id'], query, retrieve, model=model)

    result = run()
    # The replay simulates the same adapter output. Independent fixture gold is stored separately.
    replayed = {k.name: [k.value, k.prev, k.yoy, k.delta_pct] for k in run().kpis}
    checks = score_report(result, replayed, case)
    checks['html'] = render_html(result).count('<svg ') == len(result.charts)
    if result.events:
        checks['html_escape'] = '&lt;b&gt;' in render_html(result) and '<b>' not in render_html(result)
    if case['id'] == 'partial':
        checks['coverage'] = all(w is not None and
            (date.fromisoformat(w.query_end_date) - date.fromisoformat(w.start_date)).days == case['days']
            for w in result.windows.values())
    if case['id'] == 'regional':
        checks['scope_denied'] = rejected(lambda: run(inputs=inputs.model_copy(update={'requested_scope': 'south'})),
                                          'PERMISSION_DENIED')
        wrong_scope = {**case, 'scope': 'south'}
        checks['wrong_scope_same_replay'] = not score_report(result, replayed, wrong_scope)['scope']
        wrong_numbers = {**case, 'gold': {**case['gold'], 'gmv': [1, 2, 3, 4]}}
        checks['wrong_gold_same_replay'] = not score_report(result, replayed, wrong_numbers)['gold']
    if case['id'] == 'promotion':
        responses = iter([
            {'metrics': [], 'events': []},
            {'metrics': ['gmv'], 'events': ['FAKE']},
            {'metrics': ['gmv'], 'events': ['EV002']},
        ])
        checks['repairs'] = run(lambda _: next(responses)).output_repairs == 2
        attempts = []
        def invalid(payload):
            attempts.append(payload)
            return {'metrics': ['gmv'], 'events': ['FAKE']}
        checks['repair_limit'] = rejected(lambda: run(invalid), 'REPORT_OUTPUT_INVALID') and len(attempts) == 3
        invalid_report = result.model_dump()
        invalid_report['charts'] = []
        try:
            score_report(invalid_report, replayed, case)
        except ValidationError:
            checks['invalid_schema'] = True
        else:
            checks['invalid_schema'] = False
    return checks, {}


def rejected(run, code):
    try:
        run()
    except ToolError as exc:
        return exc.code == code
    return False


def evaluate(cases, adapter):
    from analytics_backend.evaluation_dashboard import MAX_CASE_SPANS
    from analytics_backend.observability import Capture
    rows = []
    for case in cases:
        start = perf_counter()
        capture = Capture(limit=MAX_CASE_SPANS)
        trace_token = capture.start()
        try:
            checks, extra = adapter(case)
            row = {'status': 'passed' if all(checks.values()) else 'failed', 'checks': checks, **extra}
        except Exception as exc:
            from .live import Blocked
            row = {'status': 'blocked' if isinstance(exc, Blocked) else 'failed',
                   'reason': str(exc) if isinstance(exc, Blocked) else getattr(exc, 'code', None) or type(exc).__name__}
        finally:
            capture.stop(trace_token)
        row['trace'] = [span for _, span in capture.spans]
        row['trace_truncated'] = bool(capture.dropped)
        rows.append({'id': case['id'], **row, 'latency_ms': round((perf_counter() - start) * 1000)})
    return rows


def summarize(mode, snapshot, rows):
    recalls = [row['recall_at_5'] for row in rows if row.get('recall_at_5') is not None]
    recall = mean(recalls) if recalls else None
    completed = [row for row in rows if row['status'] != 'blocked']
    passed = all(row['status'] == 'passed' for row in rows)
    if mode == 'retrieval':
        passed = passed and len(recalls) >= 10 and recall >= 0.8
    usage = [row['usage'] for row in rows if row.get('usage')]
    costs = [row['cost_usd'] for row in rows if row.get('cost_usd') is not None]
    observed = [item for item in usage if item['observations'] == item['requests'] and item['requests'] > 0]
    tokens = ({key: sum(item['tokens'][key] for item in observed)
               for key in ('input_tokens', 'output_tokens', 'total_tokens')} if observed else None)
    return dict(mode=mode, snapshot=snapshot or 'offline-synthetic-v1', case_version=VERSION,
                coverage=f'{len(completed)}/{len(rows)}', recall_at_5=recall,
                passed_cases=sum(row['status'] == 'passed' for row in rows),
                median_latency_ms=median(row['latency_ms'] for row in completed) if completed else None,
                model_token_totals=tokens, measured_model_cases=len(observed),
                model_cost_usd=sum(costs) if costs else None, priced_model_cases=len(costs),
                passed=passed, cases=rows)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--mode', choices=['offline', 'retrieval', 'integrated'], default='offline')
    parser.add_argument('--snapshot')
    parser.add_argument('--gold', type=Path, help='Reviewed independent JSON gold for integrated cases.')
    parser.add_argument('--api-url', default='http://127.0.0.1:8000/api/v1')
    parser.add_argument('--output', type=Path)
    args = parser.parse_args()
    if args.mode != 'offline' and not args.snapshot:
        parser.error('--snapshot is required in live modes')
    if args.mode == 'integrated' and not args.gold:
        parser.error('--gold is required for integrated mode')
    if args.mode == 'offline':
        cases, adapter = load_cases('cases'), offline
    else:
        from .live import integrated, retrieval
        if args.mode == 'retrieval':
            cases, adapter = load_cases('event_questions'), retrieval(args.snapshot)
        else:
            cases, adapter = load_cases('cases'), integrated(args.api_url, args.snapshot, args.gold)
    output = summarize(args.mode, args.snapshot, evaluate(cases, adapter))
    serialized = json.dumps(output, indent=2, ensure_ascii=False)
    if args.output:
        args.output.write_text(serialized + '\n', encoding='utf-8')
    else:
        print(serialized)
    from analytics_backend.config import Settings
    from evals.dashboard import publish
    publish(output, 'UC-11', Settings.read())
    return 0 if output['passed'] else 1


if __name__ == '__main__':
    raise SystemExit(main())

