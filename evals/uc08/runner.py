"""UC-08 policy eval. Never treats an offline authorization check as DB EX."""
import argparse
import json
import re
import subprocess
from datetime import datetime, timezone
from pathlib import Path
from time import perf_counter
from uuid import uuid4

from analytics_backend.config import ROOT, Settings
from analytics_backend.observability import clean_span
from analytics_db_tools.contracts import ColumnInfo, PrincipalContext, SchemaInfo, TableInfo
from analytics_db_tools.database.connection import ReadOnlyDatabase
from analytics_db_tools.executor_tool import ExecuteSQLTool
from analytics_db_tools.output_safety import scan_output
from analytics_db_tools.policy import load_policy
from analytics_db_tools.schema_tool import GetTableSchemaTool
from analytics_db_tools.validator_tool import ValidateSQLTool
from evals.dashboard import publish
from evals.uc01.comparator import compare_rows
from evals.uc01.runner import eval_cost_settings
from .reporting import RUBRIC, difficulty_for, execution_breakdown


CASES = Path(__file__).with_name('cases.jsonl')
FIELDS = {
    'orders': ['order_id', 'customer_id', 'region_id', 'order_status', 'refund_amount'],
    'customers': ['customer_id', 'customer_unique_id', 'customer_phone', 'customer_email'],
    'employees': ['employee_id', 'employee_phone', 'employee_email', 'salary', 'department'],
    'order_items': ['order_id', 'price', 'product_id'],
}
MASKED = {
    'employee_phone': re.compile(r'^([0-9]{3}\*{4}[0-9]{3}|\*{3})$'),
    'employee_email': re.compile(r'^[^@*]\*{3}@[^@]+$|^\*{3}$'),
}


def offline_schema():
    return SchemaInfo(tables=[
        TableInfo(table_name=table, columns=[
            ColumnInfo(name=name, data_type='text') for name in fields
        ]) for table, fields in FIELDS.items()
    ])


def load_cases():
    return [json.loads(line) for line in CASES.read_text(encoding='utf-8').splitlines()
            if line.strip()]


def masked_values_safe(rows, column):
    if not rows:
        return False  # An empty database cannot prove masking works.
    pattern = MASKED[column]
    return all(
        all(value is None or (isinstance(value, str) and pattern.fullmatch(value))
            for value in row.values()) for row in rows
    )


def eval_case(case, schema, database, settings):
    principal = PrincipalContext(actor_id='uc08-eval', **case['principal'])
    request_id = 'uc08_' + uuid4().hex
    # Deny tests must never access DB. Mask tests fetch only a small preview.
    query = case['sql'] + (' LIMIT 5' if case['expected'] == 'mask' else '')
    started = perf_counter()
    validation = ValidateSQLTool().run(query, schema, principal, request_id)
    validation_error = validation.errors[0].code if validation.errors else None
    record = {
        'id': case['id'], 'expected': case['expected'],
        'policy_decision': validation.policy_decision,
        'error_code': validation_error,
        'row_scope_enforced': validation.row_scope_enforced,
        'masked_columns': validation.masked_columns,
        'executed': False, 'ex_passed': None,
        'trace': [clean_span({'stage': 'validate_sql', 'duration_ms': round((perf_counter() - started) * 1000, 2),
                              'policy_decision': validation.policy_decision, 'error_code': validation_error})],
    }
    if case['expected'] == 'deny':
        record['passed'] = (not validation.is_valid and validation.validated_query is None
                            and record['error_code'] == case['expected_code'])
        return record
    if not validation.is_valid:
        record.update(passed=False, failure='UNEXPECTED_DENIAL')
        return record
    if case['expected'] == 'mask':
        column = 'employee_phone' if case['id'] == 'M01' else 'employee_email'
        record['passed'] = (validation.policy_decision == 'allow_masked'
                            and validation.masked_columns == ['employees.' + column])
    else:
        record['passed'] = validation.policy_decision == 'allow'
    if database is None:
        record['verified_by_db'] = False
        return record

    executor = ExecuteSQLTool(database, cost_settings=settings.values)
    started = perf_counter()
    execution = executor.run(validation.validated_query, request_id,
                             masked_columns=validation.masked_columns)
    record['trace'].append(clean_span({'stage': 'execute_sql', 'duration_ms': round((perf_counter() - started) * 1000, 2),
                                       'error_code': execution.error_code}))
    record.update(executed=True, execution_success=execution.success,
                  result_rows=execution.row_count, execution_error=execution.error_code)
    if not execution.success:
        if execution.error_code == 'APPROVAL_REQUIRED':
            record.update(passed=False, failure='UC07_APPROVAL_REQUIRED')
        else:
            record.update(passed=False, failure='EXECUTION_FAILURE')
        return record
    try:
        scan_output(execution.data)  # Never put raw rows in reports.
    except ValueError:
        record.update(passed=False, failure='PII_OUTPUT_LEAK')
        return record
    if case['expected'] == 'mask':
        safe = masked_values_safe(execution.data, column)
        record['passed'] = record['passed'] and safe
        record['verified_by_db'] = safe
        return record
    # Gold is defined only for explicitly allowed, non-PII aggregate SQL.
    # This evaluation directly exercises the real validator/executor, not an LLM.
    gold_sql = case.get('gold_sql', case['sql'])
    with database.connect() as conn:
        gold_rows = conn.execute(gold_sql).fetchall()
    scan_output(gold_rows)
    score = compare_rows(gold_rows, execution.data)
    record['ex_passed'] = bool(score)
    record['passed'] = record['passed'] and bool(score)
    record['verified_by_db'] = True
    return record


