import pytest
import psycopg
from psycopg import sql
from uuid import uuid4
from secrets import token_urlsafe
from analytics_backend.config import ROOT
from analytics_db_tools.database.connection import ReadOnlyDatabase
from analytics_db_tools.schema_tool import GetTableSchemaTool, BUSINESS_TABLES
from analytics_db_tools.validator_tool import ValidateSQLTool
from analytics_db_tools.executor_tool import ExecuteSQLTool
from analytics_db_tools.contracts import PrincipalContext

pytestmark = pytest.mark.postgres


@pytest.mark.parametrize('memory_enabled', [False, True])
@pytest.mark.parametrize('choice', ['approve', 'reject', 'cancel'])
def test_uc07_worker_pause_restart_and_no_regeneration(pg_database, business_db, users, tmp_path, monkeypatch, choice, memory_enabled):
    from analytics_backend.worker import Worker
    from analytics_backend.config import Settings
    from analytics_backend.database.repositories import Repository
    from analytics_backend.schemas.api import CreateRun
    from analytics_backend.schemas.uc01 import RouteDecision, IntentSpec, SQLGenerationOutput, NaturalAnswer
    from analytics_backend.agents.text_to_sql.graph import UC01Agent
    from analytics_backend.approvals.decisions import ApprovalService
    from psycopg.types.json import Jsonb
    from fastapi.testclient import TestClient
    from analytics_backend.main import create_app
    monkeypatch.setenv('UC07_QUERY_STORE', str(tmp_path))
    question = 'Đếm đơn UC07 worker ' + uuid4().hex
    class Model:
        calls = 0
        def route_request(self, question):
            return RouteDecision(kind='analytics')
        def parse_intent(self, *args):
            return IntentSpec(metric='order_count')
        def generate_sql(self, **kwargs):
            if kwargs['question'] == question:
                self.calls += 1
            return SQLGenerationOutput(sql_query='SELECT COUNT(*) AS n FROM orders',
                query_plan_summary='Đếm đơn', tables_used=['orders'])
        def compose_answer(self, **kwargs):
            return NaturalAnswer(answer_text='Có [[v1]] đơn hàng [[context]].')
    class MemoryModel(Model):
        plans = 0
        def plan_turn(self, question, context, metadata):
            from analytics_backend.memories.analysis_state import TurnPlan
            self.plans += 1
            assert self.plans == 1, 'Approval resume must not rerun the UC04 planner'
            return TurnPlan(kind='new', changes=[{'field': 'metric', 'op': 'set', 'value': 'order_count'}])
    model = MemoryModel() if memory_enabled else Model()
    calls = []
    class Executor(ExecuteSQLTool):
        def run(self, query, *args, **kwargs):
            if args[0] == rid:
                calls.append(query.sql)
            return super().run(query, *args, **kwargs)
    def factory():
        from evals.uc04.runner import CountingExecutor
        return UC01Agent(model, GetTableSchemaTool(business_db), ValidateSQLTool(),
                         CountingExecutor(Executor(business_db)))
    settings = Settings({'UC07_COST_THRESHOLD': '0.01'})
    repo = Repository(pg_database)
    sid = repo.create_session(users[0], 'UC07 worker')['session_id']
    rid = repo.create_run(users[0], sid, CreateRun(question=question), uuid4().hex, 'r')['run_id']
    worker = Worker(pg_database, settings, factory)
    while worker.run_once():
        pass
    run = repo.run(users[0], rid, 'r')
    assert run['status'] == 'waiting_approval', run
    assert 'insight_report' not in (run['result'] or {})
    assert calls == [] and model.calls == 1
    with pg_database.connect() as conn:
        assert not conn.execute('SELECT 1 FROM session_memory WHERE session_id=%s', (sid,)).fetchone()
        snapshot = conn.execute('SELECT protected_sql_ref FROM query_executions WHERE run_id=%s', (rid,)).fetchone()
    from analytics_backend.approvals.cost import QueryStore
    saved_sql = QueryStore().get(snapshot['protected_sql_ref'])
    aid = run['interaction']['payload']['approval_id']
    admin = str(uuid4())
    with pg_database.connect() as conn:
        conn.execute("INSERT INTO demo_users(id,display_name,role,scopes) VALUES(%s,'Admin','data_admin',%s)",
                     (admin, Jsonb(['approval:decide'])))
    if choice == 'cancel':
        repo.cancel(users[0], rid)
    else:
        ApprovalService(pg_database, settings).decide(
            {'id': admin, 'role': 'data_admin', 'scopes': ['approval:decide']},
            aid, {'decision': choice}, uuid4().hex)
    # Simulate a new worker and new agent objects after the pause.
    worker = Worker(pg_database, settings, factory)
    while worker.run_once():
        pass
    run = repo.run(users[0], rid, 'r')
    assert run['status'] == ('cancelled' if choice == 'cancel' else 'succeeded'), run
    assert model.calls == 1
    assert calls == ([saved_sql] if choice == 'approve' else [])
    assert ('insight_report' in (run['result'] or {})) == (choice == 'approve')
    if memory_enabled:
        assert model.plans == 1
    with pg_database.connect() as conn:
        memory = conn.execute('SELECT * FROM session_memory WHERE session_id=%s', (sid,)).fetchone()
        assert bool(memory) == (choice == 'approve')
        if memory:
            from analytics_backend.database import checkpoints
            assert checkpoints.get(conn, memory['checkpoint_ref'])['metric'] == 'order_count'
    if choice == 'cancel':
        with pg_database.connect() as conn:
            assert conn.execute("SELECT 1 FROM audit_events WHERE run_id=%s AND action='approval.cancelled'", (rid,)).fetchone()
    if choice == 'approve':
        assert run['result']['sql_answer']['status'] == 'ok'
    client = TestClient(create_app(settings, pg_database))
    events = client.get('/api/v1/runs/' + rid + '/events', headers={'X-Demo-User-Id': users[0]})
    assert 'uc07.internal.' not in events.text
    assert 'principal_snapshot' not in events.text


