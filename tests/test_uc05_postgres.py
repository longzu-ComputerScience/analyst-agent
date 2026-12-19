"""UC-05 through the real API, worker queue and checkpoint store (disposable app DB).

Business data comes from the offline fake executor so the test is deterministic;
the full worker path (lease, plan checkpoint, waiting_input, resume) is real.
"""
from uuid import uuid4
import pytest
from fastapi.testclient import TestClient
from psycopg.types.json import Jsonb
from analytics_backend.config import Settings
from analytics_backend.main import create_app
from analytics_backend.worker import Worker
from analytics_db_tools.validator_tool import ValidateSQLTool
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'backend' / 'tests'))
from test_uc05_root_cause import FakeExecutor, schema  # noqa: E402  shared offline fakes

pytestmark = pytest.mark.postgres


class FakeExecutorWithCancel(FakeExecutor):
    def cancel(self):
        pass


class Agent:
    def __init__(self, executor):
        self.executor = executor
        self.validator = ValidateSQLTool()
        self.schema_tool = type('S', (), {'run': staticmethod(schema)})()
        self.approvals = None


@pytest.fixture
def actors(pg_database):
    ids = {'manager': str(uuid4()), 'marketing': str(uuid4())}
    with pg_database.connect() as conn:
        conn.execute("""INSERT INTO demo_users(id,display_name,role,region_scope,scopes)
            VALUES(%s,'QL Trung','regional_manager','TRUNG',%s)""", (ids['manager'], Jsonb(['business:read'])))
        conn.execute("""INSERT INTO demo_users(id,display_name,role,scopes)
            VALUES(%s,'Marketing','marketing_analyst',%s)""", (ids['marketing'], Jsonb(['business:read'])))
    return ids


def client_for(pg_database):
    return TestClient(create_app(Settings({}), pg_database))


def start(client, user, options=None, question='Vì sao số đơn tháng 6/2026 giảm so với tháng 5?'):
    headers = {'X-Demo-User-Id': user}
    sid = client.post('/api/v1/sessions', headers=headers, json={'title': 'UC05'}).json()['session_id']
    body = {'question': question, 'mode': 'root_cause', 'options': options or {}}
    created = client.post(f'/api/v1/sessions/{sid}/runs', json=body,
                          headers={**headers, 'Idempotency-Key': uuid4().hex})
    assert created.status_code in (200, 201, 202), created.text
    return created.json()['run_id'], headers


def test_plan_review_edit_and_permission_guard(pg_database, actors):
    client = client_for(pg_database)
    rid, headers = start(client, actors['manager'])
    executor = FakeExecutorWithCancel()
    worker = Worker(pg_database, Settings({}), agent_factory=lambda: Agent(executor))
    assert worker.run_once()
    run = client.get(f'/api/v1/runs/{rid}', headers=headers).json()
    assert run['status'] == 'waiting_input' and run['interaction']['kind'] == 'plan_review'
    payload = run['interaction']['payload']
    assert 'region' not in payload['allowed_dimensions']
    assert [s['dimension'] for s in payload['steps']] == ['channel', 'promotion', 'category', 'product']
    iid = run['interaction']['interaction_id']
    denied = client.post(f'/api/v1/runs/{rid}/inputs', headers=headers,
                         json={'interaction_id': iid, 'plan_patch': {'dimensions': ['region', 'channel']}})
    assert denied.status_code == 422 and denied.json()['error']['code'] == 'PLAN_DIMENSION_NOT_ALLOWED'
    ok = client.post(f'/api/v1/runs/{rid}/inputs', headers=headers,
                     json={'interaction_id': iid, 'plan_patch': {'dimensions': ['channel', 'category', 'product']}})
    assert ok.status_code == 202, ok.text
    assert worker.run_once()
    run = client.get(f'/api/v1/runs/{rid}', headers=headers).json()
    assert run['status'] == 'succeeded', run
    result = run['result']['root_cause']
    assert [s['dimension'] for s in result['steps']] == ['channel', 'category', 'product']
    assert result['plan']['edited_by_user'] is True
    assert [(c['dimension'], c['value']) for c in result['causal_path']] == [('channel', 'CH001'), ('category', 'Đồ gia dụng')]
    assert result['reconciliation']['passed']
    assert not any(d == 'promotion' for d, _ in executor.calls)
    with pg_database.connect() as conn:
        assert conn.execute("SELECT 1 FROM audit_events WHERE run_id=%s AND action='plan.edited'", (rid,)).fetchone()


