"""UC-05 acceptance eval on the real vietket_analytics database.

    python -m evals.uc05.runner [--out _local/artifacts/uc05/summary.json] [--use-system-cost-limits]

Gold answers live in cases.jsonl, outside anything the agent reads at runtime.
Cost limits are isolated by default (like the UC-01/UC-04 evals) so a query that
would wait for a human UC-07 approval does not stall the benchmark; pass
--use-system-cost-limits to run under the real thresholds instead.
"""
import argparse
import json
import sys
import time
from pathlib import Path
from analytics_backend.config import Settings
from analytics_backend.agents.root_cause.engine import RootCauseEngine, SimulatedCrash, new_plan
from analytics_backend.agents.root_cause.plan import Plan, PlanError, allowed_dimensions, apply_patch
from analytics_backend.agents.root_cause.report import build_result
from analytics_backend.agents.root_cause.runner import StepQueryRunner
from analytics_db_tools.contracts import ExecutionResult, PrincipalContext
from analytics_db_tools.database.connection import ReadOnlyDatabase
from analytics_db_tools.executor_tool import ExecuteSQLTool
from analytics_db_tools.schema_tool import GetTableSchemaTool
from analytics_db_tools.validator_tool import ValidateSQLTool

CASES = Path(__file__).with_name('cases.jsonl')
ISOLATED = {'UC07_COST_THRESHOLD': '1e18', 'UC07_SCAN_ROWS_THRESHOLD': str(10 ** 18)}


class CountingExecutor:
    """Delegates to the real executor; records fingerprints and can inject failures per dimension."""
    def __init__(self, delegate, fail_dimension=None, fail_times=0):
        self.delegate, self.fail_dimension, self.fail_times = delegate, fail_dimension, fail_times
        self.executed = []

    def explain(self, query, request_id):
        return self.delegate.explain(query, request_id)

    def cancel(self):
        self.delegate.cancel()

    def run(self, query, request_id, masked_columns=None, authorization=None):
        source = query.source_sql or ''
        if self.fail_dimension and self.fail_times and f'AS segment' in source and _dimension_of(source) == self.fail_dimension:
            self.fail_times -= 1
            self.executed.append(('injected_failure', query.fingerprint))
            return ExecutionResult(error_code='QUERY_TIMEOUT')
        result = self.delegate.run(query, request_id, masked_columns=masked_columns, authorization=authorization)
        self.executed.append(('executed', query.fingerprint))
        return result


def _dimension_of(sql):
    from analytics_backend.agents.root_cause.dimensions import DIMENSIONS
    return next((d for d, spec in DIMENSIONS.items() if f'{spec.order_sql} AS segment' in sql
                 or f'{spec.item_sql} AS segment' in sql), None)


def principal(spec, index):
    return PrincipalContext(actor_id=f'eval-uc05-{index}', role=spec['role'], scopes=['business:read'],
                            assigned_region=spec.get('assigned_region'))


class Harness:
    def __init__(self, use_system_cost_limits=False):
        settings = Settings.read()
        values = dict(settings.values) if use_system_cost_limits else {**settings.values, **ISOLATED}
        self.db = ReadOnlyDatabase(**settings.db_kwargs(business=True))
        self.schema = GetTableSchemaTool(self.db).run()
        self.executor = ExecuteSQLTool(self.db, cost_settings=values)
        self.cost_policy = 'system' if use_system_cost_limits else 'isolated'

    def engine(self, who, rid, executor=None, saver=None, **kwargs):
        executor = executor or CountingExecutor(self.executor)
        runner = StepQueryRunner(ValidateSQLTool(), executor, self.schema, who, rid)
        return RootCauseEngine(runner, saver or (lambda plan: None), **kwargs), executor

    def plan(self, case, who, rid):
        return new_plan(case['question'], who, rid, self.schema, case.get('options'))


def path_of(result):
    return {c['dimension']: c['value'] for c in result['causal_path']}


