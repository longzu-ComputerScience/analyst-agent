import argparse
from contextlib import contextmanager
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import subprocess
import time
from uuid import uuid4
import psycopg
from psycopg import sql
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from fastapi.testclient import TestClient
from analytics_backend.config import Settings, ROOT
from analytics_backend.database.setup_memory import setup_checkpointer
from analytics_backend.database import checkpoints
from analytics_backend.database.run_state import load_state
from analytics_backend.evaluation_dashboard import MAX_CASE_SPANS
from analytics_backend.memories.preferences import Preferences
from analytics_backend.main import create_app
from analytics_backend.mcp_client import McpExecutorTool, SyncSession
from analytics_backend.observability import clean_span
from analytics_backend.worker import Worker
from analytics_db_tools.executor_tool import json_value
from analytics_db_tools.output_safety import scan_output
from analytics_db_tools.database.connection import ReadOnlyDatabase
from analytics_db_tools.schema_tool import GetTableSchemaTool
from analytics_db_tools.validator_tool import ValidateSQLTool
from analytics_db_tools.executor_tool import ExecuteSQLTool
from analytics_db_tools.explain_tool import cost_limits
from analytics_db_tools.contracts import PrincipalContext
from evals.dashboard import publish
from evals.uc01.comparator import compare_rows
from .reporting import difficulty_for, suite_fingerprint, summarize

SUITE_CASES = {
    name: f'evals/uc04/question/{name}.jsonl'
    for name in ('conversations', 'clarification', 'compaction')
}


def eval_cost_settings(settings, *, use_system_cost_limits=False):
    """Isolate UC04 scoring from approval waits without changing app settings."""
    values = dict(settings.values)
    if not use_system_cost_limits:
        values.update(UC07_COST_THRESHOLD='1e18', UC07_SCAN_ROWS_THRESHOLD=str(10**18))
    configured = Settings(values)
    cost, scans = cost_limits(values)
    policy = {'mode': 'system' if use_system_cost_limits else 'uc04_isolated',
              'cost_threshold': cost, 'scan_rows_threshold': scans}
    return configured, policy


class Database:
    def __init__(self, kwargs):
        self.kwargs = kwargs

    @contextmanager
    def connect(self):
        with psycopg.connect(**self.kwargs, row_factory=dict_row) as conn:
            yield conn

    def close(self):
        pass


@contextmanager
def disposable(settings):
    name = 'uc04_eval_' + uuid4().hex
    admin = settings.db_kwargs()
    admin.update(user='bootstrap_admin', password=settings.required('POSTGRES_PASSWORD'), dbname='postgres')
    with psycopg.connect(**admin, autocommit=True) as conn:
        conn.execute(sql.SQL('CREATE DATABASE {}').format(sql.Identifier(name)))
    try:
        db = Database({**admin, 'dbname': name})
        with db.connect() as conn:
            source = (ROOT / 'data/sql/analytics_app.sql').read_text(encoding='utf-8')
            conn.execute(source[source.index('BEGIN;'):])
            for migration in sorted((ROOT / 'data/ingestion/migrations').glob('*.sql')):
                conn.execute(migration.read_text(encoding='utf-8'))
        with psycopg.connect(**db.kwargs, autocommit=True, row_factory=dict_row) as conn:
            setup_checkpointer(conn, grant_runtime=False)
        yield db
    finally:
        # Only the evaluator's freshly generated database can be removed.
        with psycopg.connect(**admin, autocommit=True) as conn:
            conn.execute(sql.SQL('DROP DATABASE {} WITH (FORCE)').format(sql.Identifier(name)))


class CountingExecutor:
    def __init__(self, executor):
        self.executor = executor
        self.calls = 0

    @property
    def database(self):
        # UC07 plans with the same read-only connection as the wrapped executor.
        return self.executor.database

    def run(self, *args, **kwargs):
        self.calls += 1
        return self.executor.run(*args, **kwargs)

    def explain(self, query, request_id):
        return self.executor.explain(query, request_id)

    def cancel(self):
        self.executor.cancel()

    def run_review_probe(self, *args, **kwargs):
        return self.executor.run_review_probe(*args, **kwargs)