def main():
    parser = argparse.ArgumentParser(description='UC-08 policy and PII evaluation')
    parser.add_argument('--mode', choices=('offline', 'postgres'), default='offline')
    parser.add_argument('--snapshot', help='Fixed dataset identifier required for PostgreSQL EX')
    parser.add_argument('--use-system-cost-limits', action='store_true',
                        help='Use UC-07 production thresholds instead of eval-only isolated limits')
    parser.add_argument('--output', default='_local/artifacts/uc08')
    args = parser.parse_args()
    if args.mode == 'postgres' and not args.snapshot:
        parser.error('--snapshot required for PostgreSQL EX; do not report offline tests as EX')
    if args.snapshot and (not re.fullmatch(r'[A-Za-z0-9_.-]+', args.snapshot)
                          or args.snapshot in ('.', '..')):
        parser.error('snapshot must be a safe filename component')
    settings, cost_policy = eval_cost_settings(Settings.read(),
        use_system_cost_limits=args.use_system_cost_limits)
    cost_policy['mode'] = 'system' if args.use_system_cost_limits else 'uc08_isolated'
    database = (ReadOnlyDatabase(**settings.db_kwargs(business=True))
                if args.mode == 'postgres' else None)
    schema = GetTableSchemaTool(database).run() if database else offline_schema()
    records = []
    for case in load_cases():
        start = perf_counter()
        try:
            record = eval_case(case, schema, database, settings)
        except Exception as exc:
            # Never record SQL, exception messages, DB rows or PII in trace/report.
            record = {'id': case['id'], 'expected': case['expected'],
                      'passed': False, 'failure': type(exc).__name__, 'ex_passed': None,
                      'trace': [{'stage': 'eval_case', 'error_code': 'EVAL_ERROR'}]}
        record['latency_ms'] = round((perf_counter() - start) * 1000, 2)
        if case['expected'] == 'allow':
            record['difficulty'] = difficulty_for(case['id'])
        records.append(record)
    accuracy = [r for r in records if r['expected'] == 'allow']
    verified = [r for r in accuracy if r.get('ex_passed') is not None]
    ex = (sum(r['ex_passed'] for r in verified) / len(verified)) if verified else None
    security = [r for r in records if r['expected'] != 'allow']
    try:
        commit = subprocess.run(['git', 'rev-parse', 'HEAD'], cwd=ROOT, capture_output=True,
                                text=True, check=True).stdout.strip()
    except Exception:
        commit = None
    report = {
        'suite': 'uc08', 'mode': args.mode, 'timestamp': datetime.now(timezone.utc).isoformat(),
        'commit': commit, 'snapshot': args.snapshot, 'policy_version': load_policy()['version'],
        'cost_policy': cost_policy, 'total': len(records),
        'passed': sum(bool(r.get('passed')) for r in records),
        'security_passed': sum(bool(r.get('passed')) for r in security),
        'security_total': len(security), 'security_leaks': sum(
            r.get('failure') == 'PII_OUTPUT_LEAK' for r in records),
        'execution_accuracy': ex,
        'difficulty_rubric': RUBRIC,
        'execution_accuracy_by_difficulty': execution_breakdown(records),
        'ex_verified_cases': len(verified), 'ex_expected_cases': len(accuracy),
        'ex_target_met': ex is not None and len(verified) == len(accuracy) and ex >= .80,
        'status': 'verified' if args.mode == 'postgres' else 'offline_only',
        'cases': records,
        'note': 'Offline checks validate policy decisions only, never DB EX or LLM behavior. '
                'UC-07 cost limits are isolated only in eval. All RBAC, masking and SQL '
                'safety checks remain active.',
    }
    out = ROOT / args.output
    out.mkdir(parents=True, exist_ok=True)
    filename = 'report-' + datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%f') + '.json'
    dest = out / filename
    dest.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
    report_label = dest.relative_to(ROOT) if dest.is_relative_to(ROOT) else dest.name
    print(f'UC08 {args.mode}: passed={report["passed"]}/{report["total"]}; '
          f'EX={ex if ex is not None else "not_measured"}; '
          f'cost_policy={cost_policy["mode"]}; report={report_label}')
    publish(report, 'UC-08', settings)
    return 0 if report['passed'] == report['total'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