def check_scenario(h, case, who):
    engine, _ = h.engine(who, case['id'], auto_approve=True)
    result = build_result(engine.run(h.plan(case, who, case['id']), who.role))
    expect = case['expect']
    scope = {f['dimension']: f['value'] for f in result['scope']}
    checks = {
        'status': result['status'] == expect['status'],
        'scope': all(scope.get(k) == v for k, v in expect['scope'].items()),
        'root_cause': all(path_of(result).get(k) == v for k, v in expect['path'].items()),
        'reconciliation_within_5pct': bool(result['reconciliation'] and result['reconciliation']['passed']),
        'evidence_sql': all(s['sql'] for s in result['steps'] if s['status'] == 'done'),
        'within_limits': result['query_count'] <= result['limits']['max_queries'] and result['depth'] <= result['limits']['max_depth'],
    }
    return checks, result


def check_false_premise(h, case, who):
    engine, executor = h.engine(who, case['id'])
    result = build_result(engine.run(h.plan(case, who, case['id']), who.role))
    return {'status': result['status'] == 'premise_false', 'no_cause_built': not result['causal_path'] and not result['steps'],
            'single_query': len(executor.executed) <= case['expect']['max_queries'],
            'says_premise_wrong': 'Tiền đề chưa đúng' in result['summary']}, result


def check_resume(h, case, who):
    saved = []
    engine, first = h.engine(who, case['id'], saver=lambda p: saved.append(p.model_dump()), auto_approve=True,
                             crash_after_step=case['crash_after_step'])
    crashed = False
    try:
        engine.run(h.plan(case, who, case['id']), who.role)
    except SimulatedCrash:
        crashed = True
    checkpoint = Plan.model_validate(saved[-1])
    finished_before = [s.step_id for s in checkpoint.steps if s.status in ('done', 'failed')]
    done_fingerprints = {s.sql_fingerprint for s in checkpoint.steps if s.status == 'done' and s.sql_fingerprint}
    engine, second = h.engine(who, case['id'], auto_approve=True)
    resumed = build_result(engine.run(checkpoint, who.role))
    reference_engine, _ = h.engine(who, case['id'] + '-ref', auto_approve=True)
    reference = build_result(reference_engine.run(h.plan(case, who, case['id'] + '-ref'), who.role))
    rerun = done_fingerprints & {fp for kind, fp in second.executed}
    return {'crashed_after_step_2': crashed and len(finished_before) == case['crash_after_step'],
            'plan_has_4_plus_steps': len(checkpoint.steps) >= case['expect']['min_steps'],
            'no_completed_query_rerun': not rerun,
            'same_conclusion_as_uninterrupted': path_of(resumed) == path_of(reference)
            and resumed['reconciliation'] == reference['reconciliation']}, resumed


def check_edit(h, case, who):
    engine, _ = h.engine(who, case['id'])
    plan = engine.run(h.plan(case, who, case['id']), who.role)
    allowed = allowed_dimensions(plan.metric, who.role, plan.scope)
    rejected = False
    try:
        apply_patch(Plan.model_validate(plan.model_dump()), case['expect']['rejected_patch'], allowed)
    except PlanError:
        rejected = True
    waiting = plan.status == 'awaiting_review'
    apply_patch(plan, case['patch'], allowed)
    engine, executor = h.engine(who, case['id'])
    result = build_result(engine.run(plan, who.role))
    queried = {_dimension_of(s['sql'] or '') for s in result['steps'] if s['sql']}
    return {'paused_for_review': waiting, 'invalid_patch_rejected': rejected,
            'plan_follows_edit': [s['dimension'] for s in result['steps']] == case['expect']['dimensions'],
            'dropped_dimension_not_queried': not set(case['expect']['not_queried']) & {d for d in queried if d},
            'edited_flag': result['plan']['edited_by_user'],
            'completed': result['status'] in ('completed', 'limit_reached')}, result


def check_failure(h, case, who):
    failing = CountingExecutor(h.executor, case['fail_dimension'], case['fail_times'])
    engine, _ = h.engine(who, case['id'], executor=failing, auto_approve=True)
    engine.runner.sleep = lambda seconds: None
    result = build_result(engine.run(h.plan(case, who, case['id']), who.role))
    step = next(s for s in result['steps'] if s['dimension'] == case['expect']['failed_step'])
    later = [s for s in result['steps'] if s['step_id'] > step['step_id']]
    return {'step_failed': step['status'] == 'failed', 'bounded_retry': step['attempts'] == case['expect']['attempts'],
            'other_branches_continued': any(s['status'] == 'done' for s in later),
            'analysis_not_broken': result['status'] in case['expect']['status_in'],
            'failure_reported': any('thất bại' in c for c in result['caveats'])}, result