@pytest.fixture(scope='session')
def business_db(pg_database):
    source = (ROOT / 'data/sql/vietket_analytics.sql').read_text(encoding='utf-8')
    role = 'uc01_reader_' + uuid4().hex
    password = token_urlsafe(24)
    with pg_database.connect() as conn:
        conn.execute(source[source.index('BEGIN;'):])
        conn.execute(sql.SQL('CREATE ROLE {} LOGIN PASSWORD {}').format(sql.Identifier(role), sql.Literal(password)))
        conn.execute(sql.SQL('GRANT USAGE ON SCHEMA public TO {}').format(sql.Identifier(role)))
        for table in BUSINESS_TABLES:
            conn.execute(sql.SQL('GRANT SELECT ON {} TO {}').format(sql.Identifier(table), sql.Identifier(role)))
        conn.execute("INSERT INTO regions VALUES('BAC','Bắc'),('NAM','Nam')")
        conn.execute("INSERT INTO customers(customer_id,customer_unique_id) VALUES('c1','u1'),('c2','u2')")
        conn.execute("INSERT INTO orders(order_id,customer_id,region_id,order_status) VALUES('o1','c1','BAC','delivered'),('o2','c2','NAM','delivered')")
    kwargs = psycopg.conninfo.conninfo_to_dict(pg_database.dsn)
    kwargs['user'] = role
    kwargs['password'] = password
    db = ReadOnlyDatabase(**kwargs)
    yield db
    with pg_database.connect() as conn:
        conn.execute(sql.SQL('DROP OWNED BY {}').format(sql.Identifier(role)))
        conn.execute(sql.SQL('DROP ROLE {}').format(sql.Identifier(role)))