class EvalWorker(Worker):
    def _open_mcp_session(self, run):
        if not self.settings.mcp_executor_enabled:
            return None
        cost, scans = cost_limits(self.settings.values)
        server_env = {
            'MCP_APP_DB_NAME': self.db.kwargs['dbname'],
            'POSTGRES_HOST': self.db.kwargs['host'],
            'POSTGRES_PORT': str(self.db.kwargs['port']),
            'MCP_APP_ACCESS_PASSWORD': self.settings.required('MCP_APP_ACCESS_PASSWORD'),
            'MCP_READER_PASSWORD': self.settings.required('MCP_READER_PASSWORD'),
            'UC07_COST_THRESHOLD': str(cost),
            'UC07_SCAN_ROWS_THRESHOLD': str(scans),
        }
        # Identity, approvals and audit use the same disposable app DB as the test API.
        return SyncSession(str(run['requested_by']), run_id=run['id'], timeout=self.settings.mcp_session_timeout,
                           server_env=server_env).__enter__()


def result_rows(payload):
    # JSONB reorders keys; use cursor column metadata to preserve SELECT order.
    names = [column['name'] for column in payload['columns']]
    return [{name: row[name] for name in names} for row in payload['rows']]


def score_report(report):
    records = report['cases']
    followups = [r for r in records if r['expected'] == 'sql' and r['followup']]
    ex = sum(r['passed'] for r in followups) / len(followups) if followups else None
    report.update(followup_execution_accuracy=ex, followup_sql_turns=len(followups),
                  ex_gate_passed=report.get('coverage_complete', False) and ex is not None and ex >= .8)
    report['metrics'] = summarize(report)
    return report


def score_suite(report, suite, cases):
    """Score saved or live turns against the complete selected suite definition."""
    expected = [(case['id'], index, turn) for case in cases for index, turn in enumerate(case['turns'], 1)]
    keys = [(case_id, index) for case_id, index, _ in expected]
    records = {(record['conversation'], record['turn']): record for record in report['cases']}
    covered = bool(keys) and len(set(keys)) == len(keys) == len(report['cases']) and records.keys() == set(keys)
    if suite == 'conversations':
        covered = covered and len(cases) >= 5 and all(4 <= len(case['turns']) <= 6 for case in cases)
    elif suite == 'clarification':
        covered = covered and any(turn['expected'] == 'clarification' for case in cases for turn in case['turns'])
    else:
        covered = covered and any(turn.get('expect_compaction') for case in cases for turn in case['turns'])
    report.update(suite=suite, coverage_complete=covered)
    if suite in ('clarification', 'compaction'):
        report['behavior_gate_passed'] = covered and all(
            records[case_id, index]['passed']
            and (turn['expected'] != 'clarification' or (
                records[case_id, index].get('status') == 'waiting_input'
                and records[case_id, index].get('execution_calls') == 0
                and records[case_id, index].get('state_unchanged') is True
            ))
            and (not turn.get('reply') or records[case_id, index].get('resumed_same_run') is True)
            and ('expect_compaction' not in turn or records[case_id, index].get('compaction_passed') is True)
            for case_id, index, turn in expected
        )
    return score_report(report)


