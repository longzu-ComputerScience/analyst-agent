"""Disposable PostgreSQL integration for the actual dashboard queries."""
from uuid import uuid4
import json
import pytest
from fastapi.testclient import TestClient
from psycopg.types.json import Jsonb

from analytics_backend.main import create_app
from analytics_backend.config import Settings
from analytics_backend.database.repositories import Repository
from analytics_backend.schemas.api import CreateRun
from analytics_backend.worker import Worker
from analytics_backend.agents.text_to_sql.support import support_answer
from analytics_db_tools.contracts import ExecutionResult
from analytics_db_tools.output_safety import safe_trace

pytestmark = pytest.mark.postgres


def test_worker_capture_and_dashboard_queries(isolated_pg_database, tmp_path):
    db = isolated_pg_database
    admin, other = str(uuid4()), str(uuid4())
    with db.connect() as conn:
        for uid, role in [(admin, 'data_admin'), (other, 'marketing_analyst')]:
            conn.execute("INSERT INTO demo_users(id,display_name,role,scopes) VALUES(%s,'Test user',%s,%s)",
                         (uid, role, Jsonb(['data:read'])))

    class TestAgent:
        def run(self, question, principal, request_id, initial_state=None, checkpoint=None):
            checkpoint({'attempts': 1}, 'route_request')
            safe_trace(stage='llm.call', tokens={'input_tokens': 11, 'output_tokens': 4, 'total_tokens': 15})
            safe_trace(stage='validate_sql', policy_decision='deny_column', error_code='SENSITIVE_COLUMN_BLOCKED',
                       sql='CANARY_RAW_SQL')
            checkpoint({}, 'route_request.completed')
            return support_answer('capabilities'), ExecutionResult(), {}

    settings = Settings({'OBS_INPUT_VND_PER_MILLION': '1000000', 'OBS_OUTPUT_VND_PER_MILLION': '2000000', 'OBS_TRACE_JSONL_DIR': str(tmp_path)})
    repo = Repository(db)
    sid = repo.create_session(other, 'test')['session_id']
    rid = repo.create_run(other, sid, CreateRun(question='CANARY_QUESTION'), uuid4().hex, 'req')['run_id']
    assert Worker(db, settings, agent_factory=TestAgent).run_once()
    trace_path = tmp_path / f'{rid}.jsonl'
    assert trace_path.is_file()
    raw = trace_path.read_text(encoding='utf-8')
    assert 'CANARY' not in raw
    records = [json.loads(line) for line in raw.splitlines()]
    assert records[0]['run_id'] == str(rid)
    assert records[0]['role'] == 'marketing_analyst'
    assert records[0]['status'] == 'succeeded'
    assert records[0]['estimated_cost_vnd'] == 19
    assert any(event.get('stage') == 'llm.call' for event in records[1:])
    assert any(event.get('stage') == 'validate_sql' and event.get('policy_decision') == 'deny'
               for event in records[1:])
    with db.connect() as conn:
        conn.execute("""INSERT INTO audit_events(run_id,action,payload_safe)
            VALUES(%s,'mcp.tool_call',%s)""", (rid, Jsonb({'tool':'run_query','error_code':'QUERY_ERROR','raw':'CANARY_AUDIT'})))

    client = TestClient(create_app(settings, db))
    headers = {'X-Demo-User-Id': admin}
    response = client.get('/api/v1/observability/overview?hours=24', headers=headers)
    assert response.status_code == 200, response.text
    data = response.json()
    assert data['total_runs'] == 1
    assert data['success_rate'] == 1
    assert data['latency_p95_ms'] >= 0
    assert data['blocked_decisions'] == 1
    assert data['tool_errors'] == [{'tool':'mcp.run_query','errors':1}]
    assert data['runs'][0]['tokens']['total_tokens'] == 15
    assert data['runs'][0]['estimated_cost_vnd'] == 19
    response = client.get(f'/api/v1/observability/runs/{rid}', headers=headers)
    assert response.status_code == 200
    detail = response.json()
    assert any(s['stage'] == 'llm.call' for s in detail['timeline'])
    assert any(s['source'] == 'run_event' for s in detail['timeline'])
    assert 'CANARY' not in response.text
    assert client.get(f'/api/v1/observability/runs/{rid}', headers={'X-Demo-User-Id':other}).status_code == 403