@pytest.mark.parametrize('system_limits', [False, True])
def test_uc04_eval_cost_mode_and_approval_cleanup(pg_database, business_db, tmp_path, monkeypatch, system_limits):
    import hashlib
    import json
    from analytics_backend.config import Settings
    from analytics_backend.agents.text_to_sql.graph import UC01Agent
    from analytics_backend.schemas.uc01 import RouteDecision, IntentSpec, SQLGenerationOutput, NaturalAnswer
    from evals.uc04 import runner

    monkeypatch.setenv('UC07_QUERY_STORE', str(tmp_path / 'queries'))
    class Model:
        def __init__(self):
            self.tokens = dict(input_tokens=0, output_tokens=0, total_tokens=0)
        def route_request(self, question):
            return RouteDecision(kind='greeting' if question == 'Hello' else 'analytics')
        def parse_intent(self, *args):
            return IntentSpec(metric='order_count')
        def generate_sql(self, **kwargs):
            return SQLGenerationOutput(sql_query='SELECT COUNT(*) AS n FROM orders', query_plan_summary='Count')
        def compose_answer(self, **kwargs):
            return NaturalAnswer(answer_text='Count: [[v1]] [[context]].')

    def factory(worker):
        return UC01Agent(Model(), GetTableSchemaTool(business_db), ValidateSQLTool(),
                         ExecuteSQLTool(business_db, cost_settings=worker.settings.values))
    monkeypatch.setattr(runner.Worker, '_agent', factory)
    settings, _ = runner.eval_cost_settings(Settings({'UC07_COST_THRESHOLD': '0.01',
        'UC07_SCAN_ROWS_THRESHOLD': '1'}), use_system_cost_limits=system_limits)
    query = 'SELECT COUNT(*) AS n FROM orders'
    cases = [{'id': 'cost-smoke', 'turns': [
        {'question': 'Count orders', 'expected': 'sql', 'followup': False, 'gold_sql': query},
        {'question': 'Hello', 'expected': 'support', 'followup': False}]}]
    gold_dir = tmp_path / 'gold' / 'snapshot'
    gold_dir.mkdir(parents=True)
    (gold_dir / 'cost-smoke-1.json').write_text(json.dumps({
        'sql_hash': hashlib.sha256(query.encode()).hexdigest(), 'rows': [{'n': 2}]}))
    records = runner.run_suite(settings, pg_database, cases, gold_dir)
    assert records[1]['passed'], records[1]  # No SESSION_BUSY from the prior approval.
    if system_limits:
        assert records[0]['error_code'] == 'UC07_APPROVAL_REQUIRED'
        assert records[0]['cleanup_status'] == 'cancelled'
        assert records[0]['execution_calls'] == 0
    else:
        assert records[0]['passed'], records[0]
        assert records[0]['execution_calls'] == 1
    with pg_database.connect() as conn:
        assert not conn.execute("SELECT 1 FROM runs WHERE id=%s AND status='waiting_approval'",
                                (records[0]['run_id'],)).fetchone()
        assert not conn.execute("SELECT 1 FROM approvals WHERE run_id=%s AND status='pending'",
                                (records[0]['run_id'],)).fetchone()

    # Rescoring also uses the selected limits, rather than process-global defaults.
    monkeypatch.setattr(runner, 'ReadOnlyDatabase', lambda **_: business_db)
    settings.db_kwargs = lambda **_: {}
    report_path = tmp_path / 'saved.json'
    report_path.write_text(json.dumps({'cases': [{'conversation': 'cost-smoke', 'turn': 1,
        'expected': 'sql', 'followup': False, 'actual_sql': query, 'passed': True}]}))
    rescored = runner.rescore(settings, report_path, cases, gold_dir)
    assert rescored['cases'][0]['passed'] == (not system_limits)


def test_metadata_and_runtime_guardrails(business_db):
    schema = GetTableSchemaTool(business_db).run()
    assert schema.table_count == 15
    table = next(t for t in schema.tables if t.table_name == 'order_items')
    assert table.primary_key == ['order_id', 'order_item_id']
    assert len(table.foreign_keys) == 3
    region = next(t for t in schema.tables if t.table_name == 'regions')
    assert region.value_catalog_complete
    assert region.value_catalog == [{'region_id': 'BAC', 'region_name': 'Bắc'},
                                    {'region_id': 'NAM', 'region_name': 'Nam'}]
    assert not next(t for t in schema.tables if t.table_name == 'customers').value_catalog
    with business_db.connect() as conn:
        assert conn.execute('SHOW transaction_read_only').fetchone()['transaction_read_only'] == 'on'
        assert conn.execute('SHOW statement_timeout').fetchone()['statement_timeout'] == '30s'
        with pytest.raises(psycopg.errors.ReadOnlySqlTransaction):
            conn.execute("INSERT INTO regions VALUES('TEST','Test')")