def rescore(settings, report_path, cases, gold_dir):
    """Re-execute saved validated SQL to correct evaluator bugs, without model calls."""
    report = json.loads(report_path.read_text(encoding='utf-8'))
    source = {case['id']: case for case in cases}
    database = ReadOnlyDatabase(**settings.db_kwargs(business=True))
    schema = GetTableSchemaTool(database).run()
    executor = ExecuteSQLTool(database, cost_settings=settings.values)
    principal = PrincipalContext(actor_id='uc04-rescore', role='marketing_analyst', scopes=['business:read'])
    for record in report['cases']:
        if record['expected'] != 'sql' or not record.get('actual_sql'):
            continue
        case_id, index = record['conversation'], record['turn']
        turn = source[case_id]['turns'][index-1]
        gold = json.loads((gold_dir / f'{case_id}-{index}.json').read_text(encoding='utf-8'))
        if gold['sql_hash'] != hashlib.sha256(turn['gold_sql'].encode()).hexdigest():
            raise ValueError('Gold changed; materialize before rescoring')
        request_id = 'uc04-rescore-' + uuid4().hex
        validation = ValidateSQLTool().run(record['actual_sql'], schema, principal, request_id)
        if not validation.is_valid:
            raise ValueError('Saved SQL is no longer valid under current policy')
        execution = executor.run(validation.validated_query, request_id, masked_columns=validation.masked_columns)
        sql_passed = execution.success and compare_rows(gold['rows'], execution.data, turn.get('ordered', False))
        record['original_passed'] = record['passed']
        record['passed'] = bool(sql_passed and record.get('compaction_passed', True) and record.get('preferences_passed', True))
        if turn.get('expected_display_unit'):
            record['passed'] &= record.get('display_unit') == turn['expected_display_unit']
        if turn.get('reply'):
            record['passed'] &= record.get('resumed_same_run', False)
        record['comparison_revision'] = 'SELECT order from execution metadata, not JSONB key order'
    report['rescore_source'] = str(report_path)
    report['rescore_model_calls'] = 0
    return score_report(report)


