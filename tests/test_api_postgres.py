from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4
import pytest
from fastapi.testclient import TestClient
from analytics_backend.main import create_app
from analytics_backend.config import Settings
from analytics_backend.schemas.api import CreateRun
from analytics_backend.database.repositories import Repository
from analytics_backend.services.errors import ApiError
from analytics_backend.worker import Worker, LostLease
from analytics_backend.schemas.uc01 import SQLAnswer, IntentSpec
from analytics_db_tools.contracts import ExecutionResult

pytestmark = pytest.mark.postgres


def test_login_and_ownership(pg_database, users):
    client = TestClient(create_app(Settings({}), pg_database))
    assert client.get('/api/v1/health/ready').status_code == 200
    assert client.post('/api/v1/auth/login', json={'username': users[0], 'password': 'bad'}).status_code == 401
    assert client.post('/api/v1/auth/login', json={'username': users[0], 'password': 'test-only-password'}).status_code == 200
    headers = {'X-Demo-User-Id': users[0]}
    sid = client.post('/api/v1/sessions', headers=headers, json={'title': 'Test'}).json()['session_id']
    assert client.get('/api/v1/sessions/'+sid, headers={'X-Demo-User-Id': users[1]}).status_code == 404
    assert client.patch('/api/v1/sessions/'+sid, headers=headers, json={'pinned': True}).json()['pinned']
    assert client.delete('/api/v1/sessions/'+sid, headers=headers).status_code == 204
    assert client.get('/api/v1/sessions/'+sid, headers=headers).status_code == 404


def test_idempotency_concurrent(pg_database, users):
    repo = Repository(pg_database)
    sid = repo.create_session(users[0], 'Race')['session_id']
    def create(_):
        return repo.create_run(users[0], sid, CreateRun(question='Đếm đơn'), 'same-key', 'req')
    with ThreadPoolExecutor(max_workers=2) as pool:
        responses = list(pool.map(create, range(2)))
    assert responses[0]['run_id'] == responses[1]['run_id']
    with pytest.raises(ApiError) as error:
        repo.create_run(users[0], sid, CreateRun(question='Câu khác'), 'same-key', 'req')
    assert error.value.code == 'IDEMPOTENCY_CONFLICT'
    with pytest.raises(ApiError) as error:
        repo.delete_session(users[0], sid)
    assert error.value.code == 'SESSION_BUSY'


class FakeAgent:
    class Executor:
        def cancel(self):
            pass
    executor = Executor()

    def run(self, question, principal, request_id, initial_state=None, checkpoint=None):
        checkpoint({'attempts': 1}, 'generate_sql')
        answer = SQLAnswer(intent=IntentSpec(metric='order_count'), status='ok', attempts=1,
                           sql='SELECT COUNT(*) n FROM orders LIMIT 1001', tables_used=['orders'],
                           result_preview=[{'n': 3}], answer_text='Kết quả: n: 3.')
        execution = ExecutionResult(success=True, data=[{'n': 3}], columns=[{'name': 'n', 'type': '20'}], row_count=1)
        return answer, execution, {}


def test_support_persists_without_sql_results(pg_database, users):
    from analytics_backend.agents.text_to_sql.support import support_answer
    class HelpAgent(FakeAgent):
        def run(self, *args, **kwargs):
            return support_answer('capabilities'), ExecutionResult(), {}
    repo = Repository(pg_database)
    sid = repo.create_session(users[0], 'Help')['session_id']
    rid = repo.create_run(users[0], sid, CreateRun(question='Bạn có thể làm gì?'), uuid4().hex, 'req')['run_id']
    worker = Worker(pg_database, Settings({}), agent_factory=HelpAgent)
    while worker.run_once():
        pass
    snapshot = repo.run(users[0], rid, 'req')
    assert snapshot['status'] == 'succeeded'
    assert snapshot['result']['assistant_message']['kind'] == 'capabilities'
    assert 'sql_answer' not in snapshot['result']
    assert 'insight_report' not in snapshot['result']
    detail = repo.session(users[0], sid, 'req')
    assert detail['messages'][-1]['content_safe'] == snapshot['result']['assistant_message']['answer_text']
    assert detail['runs'][0]['result'] == snapshot['result']
    with pg_database.connect() as conn:
        assert not conn.execute('SELECT 1 FROM results WHERE run_id=%s', (rid,)).fetchone()
    with pytest.raises(ApiError):
        repo.run(users[1], rid, 'req')
    with pg_database.connect() as conn:
        conn.execute("UPDATE demo_users SET scopes='[]'::jsonb WHERE id=%s", (users[0],))
    with pytest.raises(ApiError) as denied:
        repo.run(users[0], rid, 'req')
    assert denied.value.code == 'PERMISSION_DENIED'