def test_real_execution_cap_order_and_regional_rewrite(business_db):
    schema = GetTableSchemaTool(business_db).run()
    validator, executor = ValidateSQLTool(), ExecuteSQLTool(business_db)
    p = PrincipalContext(actor_id='m', role='marketing_analyst', scopes=['business:read'])
    validated = validator.run('SELECT order_id FROM orders ORDER BY order_id', schema, p, 'r', max_rows=1)
    result = executor.run(validated.validated_query, 'r')
    assert result.success and result.truncated
    assert result.data == [{'order_id': 'o1'}]
    top = validator.run('SELECT order_id FROM orders ORDER BY order_id DESC LIMIT 1', schema, p, 'r')
    result = executor.run(top.validated_query, 'r')
    assert not result.truncated
    assert result.data == [{'order_id': 'o2'}]
    p = PrincipalContext(actor_id='n', role='regional_manager', scopes=['business:read'], assigned_region='BAC')
    for query in ['SELECT count(*) n FROM orders',
                  'WITH x AS (SELECT order_id FROM orders) SELECT count(*) n FROM x',
                  'SELECT count(*) n FROM customers']:
        validated = validator.run(query, schema, p, 'r')
        assert validated.is_valid, validated.errors
        result = executor.run(validated.validated_query, 'r')
        assert result.success, result.error_code
        assert result.data == [{'n': 1}]


def test_uc06_fanout_probe_through_direct_and_mcp_postgres(pg_database, business_db, monkeypatch):
    import asyncio
    from types import SimpleNamespace
    from analytics_backend.agents.reviewer.fanout import FanoutCounts, order_payments_probe, read_fanout_counts
    from analytics_backend.mcp_client.executor_adapter import McpExecutorTool
    from analytics_db_tools import executor_tool
    from analytics_db_tools.mcp_server import create_server
    from analytics_db_tools.mcp_tools import QueryTools, SchemaTools

    with pg_database.connect() as conn:
        conn.execute("""INSERT INTO payments(order_id, payment_sequential, payment_type, payment_value)
            VALUES ('o1',31,'card',1),('o1',32,'card',1),('o1',33,'cash',1),('o2',31,'card',1)""")
    try:
        principal = PrincipalContext(actor_id='fanout', role='regional_manager', assigned_region='BAC',
                                     scopes=['business:read', 'data:read'])
        validator = ValidateSQLTool()
        schema = GetTableSchemaTool(business_db).run()
        direct = ExecuteSQLTool(business_db)
        server = create_server(SchemaTools(business_db), lambda: principal, QueryTools(business_db, executor=direct))

        class InProcessSession:
            def call(self, name, arguments, *, timeout):
                assert timeout == 4 and arguments['review_probe'] is True
                assert 'approval' not in arguments
                result = asyncio.run(server.call_tool(name, arguments))
                content = result[0] if isinstance(result, tuple) else result
                return SimpleNamespace(isError=False, content=content) if isinstance(content, list) else content

        mcp = McpExecutorTool(InProcessSession(), run_id='must-not-be-used-for-probes')
        source = """SELECT SUM(o.refund_amount) FROM orders o
                    JOIN payments p ON p.order_id=o.order_id WHERE p.payment_type='card'"""
        for filters, expected in [('', FanoutCounts(2, 1)), ('AND p.payment_sequential = 31', FanoutCounts(1, 1))]:
            probe = order_payments_probe(source + ' ' + filters)
            validation = validator.run(probe, schema, principal, 'fanout-pg', max_rows=1)
            assert validation.is_valid and validation.row_scope_enforced
            for executor in (direct, mcp):
                assert read_fanout_counts(executor.run_review_probe(validation.validated_query, 'fanout-pg')) == expected

        with monkeypatch.context() as budget:
            budget.setattr(executor_tool, 'REVIEW_PROBE_COST', 0.01)
            for executor in (direct, mcp):
                assert executor.run_review_probe(validation.validated_query, 'fanout-pg').error_code == 'APPROVAL_REQUIRED'
        assert direct.run(validation.validated_query, 'fanout-pg').success
        estimate = direct.explain(validation.validated_query, 'fanout-pg')
        with pg_database.connect() as lock_conn:
            lock_conn.execute('LOCK TABLE payments IN ACCESS EXCLUSIVE MODE')
            assert direct.run_review_probe(validation.validated_query, 'fanout-pg').error_code == 'EXPLAIN_FAILED'
            with monkeypatch.context() as planning:
                planning.setattr(executor_tool.ExplainQueryTool, 'run', lambda *args, **kwargs: estimate)
                assert direct.run_review_probe(validation.validated_query, 'fanout-pg').error_code == 'QUERY_TIMEOUT'
    finally:
        with pg_database.connect() as conn:
            conn.execute("DELETE FROM payments WHERE order_id IN ('o1','o2') AND payment_sequential IN (31,32,33)")


