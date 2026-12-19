from uuid import uuid4
from concurrent.futures import ThreadPoolExecutor
import pytest
from fastapi.testclient import TestClient
from psycopg.types.json import Jsonb
from analytics_backend.config import Settings
from analytics_backend.main import create_app
from analytics_backend.database.repositories import Repository
from analytics_backend.schemas.api import CreateRun
from analytics_backend.services.errors import ApiError
from analytics_db_tools.contracts import PrincipalContext

pytestmark = pytest.mark.postgres


@pytest.fixture
def approval_context(pg_database, users, tmp_path):
    from analytics_backend.approvals.decisions import ApprovalService
    from analytics_backend.approvals.cost import QueryStore
    admin = str(uuid4())
    with pg_database.connect() as conn:
        conn.execute("INSERT INTO demo_users(id,display_name,role,scopes) VALUES(%s,'Admin','data_admin',%s)",
                     (admin, Jsonb(['approval:decide'])))
    repo = Repository(pg_database)
    sid = repo.create_session(users[0], 'UC07')['session_id']
    rid = repo.create_run(users[0], sid, CreateRun(question='Đếm đơn'), uuid4().hex, 'req')['run_id']
    with pg_database.connect() as conn:
        conn.execute("UPDATE runs SET status='running' WHERE id=%s", (rid,))
    service = ApprovalService(pg_database, Settings({}), QueryStore(tmp_path))
    principal = PrincipalContext(actor_id=users[0], role='marketing_analyst', scopes=['business:read','data:read'])
    return service, rid, principal, admin


def test_real_approval_api_idempotency_and_resume(pg_database, users, approval_context):
    from analytics_db_tools.contracts import ValidatedQuery
    from analytics_backend.approvals.cost import ApprovalPaused
    service, rid, principal, admin = approval_context
    sql = 'SELECT COUNT(*) AS n FROM orders LIMIT 1001'
    q = ValidatedQuery.issue(sql, rid)
    estimate = dict(total_cost=90000, estimated_rows=1, max_scan_rows=2000000, max_join_rows=0, has_cartesian_join=False)
    with pytest.raises(ApprovalPaused):
        service.authorize(q, rid, principal, estimate, sql)
    app = create_app(Settings({}), pg_database)
    client = TestClient(app)
    headers = {'X-Demo-User-Id': admin, 'Idempotency-Key': uuid4().hex}
    assert client.get('/api/v1/approvals', headers={'X-Demo-User-Id': users[0]}).status_code == 403
    listed = client.get('/api/v1/approvals', headers=headers).json()['items']
    item = next(a for a in listed if a['run_id'] == rid)
    assert item['status'] == 'pending'
    body = {'decision': 'approve'}
    path = '/api/v1/approvals/' + item['approval_id'] + '/decision'
    first = client.post(path, headers=headers, json=body)
    assert first.status_code == 202, first.text
    assert client.post(path, headers=headers, json=body).json() == first.json()
    assert client.post(path, headers=headers, json={'decision': 'reject'}).status_code == 409
    assert service.resume_sql(rid, principal) == sql
    assert service.authorize(q, rid, principal, estimate, sql).verify(q)
    with pg_database.connect() as conn:
        assert conn.execute("SELECT count(*) n FROM run_jobs WHERE run_id=%s AND operation='resume'", (rid,)).fetchone()['n'] == 1
        assert conn.execute("SELECT 1 FROM audit_events WHERE run_id=%s AND action='approval.decided'", (rid,)).fetchone()


def test_event_checkpoint_survives_new_saver(pg_database, approval_context):
    from analytics_backend.approvals.checkpoints import EventCheckpointer
    from analytics_backend.approvals.cost import approval_graph
    from langgraph.types import Command
    _, rid, _, _ = approval_context
    config = {'configurable': {'thread_id': rid}}
    first = approval_graph(EventCheckpointer(pg_database)).invoke({'approval_id': 'a', 'query_ref': 'q'}, config)
    assert first['__interrupt__']
    second = approval_graph(EventCheckpointer(pg_database)).invoke(Command(resume={'approval_id': 'a'}), config)
    assert second['resumed'] and second['query_ref'] == 'q'