def test_worker_result_sse_and_cancel(pg_database, users):
    client = TestClient(create_app(Settings({}), pg_database))
    headers = {'X-Demo-User-Id': users[0]}
    sid = client.post('/api/v1/sessions', headers=headers, json={}).json()['session_id']
    rid = client.post(f'/api/v1/sessions/{sid}/runs', headers={**headers, 'Idempotency-Key': uuid4().hex}, json={'question': 'Đếm đơn', 'mode': 'chat'}).json()['run_id']
    worker = Worker(pg_database, Settings({}), agent_factory=FakeAgent)
    # Other test runs may also be queued; drain all jobs on this isolated DB.
    while worker.run_once():
        pass
    snapshot = client.get('/api/v1/runs/'+rid, headers=headers).json()
    assert snapshot['status'] == 'succeeded', snapshot
    answer = snapshot['result']['sql_answer']
    assert '\n' in answer['sql']
    assert answer['attempts'] == 1
    result = client.get('/api/v1/results/'+answer['result_id'], headers=headers)
    assert result.json()['rows'] == [{'n': 3}]
    assert result.json()['columns'][0]['label'] == 'Số lượng'
    assert answer['column_labels']['n'] == 'Số lượng'
    report = snapshot['result']['insight_report']
    assert report['chart_spec']['type'] == 'none'
    assert {'column': 'n', 'row_key': 0, 'value': 3} in report['insights'][0]['evidence']
    history = client.get(f'/api/v1/sessions/{sid}', headers=headers).json()
    assert history['runs'][0]['result']['insight_report'] == report
    assert client.get('/api/v1/results/'+answer['result_id'], headers={'X-Demo-User-Id': users[1]}).status_code == 404
    response = client.get(f'/api/v1/runs/{rid}/events', headers=headers)
    assert response.status_code == 200
    assert 'event: result.ready' in response.text
    assert 'uc01.state' not in response.text
    assert 'principal_snapshot' not in response.text
    assert 'result_preview' not in response.text
    assert 'insight_report' not in response.text
    assert 'evidence' not in response.text
    assert client.get('/api/v1/runs/'+rid, headers={'X-Demo-User-Id': users[1]}).status_code == 404
    with pg_database.connect() as conn:
        conn.execute("UPDATE results SET expires_at=now() WHERE id=%s", (answer['result_id'],))
    for expired in (client.get('/api/v1/runs/'+rid, headers=headers).json(),
                    client.get(f'/api/v1/sessions/{sid}', headers=headers).json()['runs'][0]):
        assert expired['result']['insight_report_status'] == 'expired'
        assert 'insight_report' not in expired['result']
    assert client.get('/api/v1/results/'+answer['result_id'], headers=headers).status_code == 410
    assert client.get(f'/api/v1/runs/{rid}/events', headers={**headers, 'Last-Event-ID': '999999'}).status_code == 409
    rid2 = client.post(f'/api/v1/sessions/{sid}/runs', headers={**headers, 'Idempotency-Key': uuid4().hex}, json={'question': 'Đếm đơn'}).json()['run_id']
    assert client.post(f'/api/v1/runs/{rid2}/cancel', headers=headers).status_code == 202
    worker.run_once()
    assert client.get('/api/v1/runs/'+rid2, headers=headers).json()['status'] == 'cancelled'


def test_stale_worker_fenced(pg_database, users):
    repo = Repository(pg_database)
    sid = repo.create_session(users[0], 'Lease')['session_id']
    run = repo.create_run(users[0], sid, CreateRun(question='Đếm đơn'), uuid4().hex, 'req')
    worker = Worker(pg_database, Settings({}), agent_factory=FakeAgent)
    job = worker.claim()
    assert job
    worker.checkpoint(job, {'attempts': 2}, 'generate_sql')
    with pg_database.connect() as conn:
        conn.execute("UPDATE run_jobs SET lease_until=now()-interval '1 second' WHERE id=%s", (job['id'],))
    with pytest.raises(LostLease):
        worker.checkpoint(job, {'attempts': 1}, 'generate_sql')
    successor = Worker(pg_database, Settings({}), agent_factory=FakeAgent)
    new_job = successor.claim()
    assert new_job['id'] == job['id']
    with pg_database.connect() as conn:
        recovered = successor._owned(conn, new_job)
        assert recovered['uc01']['graph']['attempts'] == 2
        # Leave it reclaimable for the next test's drain.
        conn.execute("UPDATE run_jobs SET lease_until=now()-interval '1 second' WHERE id=%s", (new_job['id'],))