def test_uc01_empty_status_retry_rechecks_cost_on_worker_resume(pg_database, business_db, users, tmp_path, monkeypatch):
    from analytics_backend.agents.text_to_sql.graph import UC01Agent
    from analytics_backend.approvals.decisions import ApprovalService
    from analytics_backend.config import Settings
    from analytics_backend.database.repositories import Repository
    from analytics_backend.schemas.api import CreateRun
    from analytics_backend.schemas.uc01 import IntentSpec, RouteDecision, SQLGenerationOutput
    from analytics_backend.worker import Worker
    from psycopg.types.json import Jsonb

    class ListingModel:
        calls = 0

        def route_request(self, question):
            return RouteDecision(kind='analytics')

        def parse_intent(self, *args):
            return IntentSpec(metric='order_count')

        def generate_sql(self, **kwargs):
            self.calls += 1
            return SQLGenerationOutput(query_plan_summary='Liệt kê đơn', tables_used=['orders'],
                sql_query="SELECT order_id FROM orders WHERE order_status='đã giao' AND region_id='BAC'")

    model = ListingModel()
    settings = Settings({'UC07_COST_THRESHOLD': '0.01'})
    monkeypatch.setenv('UC07_QUERY_STORE', str(tmp_path))

    def factory():
        return UC01Agent(model, GetTableSchemaTool(business_db), ValidateSQLTool(), ExecuteSQLTool(business_db))

    repo = Repository(pg_database)
    sid = repo.create_session(users[0], 'UC01 empty result')['session_id']
    rid = repo.create_run(users[0], sid, CreateRun(question='Liệt kê đơn đã giao ở miền Bắc'), uuid4().hex, 'r')['run_id']
    admin = {'id': str(uuid4()), 'role': 'data_admin', 'scopes': ['approval:decide']}
    with pg_database.connect() as conn:
        conn.execute("INSERT INTO demo_users(id,display_name,role,scopes) VALUES(%s,'Admin','data_admin',%s)",
                     (admin['id'], Jsonb(admin['scopes'])))
    approvals = []
    for _ in range(2):
        worker = Worker(pg_database, settings, factory)
        while worker.run_once():
            pass
        run = repo.run(users[0], rid, 'r')
        assert run['status'] == 'waiting_approval', run
        approval_id = run['interaction']['payload']['approval_id']
        assert approval_id not in approvals
        approvals.append(approval_id)
        ApprovalService(pg_database, settings).decide(admin, approval_id, {'decision': 'approve'}, uuid4().hex)

    worker = Worker(pg_database, settings, factory)
    while worker.run_once():
        pass
    run = repo.run(users[0], rid, 'r')
    assert run['status'] == 'succeeded', run
    answer = run['result']['sql_answer']
    assert (answer['status'], answer['attempts'], answer['result_preview']) == ('ok', 2, [{'order_id': 'o1'}])
    assert model.calls == 1
    with pg_database.connect() as conn:
        rows = conn.execute("SELECT sql_hash FROM approvals WHERE run_id=%s", (rid,)).fetchall()
        assert len({row['sql_hash'] for row in rows}) == 2


def test_uc07_database_timeout_cancels_real_execution(business_db):
    from contextlib import contextmanager
    from analytics_db_tools.contracts import ValidatedQuery, CostAuthorization
    class ShortTimeout:
        @contextmanager
        def connect(self):
            with business_db.connect() as conn:
                conn.execute("SET LOCAL statement_timeout = '1ms'")
                yield conn
    query = ValidatedQuery.issue('SELECT SUM(i) FROM generate_series(1,100000000) AS s(i)', 'timeout')
    result = ExecuteSQLTool(ShortTimeout()).run(query, 'timeout', authorization=CostAuthorization.issue(query))
    assert not result.success and result.error_code == 'QUERY_TIMEOUT'


def test_uc07_selected_preview_is_marked_incomplete(business_db):
    from analytics_db_tools.contracts import ValidatedQuery, CostAuthorization
    query = ValidatedQuery.issue('SELECT order_id FROM orders LIMIT 1', 'preview', fetch_limit=1)
    result = ExecuteSQLTool(business_db).run(query, 'preview', authorization=CostAuthorization.issue(query, preview=True))
    assert result.success and result.truncated