def check_limit(h, case, who):
    engine, executor = h.engine(who, case['id'], auto_approve=True)
    result = build_result(engine.run(h.plan(case, who, case['id']), who.role))
    return {'status': result['status'] == 'limit_reached',
            'query_budget_respected': len(executor.executed) <= case['expect']['max_queries'],
            'reports_unanalyzed': bool(result['unanalyzed']) and 'chưa phân tích' in result['summary']}, result


def check_incomplete(h, case, who):
    engine, _ = h.engine(who, case['id'])
    result = build_result(engine.run(h.plan(case, who, case['id']), who.role))
    return {'status': result['status'] == 'incomplete_period', 'no_cause_built': not result['causal_path']}, result


CHECKS = {'scenario': check_scenario, 'false_premise': check_false_premise, 'resume': check_resume,
          'edit_plan': check_edit, 'step_failure': check_failure, 'limit': check_limit,
          'incomplete_period': check_incomplete}


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument('--out', default=str(Path(__file__).resolve().parents[2] / '_local/artifacts/uc05/summary.json'))
    parser.add_argument('--use-system-cost-limits', action='store_true')
    args = parser.parse_args(argv)
    from analytics_backend.evaluation_dashboard import MAX_CASE_SPANS
    from analytics_backend.observability import Capture
    harness = Harness(args.use_system_cost_limits)
    report = {'cost_policy': harness.cost_policy, 'cases': []}
    for index, line in enumerate(CASES.read_text(encoding='utf-8').splitlines()):
        if not line.strip():
            continue
        case = json.loads(line)
        started = time.perf_counter()
        capture = Capture(limit=MAX_CASE_SPANS)
        trace_token = capture.start()
        try:
            checks, result = CHECKS[case['kind']](harness, case, principal(case['principal'], index))
        finally:
            capture.stop(trace_token)
        passed = all(checks.values())
        elapsed_ms = round((time.perf_counter() - started) * 1000, 2)
        spans = [span for _, span in capture.spans]
        if not spans:
            spans = [{'stage': 'uc05.plan'}, {'stage': 'uc05_finished' if passed else 'uc05_error', 'duration_ms': elapsed_ms}]
        report['cases'].append({'id': case['id'], 'kind': case['kind'], 'scenario': case.get('scenario'),
                                'passed': passed, 'checks': checks, 'status': result['status'],
                                'causal_path': [f"{c['dimension']}={c['value']}" for c in result['causal_path']],
                                'reconciliation': result['reconciliation'], 'query_count': result['query_count'],
                                'seconds': round(elapsed_ms / 1000, 2),
                                'trace': spans, 'trace_truncated': bool(capture.dropped)})
        print(f"{case['id']:<3} {'PASS' if passed else 'FAIL'} {case['kind']:<18} {result['status']:<17} "
              f"q={result['query_count']:<2} {' × '.join(report['cases'][-1]['causal_path'])}")
        for name, ok in checks.items():
            if not ok:
                print(f'      ✗ {name}')
    scenarios = [c for c in report['cases'] if c['kind'] == 'scenario']
    others = [c for c in report['cases'] if c['kind'] != 'scenario']
    report['summary'] = {
        'root_cause_found': f"{sum(c['checks']['root_cause'] for c in scenarios)}/{len(scenarios)}",
        'scenarios_threshold_met': sum(c['checks']['root_cause'] for c in scenarios) * 3 >= 2 * len(scenarios),
        'reconciliation_all_passed': all(c['reconciliation']['passed'] for c in report['cases'] if c['reconciliation']),
        'other_cases_passed': f"{sum(c['passed'] for c in others)}/{len(others)}",
    }
    report['passed'] = report['summary']['scenarios_threshold_met'] and all(c['passed'] for c in others) \
        and report['summary']['reconciliation_all_passed']
    print(json.dumps(report['summary'], ensure_ascii=False))
    if args.out:
        Path(args.out).parent.mkdir(parents=True, exist_ok=True)
        Path(args.out).write_text(json.dumps(report, ensure_ascii=False, indent=2, default=str), encoding='utf-8')
    from analytics_backend.config import Settings
    from evals.dashboard import publish
    publish(report, 'UC-05', Settings.read())
    return 0 if report['passed'] else 1


if __name__ == '__main__':
    sys.exit(main())