def test_pins_persist_and_paginate_without_session_column(pg_database, users):
    repo = Repository(pg_database)
    ids = [repo.create_session(users[0], title)['session_id'] for title in ('Pinned', 'Recent')]
    for sid in ids:
        repo.create_run(users[0], sid, CreateRun(question='Đếm đơn'), uuid4().hex, 'req')
    repo.update_session(users[0], ids[0], {'pinned': True})
    reader = Repository(pg_database)
    first = reader.sessions(users[0], 1, None)
    assert first['items'][0]['session_id'] == ids[0]
    assert first['items'][0]['pinned']
    second = reader.sessions(users[0], 1, first['next_cursor'])
    assert second['items'][0]['session_id'] == ids[1]
    repo.update_session(users[0], ids[0], {'pinned': False})
    assert not reader.session(users[0], ids[0], 'req')['pinned']


def test_clarification_resume_same_run_and_scope_change(pg_database, users):
    repo = Repository(pg_database)
    # Drain any expired job left by the fencing test.
    base_worker = Worker(pg_database, Settings({}), agent_factory=FakeAgent)
    while base_worker.run_once():
        pass
    sid = repo.create_session(users[0], 'Clarify')['session_id']
    rid = repo.create_run(users[0], sid, CreateRun(question='So sánh kỳ nào?'), uuid4().hex, 'req')['run_id']
    class ClarifyingAgent(FakeAgent):
        def run(self, question, principal, request_id, initial_state=None, checkpoint=None):
            if not initial_state.get('clarification'):
                return SQLAnswer(intent=IntentSpec(is_ambiguous=True, clarification_question='Kỳ nào?'),
                    status='ambiguous', answer_text='Kỳ nào?'), ExecutionResult(), {}
            assert 'Năm 2026' in question
            if 'Miền Bắc' not in question:
                return SQLAnswer(intent=IntentSpec(is_ambiguous=True, clarification_question='Miền nào?'),
                    status='ambiguous', answer_text='Miền nào?'), ExecutionResult(), {}
            return super().run(question, principal, request_id, initial_state, checkpoint)
    worker = Worker(pg_database, Settings({}), agent_factory=ClarifyingAgent)
    worker.run_once()
    state = repo.run(users[0], rid, 'req')
    assert state['status'] == 'waiting_input'
    from analytics_backend.schemas.api import SubmitInput
    body = SubmitInput(interaction_id=state['interaction']['interaction_id'], answer='Năm 2026')
    assert repo.submit_input(users[0], rid, body, 'req')['run_id'] == rid
    with pytest.raises(ApiError):
        repo.submit_input(users[0], rid, body, 'req')
    worker.run_once()
    second = repo.run(users[0], rid, 'req')
    assert second['status'] == 'waiting_input'
    repo.submit_input(users[0], rid, SubmitInput(interaction_id=second['interaction']['interaction_id'], answer='Miền Bắc'), 'req')
    worker.run_once()
    assert repo.run(users[0], rid, 'req')['status'] == 'succeeded'
    with pg_database.connect() as conn:
        conn.execute("UPDATE demo_users SET scopes='[]'::jsonb WHERE id=%s", (users[0],))
    with pytest.raises(ApiError) as error:
        repo.run(users[0], rid, 'req')
    assert error.value.status == 403


def test_worker_names_a_new_chat_once_and_preserves_manual_title(pg_database, users, monkeypatch):
    class TitleModel:
        model = object()

    class ChatAgent(FakeAgent):
        model = TitleModel()

    monkeypatch.setattr('analytics_backend.worker.AnalyticsModel', TitleModel)
    title_requests = []

    def progress(model, question, *, include_title=False):
        title_requests.append(include_title)
        return {'session_title': 'GMV miền Nam theo tháng'} if include_title else {}

    monkeypatch.setattr('analytics_backend.worker.progress_messages', progress)
    repo = Repository(pg_database)
    worker = Worker(pg_database, Settings({}), agent_factory=ChatAgent)
    actor = users[0]
    sid = repo.create_session(actor, None)['session_id']
    repo.create_run(actor, sid, CreateRun(question='Tính GMV theo tháng ở miền Nam.'), uuid4().hex, 'req')
    while worker.run_once():
        pass
    assert repo.session(actor, sid, 'req')['title'] == 'GMV miền Nam theo tháng'
    repo.update_session(actor, sid, {'title': 'Tên do người dùng đặt'})
    repo.create_run(actor, sid, CreateRun(question='Vậy tháng 5 thì sao?'), uuid4().hex, 'req')
    while worker.run_once():
        pass
    assert repo.session(actor, sid, 'req')['title'] == 'Tên do người dùng đặt'
    assert title_requests == [True, False]