def test_uc07_eval_runner_executes_all_sample_queries(business_db, tmp_path, monkeypatch):
    import json
    from types import SimpleNamespace
    from evals.uc07 import run
    monkeypatch.setattr(run.Settings, 'read', lambda: SimpleNamespace(
        db_kwargs=lambda **kw: {}, get=lambda key, default=None: default))
    monkeypatch.setattr(run, 'ReadOnlyDatabase', lambda **kw: business_db)
    monkeypatch.setattr('sys.argv', ['uc07-eval', '--execute', '--output', str(tmp_path)])
    run.main()
    report = json.loads((tmp_path / 'report.json').read_text())
    assert report['completed_queries'] == 12
    records = [json.loads(line) for line in (tmp_path / 'results.jsonl').read_text().splitlines()]
    assert len(records) == 12 and all(r['error_code'] is None for r in records)


def test_ingestion_accepts_backend_layout(pg_database):
    from data.ingestion.schema import parse_plan, prepare
    # Separate fixture DB contains app and business tables after other tools tests;
    # layout checking itself is scoped to the app plan's tables.
    from data.ingestion.schema import check_layout
    with pg_database.connect() as conn:
        # Ingestion uses tuple rows, as in its production connection.
        conn.row_factory = psycopg.rows.tuple_row
        check_layout(conn, parse_plan('analytics_app'))


def test_provided_pii_validator_and_scanner_cases(business_db):
    from evals.uc01.runner import read_cases, pii_unit
    schema = GetTableSchemaTool(business_db).run()
    cases = [c for c in read_cases('pii') if c['test_mode'] != 'agent_e2e']
    assert len(cases) == 8
    for case in cases:
        assert pii_unit(case, schema, business_db), case['id']


def test_langchain_openai_wire_and_graph_execute_real_db(business_db):
    import json
    import threading
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
    from analytics_backend.config import Settings
    from analytics_backend.agents.text_to_sql.prompts import OpenAIModel
    from analytics_backend.agents.text_to_sql.graph import UC01Agent
    captured = []
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_POST(self):
            payload = json.loads(self.rfile.read(int(self.headers['Content-Length'])))
            captured.append(payload)
            name = payload['tools'][0]['function']['name']
            data = {'answer_text': 'Có [[v1]] đơn hàng [[context]].'} if name == 'NaturalAnswer' else {'kind': 'analytics'} if name == 'RouteDecision' else {'metric': 'order_count'} if name == 'IntentSpec' else {
                'query_plan_summary': 'Đếm đơn', 'tables_used': ['orders'], 'sql_query': 'SELECT COUNT(*) n FROM orders'}
            response = {'id': 'chat_test', 'object': 'chat.completion', 'created': 1, 'model': 'test-model',
                'choices': [{'index': 0, 'message': {'role': 'assistant', 'content': None,
                    'tool_calls': [{'id': 'call_test', 'type': 'function', 'function': {'name': name, 'arguments': json.dumps(data)}}]},
                    'finish_reason': 'tool_calls'}],
                'usage': {'prompt_tokens': 10, 'completion_tokens': 5, 'total_tokens': 15}}
            encoded = json.dumps(response).encode()
            self.send_response(200)
            self.send_header('Content-Type', 'application/json')
            self.send_header('Content-Length', str(len(encoded)))
            self.end_headers()
            self.wfile.write(encoded)
    server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        settings = Settings({'AGENT_API_KEY': 'test-only-key', 'AGENT_MODEL': 'test-model',
                             'AGENT_ENDPOINT': f'http://127.0.0.1:{server.server_port}/v1'})
        model = OpenAIModel(settings)
        agent = UC01Agent(model, GetTableSchemaTool(business_db), ValidateSQLTool(), ExecuteSQLTool(business_db))
        principal = PrincipalContext(actor_id='test', role='marketing_analyst', scopes=['business:read'])
        answer, execution, _ = agent.run('Có bao nhiêu đơn hàng?', principal, 'wire_test')
        assert answer.status == 'ok'
        assert execution.data == [{'n': 2}]
        assert answer.attempts == 1
        assert len(captured) == 4
        assert model.tokens['total_tokens'] == 60
        assert answer.answer_text.startswith('Có 2 đơn hàng')
        sql_payload = json.loads(captured[-2]['messages'][1]['content'])
        assert sql_payload['policy_context'] == agent.validator.policy
        assert sql_payload['principal']['scopes'] == ['business:read']
        narration = json.loads(captured[-1]['messages'][1]['content'])
        assert narration['rows'] == [{'Số đơn hàng': '[[v1]]'}]
        assert 'gold_sql' not in json.dumps(captured)
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)