def test_only_one_decision_wins(pg_database, approval_context):
    from analytics_db_tools.contracts import ValidatedQuery
    from analytics_backend.approvals.cost import ApprovalPaused
    service, rid, principal, admin = approval_context
    sql = 'SELECT COUNT(*) FROM orders LIMIT 1001'
    with pytest.raises(ApprovalPaused):
        service.authorize(ValidatedQuery.issue(sql, rid), rid, principal,
            dict(total_cost=90000, estimated_rows=1, max_scan_rows=2000000, max_join_rows=0, has_cartesian_join=False), sql)
    a = next(x for x in service.list({'id': admin, 'role': 'data_admin', 'scopes': ['approval:decide']}) if x['run_id'] == rid)
    def decide(choice):
        try:
            return service.decide({'id': admin, 'role': 'data_admin', 'scopes': ['approval:decide']},
                a['approval_id'], {'decision': choice}, uuid4().hex)
        except ApiError as error:
            return error.status
    with ThreadPoolExecutor(2) as pool:
        results = list(pool.map(decide, ['approve', 'reject']))
    assert sum(isinstance(x, dict) for x in results) == 1
    assert 409 in results


def test_alternative_runs_only_selected_snapshot(approval_context):
    from analytics_db_tools.contracts import ValidatedQuery
    from analytics_backend.approvals.cost import ApprovalPaused
    service, rid, principal, admin = approval_context
    sql = 'SELECT order_id FROM orders LIMIT 1001'
    alt = 'SELECT order_id FROM orders LIMIT 100'
    estimate = dict(total_cost=90000, estimated_rows=1001, max_scan_rows=2000000, max_join_rows=0, has_cartesian_join=False)
    cheap = {**estimate, 'total_cost': 100, 'estimated_rows': 100}
    with pytest.raises(ApprovalPaused):
        service.authorize(ValidatedQuery.issue(sql, rid), rid, principal, estimate, sql,
                          [(ValidatedQuery.issue(alt, rid), alt, cheap)])
    user = {'id': admin, 'role': 'data_admin', 'scopes': ['approval:decide']}
    item = next(a for a in service.list(user) if a['run_id'] == rid)
    selected = item['alternatives'][0]['alternative_id']
    service.decide(user, item['approval_id'], {'decision': 'use_alternative', 'alternative_id': selected}, uuid4().hex)
    assert service.resume_sql(rid, principal) == alt
    query = ValidatedQuery.issue(alt, rid)
    assert service.authorize(query, rid, principal, cheap, alt).verify(query)


def test_scope_change_before_resume_fails_closed(pg_database, approval_context):
    from analytics_db_tools.contracts import ValidatedQuery, ToolError
    from analytics_backend.approvals.cost import ApprovalPaused
    service, rid, principal, admin = approval_context
    sql = 'SELECT COUNT(*) FROM orders LIMIT 1001'
    estimate = dict(total_cost=90000, estimated_rows=1, max_scan_rows=2000000, max_join_rows=0, has_cartesian_join=False)
    with pytest.raises(ApprovalPaused):
        service.authorize(ValidatedQuery.issue(sql, rid), rid, principal, estimate, sql)
    user = {'id': admin, 'role': 'data_admin', 'scopes': ['approval:decide']}
    item = next(a for a in service.list(user) if a['run_id'] == rid)
    service.decide(user, item['approval_id'], {'decision': 'approve'}, uuid4().hex)
    changed = principal.model_copy(update={'scopes': []})
    with pytest.raises(ToolError) as error:
        service.resume_sql(rid, changed)
    assert error.value.code == 'PERMISSION_DENIED'


def test_policy_change_invalidates_approval(approval_context):
    from analytics_db_tools.contracts import ValidatedQuery, ToolError
    from analytics_backend.approvals.cost import ApprovalPaused
    service, rid, principal, admin = approval_context
    sql = 'SELECT COUNT(*) FROM orders LIMIT 1001'
    estimate = dict(total_cost=90000, estimated_rows=1, max_scan_rows=2000000, max_join_rows=0, has_cartesian_join=False)
    with pytest.raises(ApprovalPaused):
        service.authorize(ValidatedQuery.issue(sql, rid), rid, principal, estimate, sql)
    user = {'id': admin, 'role': 'data_admin', 'scopes': ['approval:decide']}
    item = next(a for a in service.list(user) if a['run_id'] == rid)
    service.decide(user, item['approval_id'], {'decision': 'approve'}, uuid4().hex)
    service.policy_version = 'changed'
    with pytest.raises(ToolError) as error:
        service.resume_sql(rid, principal)
    assert error.value.code == 'POLICY_CHANGED'


