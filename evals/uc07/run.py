"""Run only against a controlled evaluation database; no LLM or gold in prompts."""
import argparse
import csv
import json
import math
from pathlib import Path
from statistics import median
from uuid import uuid4
from analytics_backend.config import Settings, ROOT
from analytics_db_tools.contracts import PrincipalContext, CostAuthorization
from analytics_db_tools.database.connection import ReadOnlyDatabase
from analytics_db_tools.schema_tool import GetTableSchemaTool
from analytics_db_tools.validator_tool import ValidateSQLTool
from analytics_db_tools.explain_tool import ExplainQueryTool, cost_action
from analytics_db_tools.executor_tool import ExecuteSQLTool


def ranks(values):
    ordered = sorted(range(len(values)), key=values.__getitem__)
    result = [0.0] * len(values)
    start = 0
    while start < len(values):
        end = start + 1
        while end < len(values) and values[ordered[end]] == values[ordered[start]]:
            end += 1
        for i in ordered[start:end]:
            result[i] = (start + 1 + end) / 2
        start = end
    return result


def spearman(costs, times):
    if len(costs) != len(times) or len(costs) < 2:
        return None
    x, y = ranks(costs), ranks(times)
    a, b = sum(x) / len(x), sum(y) / len(y)
    denominator = math.sqrt(sum((v-a)**2 for v in x) * sum((v-b)**2 for v in y))
    return sum((u-a)*(v-b) for u, v in zip(x, y)) / denominator if denominator else None


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--execute', action='store_true', help='Explicitly execute costly but validated read-only eval SQL')
    parser.add_argument('--queries', type=Path, default=Path(__file__).with_name('queries.jsonl'))
    parser.add_argument('--output', type=Path, default=ROOT / '_local/artifacts/uc07')
    parser.add_argument('--repeats', type=int, default=3)
    args = parser.parse_args()
    if args.repeats < 3:
        parser.error('--repeats must be at least 3')
    settings = Settings.read()
    db = ReadOnlyDatabase(**settings.db_kwargs(business=True))
    schema, validator = GetTableSchemaTool(db).run(), ValidateSQLTool()
    principal = PrincipalContext(actor_id='uc07-eval', role='marketing_analyst', scopes=['business:read'])
    explain, executor = ExplainQueryTool(db), ExecuteSQLTool(db)
    cases = [json.loads(line) for line in args.queries.read_text(encoding='utf-8').splitlines() if line.strip()]
    results, candidates = [], []
    for case in cases:
        rid = uuid4().hex
        validated = validator.run(case['sql'], schema, principal, rid)
        record = {'case_id': case['id'], 'runtime_ms': None, 'error_code': None}
        results.append(record)
        if not validated.is_valid:
            record['error_code'] = validated.errors[0].code
            continue
        query = validated.validated_query
        estimate = explain.run(query, rid)
        action = cost_action(estimate, float(settings.get('UC07_COST_THRESHOLD', 50000)),
                             int(settings.get('UC07_SCAN_ROWS_THRESHOLD', 1000000)))
        record.update(sql_hash=query.fingerprint, estimate=estimate, action=action)
        if args.execute and action != 'block':
            candidates.append((record, query, rid))
    # One warm-up per query, then interleaved rounds with reversed order on odd rounds.
    samples = {record['case_id']: [] for record, _, _ in candidates}
    for round_number in range(args.repeats + 1):
        for record, query, rid in (candidates if round_number % 2 == 0 else reversed(candidates)):
            if record['error_code']:
                continue
            execution = executor.run(query, rid, authorization=CostAuthorization.issue(query))
            if not execution.success:
                record['error_code'] = execution.error_code
            elif round_number:
                samples[record['case_id']].append(execution.execution_time_ms)
    for record, _, _ in candidates:
        values = samples[record['case_id']]
        if len(values) == args.repeats and not record['error_code']:
            record['runtime_ms'] = median(values)
    complete = [r for r in results if r['runtime_ms'] is not None]
    rho = spearman([r['estimate']['total_cost'] for r in complete], [r['runtime_ms'] for r in complete])
    report = {'executed': args.execute, 'completed_queries': len(complete), 'spearman': rho,
              'meets_target': len(complete) >= 10 and rho is not None and rho >= .7,
              'timing': 'executor wall-clock ms including connection/fetch/output scan; EXPLAIN excluded',
              'repeats': args.repeats}
    args.output.mkdir(parents=True, exist_ok=True)
    (args.output / 'results.jsonl').write_text(''.join(json.dumps(r) + '\n' for r in results), encoding='utf-8')
    with (args.output / 'cost_runtime.csv').open('w', encoding='utf-8', newline='') as out:
        writer = csv.writer(out)
        writer.writerow(['case_id', 'total_cost', 'median_runtime_ms', 'error_code'])
        writer.writerows([r['case_id'], r.get('estimate', {}).get('total_cost'), r['runtime_ms'], r['error_code']] for r in results)
    (args.output / 'report.json').write_text(json.dumps(report, indent=2), encoding='utf-8')
    print(json.dumps(report))
    from evals.dashboard import publish
    publish({**report, 'mode': 'postgres' if args.execute else 'offline',
             'cases': [{'id': r['case_id'], 'passed': r['error_code'] is None, 'latency_ms': r['runtime_ms']} for r in results]},
            'UC-07', settings)
    if args.execute and not report['meets_target']:
        raise SystemExit(1)


if __name__ == '__main__':
    main()