def run_suite(settings, db, cases, gold_dir):
    records = []
    # Use the real worker factory and business DB; only the application DB is disposable.
    worker = EvalWorker(db, settings)
    base_factory = worker.agent_factory
    agents = []
    def factory(session=None, run_id=None):
        agent = base_factory(session, run_id) if session is not None else base_factory()
        agent.executor = CountingExecutor(agent.executor)
        agents.append(agent)
        return agent
    worker.agent_factory = factory
    for case in cases:
        actor = str(uuid4())
        with db.connect() as conn:
            conn.execute("INSERT INTO demo_users(id,display_name,role,scopes) VALUES(%s,'UC04 eval','marketing_analyst',%s)",
                         (actor, Jsonb(['data:read'])))
        headers = {'X-Demo-User-Id': actor}
        client = TestClient(create_app(settings, db))
        sid = None
        pending = None
        for index, turn in enumerate(case['turns']):
            start = time.perf_counter()
            record = {'conversation': case['id'], 'turn': index + 1, 'expected': turn['expected'],
                      'followup': turn.get('followup', False), 'difficulty': difficulty_for(case['id'], index+1)}
            try:
                if sid is None or turn.get('new_session'):
                    response = client.post('/api/v1/sessions', headers=headers, json={'title': 'UC04 eval'})
                    response.raise_for_status()
                    sid = response.json()['session_id']
                if turn.get('reopen'):
                    client = TestClient(create_app(settings, db))
                    client.get('/api/v1/sessions/' + sid, headers=headers).raise_for_status()
                    worker = EvalWorker(db, settings, agent_factory=factory)
                if turn.get('reply'):
                    if pending is None:
                        raise ValueError('EXPECTED_PENDING_INTERACTION')
                    response = client.post(f"/api/v1/runs/{pending['run_id']}/inputs", headers=headers,
                        json={'interaction_id': pending['interaction']['interaction_id'], 'answer': turn['question']})
                else:
                    response = client.post(f'/api/v1/sessions/{sid}/runs', headers={**headers, 'Idempotency-Key': uuid4().hex},
                                           json={'question': turn['question'], 'mode': 'chat'})
                response.raise_for_status()
                rid = response.json()['run_id']
                record['run_id'] = rid
                record['resumed_same_run'] = bool(turn.get('reply') and rid == pending['run_id'])
                with db.connect() as conn:
                    before = conn.execute('SELECT * FROM session_memory WHERE session_id=%s', (sid,)).fetchone()
                    previous_state = checkpoints.get(conn, before['checkpoint_ref']) if before else None
                    trace_after = 0
                    if record['resumed_same_run']:
                        trace_after = conn.execute('SELECT COALESCE(MAX(id), 0) AS id FROM audit_events WHERE run_id=%s',
                                                   (rid,)).fetchone()['id']
                record['prior_analysis_state'] = previous_state
                first_agent = len(agents)
                worker.run_once()
                with db.connect() as conn:
                    trace_rows = conn.execute('''SELECT action, payload_safe FROM audit_events
                        WHERE run_id=%s AND id>%s AND action IN ('observability.span', 'observability.truncated')
                        ORDER BY id LIMIT %s''', (rid, trace_after, MAX_CASE_SPANS + 1)).fetchall()
                spans = [clean_span(row['payload_safe']) for row in trace_rows if row['action'] == 'observability.span']
                record['trace'] = spans[:MAX_CASE_SPANS]
                record['trace_truncated'] = len(spans) > MAX_CASE_SPANS or len(spans) < len(trace_rows)
                response = client.get('/api/v1/runs/' + rid, headers=headers)
                response.raise_for_status()
                actual = response.json()
                with db.connect() as conn:
                    recorded_graph = load_state(conn, rid).get('graph', {})
                plan = recorded_graph.get('turn_plan') or {}
                # Keep analysis decisions for diagnosis; exclude preference
                # proposals and their user evidence from this report field.
                record['turn_plan'] = {key: plan[key] for key in ('kind', 'changes') if key in plan}
                scan_output(record['turn_plan'])
                used = agents[first_agent:]
                calls = sum(a.executor.calls for a in used)
                record.update(status=actual['status'], execution_calls=calls,
                    tokens={k: sum(a.model.tokens[k] for a in used) for k in ('input_tokens', 'output_tokens', 'total_tokens')})
                if used:
                    record['transport'] = 'mcp' if isinstance(used[-1].executor.executor, McpExecutorTool) else 'direct'
                record['usage_complete'] = bool(used) and all(
                    getattr(a.model, 'usage_requests', 0) > 0 and getattr(a.model, 'usage_requests', 0) ==
                    getattr(a.model, 'usage_observations', 0) for a in used)
                record['context_stats'] = [getattr(a.model, 'uc04_context_stats', {}) for a in used]
                answer = (actual.get('result') or {}).get('sql_answer') or {}
                record.update(answer_status=answer.get('status'), intent=answer.get('intent'), actual_sql=answer.get('sql'),
                              answer_text=answer.get('answer_text'), run_error=actual.get('error'))
                if actual['status'] == 'waiting_approval':
                    record['error_code'] = 'UC07_APPROVAL_REQUIRED'
                    # This runner never decides for an admin. Close its own run so
                    # later turns do not fail merely because the session is busy.
                    client.post('/api/v1/runs/' + rid + '/cancel', headers=headers).raise_for_status()
                    worker.run_once()
                    cleanup = client.get('/api/v1/runs/' + rid, headers=headers)
                    cleanup.raise_for_status()
                    record['cleanup_status'] = cleanup.json()['status']
                    if record['cleanup_status'] != 'cancelled':
                        raise RuntimeError('Approval cleanup incomplete')
                    pending = None
                    raise RuntimeError('UC07_APPROVAL_REQUIRED')
                if turn['expected'] == 'sql':
                    if not answer.get('result_id'):
                        raise ValueError('EXPECTED_SQL_RESULT_MISSING')
                    result = client.get('/api/v1/results/' + answer['result_id'], headers=headers)
                    result.raise_for_status()
                    gold = json.loads((gold_dir / f"{case['id']}-{index+1}.json").read_text(encoding='utf-8'))
                    record['passed'] = answer['status'] in ('ok', 'no_data') and compare_rows(gold['rows'], result_rows(result.json()), turn.get('ordered', False))
                    record.update(expected_rows=len(gold['rows']), actual_rows=len(result.json()['rows']))
                    record['gold_empty'] = not gold['rows'] or all(v in (None, 0) for row in gold['rows'] for v in row.values())
                elif turn['expected'] == 'clarification':
                    record['passed'] = actual['status'] == 'waiting_input' and calls == 0
                else:
                    record['passed'] = actual['status'] == 'succeeded' and calls == 0 and bool((actual.get('result') or {}).get('assistant_message'))
                with db.connect() as conn:
                    memory = conn.execute('SELECT * FROM session_memory WHERE session_id=%s', (sid,)).fetchone()
                    record['analysis_state'] = checkpoints.get(conn, memory['checkpoint_ref']) if memory else None
                    record['summary_through'] = memory['summary_through'] if memory else 0
                    record['summary'] = memory['summary'] if memory else None
                    record['compacted'] = record['summary_through'] > (before['summary_through'] if before else 0)
                    record['display_unit'] = recorded_graph.get('display_unit')
                    if 'expect_compaction' in turn:
                        valid = record['compacted'] == turn['expect_compaction']
                        if turn['expect_compaction']:
                            summary = record['summary'] or {}
                            valid = valid and set(summary) == {'goal', 'analysis_state', 'conclusions', 'open_questions'} and summary['analysis_state'] == previous_state
                        record['compaction_passed'] = valid
                        record['passed'] = record['passed'] and valid
                    if turn['expected'] == 'clarification':
                        record['state_unchanged'] = record['analysis_state'] == previous_state
                        record['passed'] = record['passed'] and record['state_unchanged']
                if turn.get('expected_display_unit'):
                    record['passed'] = record['passed'] and record['display_unit'] == turn['expected_display_unit']
                if turn.get('expected_preferences'):
                    saved = {m['key']: m['value_safe'] for m in Preferences(db).list(actor)}
                    record['preferences_passed'] = all(saved.get(k) == v for k, v in turn['expected_preferences'].items())
                    record['passed'] = record['passed'] and record['preferences_passed']
                if turn.get('reply'):
                    record['passed'] = record['passed'] and record['resumed_same_run']
                if actual['status'] == 'waiting_input':
                    pending = actual
                    if index + 1 == len(case['turns']) or not case['turns'][index+1].get('reply'):
                        client.post('/api/v1/runs/' + rid + '/cancel', headers=headers).raise_for_status()
                        worker.run_once()
                        pending = None
                else:
                    pending = None
            except Exception as exc:
                record.update(passed=False, error_type=type(exc).__name__)
                record.setdefault('error_code', 'EVAL_TURN_FAILED')
            record['duration_ms'] = round((time.perf_counter() - start) * 1000, 1)
            records.append(record)
            # Persist progress before the next provider call, even if a run is interrupted.
            progress = gold_dir.parents[1] / 'progress.json'
            progress.write_text(json.dumps(records, ensure_ascii=False, indent=2, default=str), encoding='utf-8')
            print(json.dumps({k: record[k] for k in ('conversation', 'turn', 'passed', 'duration_ms')}, ensure_ascii=False), flush=True)
    return records


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--snapshot', required=True)
    parser.add_argument('--materialize', action='store_true')
    parser.add_argument('--limit', type=int)
    parser.add_argument('--case-id', action='append')
    parser.add_argument('--economy', action='store_true', help='Use deterministic narration; planner and SQL still call the real model')
    parser.add_argument('--use-system-cost-limits', action='store_true',
                        help='Keep configured UC07 limits; approval waits are reported and cancelled, never auto-approved')
    parser.add_argument('--rescore-report', help='Correct column-order scoring using saved SQL; never calls the model')
    parser.add_argument('--suite', choices=SUITE_CASES, help='Acceptance rules for the selected case set')
    parser.add_argument('--cases', help='Override the fixture for the selected suite')
    parser.add_argument('--output', default='_local/artifacts/uc04')
    parser.add_argument('--gold-dir', type=Path, default=None, help='Existing gold directory; defaults to <output>/gold/<snapshot>')
    args = parser.parse_args()
    if Path(args.snapshot).name != args.snapshot or args.snapshot in ('.', '..'):
        parser.error('snapshot must be a single path component')
    settings, cost_policy = eval_cost_settings(Settings.read(),
        use_system_cost_limits=args.use_system_cost_limits)
    if args.economy:
        settings.values['UC04_NARRATION'] = 'deterministic'
    suite = args.suite or next((name for name, path in SUITE_CASES.items()
                               if args.cases and (ROOT / args.cases).resolve() == (ROOT / path).resolve()),
                              'conversations')
    source = ROOT / (args.cases or SUITE_CASES[suite])
    all_cases = [json.loads(line) for line in source.read_text(encoding='utf-8').splitlines() if line.strip()]
    cases = all_cases
    if args.case_id:
        if set(args.case_id) - {case['id'] for case in all_cases}:
            parser.error('Unknown case ID for UC04 suite')
        cases = [c for c in cases if c['id'] in args.case_id]
    cases = cases[:args.limit] if args.limit else cases
    output = Path(args.output) if Path(args.output).is_absolute() else ROOT / args.output
    if args.gold_dir is not None:
        gold_dir = args.gold_dir if args.gold_dir.is_absolute() else ROOT / args.gold_dir
    else:
        gold_dir = output / 'gold' / args.snapshot
    gold_dir.mkdir(parents=True, exist_ok=True)
    if args.materialize:
        with psycopg.connect(**settings.db_kwargs(business=True), row_factory=dict_row) as conn:
            for case in cases:
                for i, turn in enumerate(case['turns'], 1):
                    if turn.get('gold_sql'):
                        rows = json_value(conn.execute(turn['gold_sql']).fetchall())
                        scan_output(rows)
                        payload = {'snapshot': args.snapshot, 'sql_hash': hashlib.sha256(turn['gold_sql'].encode()).hexdigest(), 'rows': rows}
                        (gold_dir / f"{case['id']}-{i}.json").write_text(json.dumps(payload, ensure_ascii=False), encoding='utf-8')
        print('Gold materialized without model calls.')
        return
    if args.rescore_report:
        original = ROOT / args.rescore_report
        if json.loads(original.read_text(encoding='utf-8'))['snapshot'] != args.snapshot:
            parser.error('Report snapshot differs from the selected gold snapshot')
        report = rescore(settings, original, cases, gold_dir)
        score_suite(report, suite, all_cases)
        report['rescore_cost_policy'] = cost_policy
        path = output / ('rescored-' + original.name)
        path.write_text(json.dumps(report, ensure_ascii=False, indent=2, default=str), encoding='utf-8')
        print(f'Rescored: {path}; EX={report["followup_execution_accuracy"]}; model calls=0')
        return
    # Require every SQL gold before spending tokens or creating test state.
    for case in cases:
        for i, turn in enumerate(case['turns'], 1):
            if turn['expected'] == 'sql':
                path = gold_dir / f"{case['id']}-{i}.json"
                gold = json.loads(path.read_text(encoding='utf-8'))
                if gold['snapshot'] != args.snapshot or gold['sql_hash'] != hashlib.sha256(turn['gold_sql'].encode()).hexdigest():
                    parser.error('Gold no longer matches the suite; materialize again.')
    with disposable(settings) as db:
        records = run_suite(settings, db, cases, gold_dir)
    commit = subprocess.run(['git', 'rev-parse', 'HEAD'], cwd=ROOT, capture_output=True, text=True).stdout.strip()
    report = {'timestamp': datetime.now(timezone.utc).isoformat(), 'snapshot': args.snapshot,
              'model': settings.get('AGENT_MODEL'), 'commit': commit, 'cases': records,
              'narration': settings.get('UC04_NARRATION', 'model'),
              'cost_policy': cost_policy,
              'tokens': {k: sum(r.get('tokens', {}).get(k, 0) for r in records) for k in ('input_tokens', 'output_tokens', 'total_tokens')},
              'note': 'UC04 only; integration with other use cases is outside this eval.'}
    report['suite_fingerprint'] = suite_fingerprint(cases)
    report['evaluation_id'] = uuid4().hex
    score_suite(report, suite, all_cases)
    output.mkdir(parents=True, exist_ok=True)
    path = output / ('report-' + datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S') + '.json')
    path.write_text(json.dumps(report, ensure_ascii=False, indent=2, default=str), encoding='utf-8')
    print(f'Report: {path}; EX={report["followup_execution_accuracy"]}; complete={report["coverage_complete"]}')
    if records:
        publish(report, 'UC-04', settings)
    if not report.get('behavior_gate_passed', report['ex_gate_passed']):
        raise SystemExit(1)


if __name__ == '__main__':
    main()