def test_crash_after_step_two_then_resume_from_checkpoint(pg_database, actors):
    from analytics_backend.agents.root_cause.engine import SimulatedCrash
    client = client_for(pg_database)
    rid, headers = start(client, actors['manager'], {'auto_approve_plan': True})
    first = FakeExecutorWithCancel()
    crashing = Worker(pg_database, Settings({'APP_ENV': 'test', 'UC05_CRASH_AFTER_STEP': '2'}),
                      agent_factory=lambda: Agent(first))
    with pytest.raises(SimulatedCrash):
        crashing.run_once()
    with pg_database.connect() as conn:
        job = conn.execute('SELECT * FROM run_jobs WHERE run_id=%s', (rid,)).fetchone()
        assert job['state'] == 'claimed'          # the process died holding the lease
        conn.execute("UPDATE run_jobs SET lease_until=now()-interval '1 second' WHERE id=%s", (job['id'],))
    steps = client.get(f'/api/v1/runs/{rid}', headers=headers).json()['plan']
    assert [s['status'] for s in steps] == ['done', 'done', 'todo', 'todo']
    second = FakeExecutorWithCancel()
    assert Worker(pg_database, Settings({}), agent_factory=lambda: Agent(second)).run_once()
    run = client.get(f'/api/v1/runs/{rid}', headers=headers).json()
    assert run['status'] == 'succeeded', run
    before = {fp for kind, fp in first.calls if kind not in ('ctx',)}
    after = {fp for kind, fp in second.calls}
    assert not before & after                     # no completed query was executed again
    assert [d for d, _ in second.calls if d not in ('ctx', 'totals')] == ['category', 'product']
    assert run['result']['root_cause']['causal_path'][-1]['value'] == 'Đồ gia dụng'


def test_root_cause_options_are_whitelisted(pg_database, actors):
    client = client_for(pg_database)
    headers = {'X-Demo-User-Id': actors['marketing']}
    sid = client.post('/api/v1/sessions', headers=headers, json={'title': 'UC05'}).json()['session_id']
    for options in ({'max_queries': 50}, {'sql': 'SELECT 1'}, {'max_depth': 0}):
        bad = client.post(f'/api/v1/sessions/{sid}/runs', headers={**headers, 'Idempotency-Key': uuid4().hex},
                          json={'question': 'Vì sao số đơn tháng 6/2026 giảm?', 'mode': 'root_cause', 'options': options})
        assert bad.status_code == 422


class ExpensiveCategoryExecutor(FakeExecutorWithCancel):
    """The category breakdown is over the UC-07 cost threshold; it runs only with an authorization."""
    def explain(self, query, request_id):
        expensive = "COALESCE(oi.category, 'unknown') AS segment" in (query.source_sql or '')
        return dict(total_cost=1e9 if expensive else 10, estimated_rows=10, max_scan_rows=10, max_join_rows=0,
                    has_cartesian_join=False)

    def run(self, query, request_id, masked_columns=None, authorization=None):
        if self.explain(query, request_id)['total_cost'] > 1e6:
            if authorization is None:
                self.calls.append(('needs_approval', query.fingerprint))
                from analytics_db_tools.contracts import ExecutionResult
                return ExecutionResult(error_code='APPROVAL_REQUIRED')
            assert authorization.verify(query)
        return super().run(query, request_id, masked_columns, authorization)


def test_expensive_step_waits_for_uc07_approval_then_resumes_that_step(pg_database, actors, tmp_path):
    admin = str(uuid4())
    with pg_database.connect() as conn:
        conn.execute("INSERT INTO demo_users(id,display_name,role,scopes) VALUES(%s,'Admin','data_admin',%s)",
                     (admin, Jsonb(['approval:decide'])))
    settings = Settings({'UC07_QUERY_STORE': str(tmp_path)})
    client = TestClient(create_app(settings, pg_database))
    rid, headers = start(client, actors['manager'], {'auto_approve_plan': True})
    executor = ExpensiveCategoryExecutor()
    worker = Worker(pg_database, settings, agent_factory=lambda: Agent(executor))
    assert worker.run_once()
    run = client.get(f'/api/v1/runs/{rid}', headers=headers).json()
    assert run['status'] == 'waiting_approval' and run['interaction']['kind'] == 'approval'
    assert [s['status'] for s in run['plan']] == ['done', 'done', 'doing', 'todo']
    approval = run['interaction']['payload']['approval_id']
    decided = client.post(f'/api/v1/approvals/{approval}/decision', json={'decision': 'approve'},
                          headers={'X-Demo-User-Id': admin, 'Idempotency-Key': uuid4().hex})
    assert decided.status_code == 202, decided.text
    calls_before = list(executor.calls)
    assert worker.run_once()
    run = client.get(f'/api/v1/runs/{rid}', headers=headers).json()
    assert run['status'] == 'succeeded', run
    resumed = [d for d, _ in executor.calls[len(calls_before):] if d in ('channel', 'promotion', 'category', 'product')]
    assert resumed == ['category', 'product']     # channel/promotion were not executed again
    assert run['result']['root_cause']['causal_path'][-1]['value'] == 'Đồ gia dụng'