def test_selected_alternative_does_not_authorize_original(approval_context):
    from analytics_db_tools.contracts import ValidatedQuery, ToolError
    from analytics_backend.approvals.cost import ApprovalPaused
    service, rid, principal, admin = approval_context
    sql, alt = 'SELECT order_id FROM orders LIMIT 1001', 'SELECT order_id FROM orders LIMIT 100'
    estimate = dict(total_cost=90000, estimated_rows=1001, max_scan_rows=2000000, max_join_rows=0, has_cartesian_join=False)
    with pytest.raises(ApprovalPaused):
        service.authorize(ValidatedQuery.issue(sql, rid), rid, principal, estimate, sql,
            [(ValidatedQuery.issue(alt, rid), alt, {**estimate, 'total_cost': 100})])
    user = {'id': admin, 'role': 'data_admin', 'scopes': ['approval:decide']}
    item = next(a for a in service.list(user) if a['run_id'] == rid)
    service.decide(user, item['approval_id'], {'decision': 'use_alternative',
        'alternative_id': item['alternatives'][0]['alternative_id']}, uuid4().hex)
    with pytest.raises(ToolError) as error:
        service.authorize(ValidatedQuery.issue(sql, rid), rid, principal, estimate, sql)
    assert error.value.code == 'APPROVAL_QUERY_MISMATCH'


def test_revalidated_resume_must_match_selected_hash(approval_context):
    from analytics_db_tools.contracts import ValidatedQuery, ToolError
    from analytics_backend.approvals.cost import ApprovalPaused
    service, rid, principal, admin = approval_context
    sql = 'SELECT COUNT(*) FROM orders LIMIT 1001'
    estimate = dict(total_cost=90000, estimated_rows=1, max_scan_rows=2000000, max_join_rows=0, has_cartesian_join=False)
    with pytest.raises(ApprovalPaused):
        service.authorize(ValidatedQuery.issue(sql, rid), rid, principal, estimate, sql)
    user = {'id': admin, 'role': 'data_admin', 'scopes': ['approval:decide']}
    item = next(a for a in service.list(user) if a['run_id'] == rid)
    service.decide(user, item['approval_id'], {'decision': 'approve'}, uuid4().hex)
    service.resume_sql(rid, principal)
    different = ValidatedQuery.issue('SELECT COUNT(order_id) FROM orders LIMIT 1001', rid)
    with pytest.raises(ToolError) as error:
        service.authorize(different, rid, principal, {**estimate, 'total_cost': 1, 'max_scan_rows': 1}, sql)
    assert error.value.code == 'QUERY_SNAPSHOT_CHANGED'


def test_approval_does_not_change_database_layout(pg_database, approval_context):
    from analytics_db_tools.contracts import ValidatedQuery
    from analytics_backend.approvals.cost import ApprovalPaused
    def layout():
        with pg_database.connect() as conn:
            columns = conn.execute("""SELECT table_name,column_name,data_type FROM information_schema.columns
                WHERE table_schema='public' ORDER BY table_name,ordinal_position""").fetchall()
            indexes = conn.execute("SELECT indexdef FROM pg_indexes WHERE schemaname='public' ORDER BY indexdef").fetchall()
            return columns, indexes
    before = layout()
    service, rid, principal, admin = approval_context
    sql = 'SELECT COUNT(*) FROM orders LIMIT 1001'
    with pytest.raises(ApprovalPaused):
        service.authorize(ValidatedQuery.issue(sql, rid), rid, principal,
            dict(total_cost=90000, estimated_rows=1, max_scan_rows=2000000, max_join_rows=0, has_cartesian_join=False), sql)
    user = {'id': admin, 'role': 'data_admin', 'scopes': ['approval:decide']}
    item = next(a for a in service.list(user) if a['run_id'] == rid)
    service.decide(user, item['approval_id'], {'decision': 'reject'}, uuid4().hex)
    assert layout() == before


def test_pending_approval_can_recover_without_duplicate(approval_context, pg_database):
    from analytics_db_tools.contracts import ValidatedQuery
    from analytics_backend.approvals.cost import ApprovalPaused
    service, rid, principal, admin = approval_context
    sql = 'SELECT COUNT(*) FROM orders LIMIT 1001'
    query = ValidatedQuery.issue(sql, rid)
    estimate = dict(total_cost=90000, estimated_rows=1, max_scan_rows=2000000, max_join_rows=0, has_cartesian_join=False)
    with pytest.raises(ApprovalPaused):
        service.authorize(query, rid, principal, estimate, sql)
    with pg_database.connect() as conn:
        conn.execute("UPDATE runs SET status='running' WHERE id=%s", (rid,))
    assert service.resume_sql(rid, principal) == sql
    with pytest.raises(ApprovalPaused):
        service.authorize(query, rid, principal, estimate, sql)
    with pg_database.connect() as conn:
        assert conn.execute('SELECT count(*) n FROM approvals WHERE run_id=%s', (rid,)).fetchone()['n'] == 1
