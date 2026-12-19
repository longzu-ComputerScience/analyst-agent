from uuid import uuid4
from contextlib import contextmanager
import pytest
from fastapi.testclient import TestClient
from analytics_backend.config import Settings
from analytics_backend.main import create_app
from analytics_backend.database import checkpoints
from analytics_backend.database.repositories import Repository
from analytics_backend.memories.preferences import Preferences
from analytics_backend.memories.safety import review_note
from analytics_backend.memories.compaction import prepare, SummaryText
from analytics_backend.schemas.api import CreateRun, SubmitInput
from analytics_backend.schemas.uc01 import IntentSpec, SQLAnswer
from analytics_backend.worker import Worker
from analytics_backend.services.errors import ApiError
from analytics_db_tools.contracts import ExecutionResult
from analytics_db_tools.explain_tool import ExplainQueryTool
from analytics_db_tools.policy import principal_from_user

pytestmark = pytest.mark.postgres


class ExplainOnlyDatabase:
    """Low-cost planner for the existing mocked SQL executors in UC04 tests.

    Real PostgreSQL planning/approval/resume is covered in test_tools_postgres.
    """
    @contextmanager
    def connect(self):
        yield self

    def execute(self, sql):
        return self

    def fetchone(self):
        return {'QUERY PLAN': [{'Plan': {'Node Type': 'Aggregate', 'Total Cost': 1, 'Plan Rows': 1}}]}


class LowCostExecutor:
    def explain(self, query, request_id):
        return ExplainQueryTool(ExplainOnlyDatabase()).run(query, request_id)


class Agent:
    class Executor(LowCostExecutor):
        def cancel(self):
            pass
    executor = Executor()
    intent = IntentSpec(metric='order_count', filters={'region_id': 'NAM'},
                        time_range={'start': '2026-09-01', 'end': '2026-10-01'})

    def run(self, question, principal, request_id, initial_state=None, checkpoint=None):
        checkpoint({'intent': self.intent.model_dump(), 'attempts': 1}, 'generate_sql')
        rows = [{'n': 3}]
        return SQLAnswer(intent=self.intent, status='ok', attempts=1, sql="SELECT COUNT(*) n FROM orders WHERE region_id='NAM'",
            result_preview=rows, answer_text='Có 3 đơn.'), ExecutionResult(success=True, data=rows, row_count=1, columns=[{'name': 'n'}]), {}


def create(db, actor):
    repo = Repository(db)
    sid = repo.create_session(actor, 'UC04 test')['session_id']
    return repo, sid


def principal(db, actor):
    with db.connect() as conn:
        return principal_from_user(conn.execute('SELECT * FROM demo_users WHERE id=%s', (actor,)).fetchone())


def run(db, repo, sid, actor, factory=Agent, question='Đếm đơn tháng 9'):
    rid = repo.create_run(actor, sid, CreateRun(question=question), uuid4().hex, 'test')['run_id']
    worker = Worker(db, Settings({}), agent_factory=factory)
    for _ in range(20):
        worker.run_once()
        if repo.run(actor, rid, 'test')['status'] in ('succeeded', 'failed', 'waiting_input', 'cancelled'):
            break
    return rid


def state(db, sid):
    with db.connect() as conn:
        memory = conn.execute('SELECT * FROM session_memory WHERE session_id=%s', (sid,)).fetchone()
        return checkpoints.get(conn, memory['checkpoint_ref']) if memory else None


def test_publish_reopen_failure_scope_and_isolation(pg_database, users):
    db, actor = pg_database, users[0]
    repo, sid = create(db, actor)
    rid = run(db, repo, sid, actor)
    saved = state(db, sid)
    assert saved['metric'] == 'order_count' and saved['last_result_ref']
    assert 'NAM' not in saved['last_sql']
    assert repo.session(actor, sid, 'test')['runs'][0]['status'] == 'succeeded'
    class Model:
        def summarize_context(self, **kwargs):
            return SummaryText(goal='Đếm đơn', conclusions=[], open_questions=[])
    with db.connect() as conn:
        row = conn.execute('SELECT * FROM runs WHERE id=%s', (rid,)).fetchone()
    # A fresh worker/context load uses the exact published snapshot.
    context = prepare(db, row, principal(db, actor), Model(), Settings({}))
    assert context['analysis_state'] == saved
    other, other_sid = create(db, users[1])
    assert state(db, other_sid) is None
    class Fail(Agent):
        def run(self, *args, **kwargs):
            return SQLAnswer(intent=self.intent, status='error', answer_text='Lỗi'), ExecutionResult(error_code='QUERY_ERROR'), {}
    run(db, repo, sid, actor, Fail)
    assert state(db, sid) == saved
    from psycopg.types.json import Jsonb
    with db.connect() as conn:
        conn.execute('UPDATE demo_users SET scopes=%s WHERE id=%s', (Jsonb([]), actor))
    context = prepare(db, row, principal(db, actor), Model(), Settings({}))
    assert context['analysis_state']['metric'] is None and context['recent_turns'] == []


def test_checkpoint_and_pointer_rollback_together(pg_database, users):
    db = pg_database
    repo, sid = create(db, users[0])
    rid = run(db, repo, sid, users[0])
    before = state(db, sid)
    with pytest.raises(RuntimeError):
        with db.connect() as conn:
            reference = checkpoints.put(conn, rid, 'uc04.analysis', {'metric': 'unpublished'})
            conn.execute('UPDATE session_memory SET checkpoint_ref=%s WHERE session_id=%s',
                         (__import__('psycopg').types.json.Jsonb(reference), sid))
            raise RuntimeError('Simulated crash before commit')
    assert state(db, sid) == before
    with db.connect() as conn:
        with checkpoints.saver(conn) as store:
            assert store.get_tuple({'configurable': reference}) is None


def test_memory_api_retry_version_expiry_and_ownership(pg_database, users):
    db, actor = pg_database, users[0]
    repo, sid = create(db, actor)
    rid = run(db, repo, sid, actor)
    with db.connect() as conn:
        first = Preferences.save(conn, actor, rid, 'display_unit', 'display_unit', 'million_vnd')
    client = TestClient(create_app(Settings({}), db))
    headers = {'X-Demo-User-Id': actor}
    path = '/api/v1/memories/' + first['id']
    assert client.get('/api/v1/memories', headers=headers).json()['items']
    updated = client.patch(path, headers=headers, json={'value_safe': 'vnd', 'version': first['version']})
    assert updated.status_code == 200
    assert client.patch(path, headers=headers, json={'value_safe': 'vnd', 'version': first['version']}).status_code == 409
    assert client.patch(path, headers=headers, json={'value_safe': 'email@example.test', 'version': 2}).status_code == 422
    assert client.delete(path, headers={'X-Demo-User-Id': users[1]}).status_code == 404
    with db.connect() as conn:
        assert Preferences.save(conn, actor, rid, 'display_unit', 'display_unit', 'million_vnd') == first
    assert Preferences(db).list(actor)[0]['value_safe'] == 'vnd'
    with db.connect() as conn:
        conn.execute("UPDATE user_memories SET expires_at=now()-interval '1 day' WHERE id=%s", (first['id'],))
    assert Preferences(db).list(actor) == []
    assert client.delete(path, headers=headers).status_code == 204


def test_count_and_token_compaction_with_invalid_summary_fallback(pg_database, users):
    db, actor = pg_database, users[0]
    repo, sid = create(db, actor)
    for _ in range(6):
        rid = run(db, repo, sid, actor)
    saved = state(db, sid)
    new = repo.create_run(actor, sid, CreateRun(question='Tách theo kênh'), uuid4().hex, 'test')
    with db.connect() as conn:
        row = conn.execute('SELECT * FROM runs WHERE id=%s', (new['run_id'],)).fetchone()
    class Model:
        def summarize_context(self, **kwargs):
            return SummaryText(goal='Đếm đơn', conclusions=['Đã đếm đơn'], open_questions=[])
    context = prepare(db, row, principal(db, actor), Model(), Settings({}))
    assert context['summary']['analysis_state'] == saved
    assert context['analysis_state'] == saved and len(context['recent_turns']) == 2
    with db.connect() as conn:
        marker = conn.execute('SELECT summary_through FROM session_memory WHERE session_id=%s', (sid,)).fetchone()['summary_through']
    assert marker == 4
    class Bad(Model):
        def summarize_context(self, **kwargs):
            return {'goal': 'invalid'}
        def context_overhead(self):
            return 'long ' * 800
    fallback = prepare(db, row, principal(db, actor), Bad(), Settings({'UC04_INPUT_BUDGET': '1600'}))
    assert fallback['analysis_state'] == saved
    with db.connect() as conn:
        assert conn.execute('SELECT summary_through FROM session_memory WHERE session_id=%s', (sid,)).fetchone()['summary_through'] == marker
    repo.cancel(actor, new['run_id'])
    Worker(db, Settings({}), agent_factory=Agent).run_once()


@pytest.mark.parametrize('memory_question', [
    'Ghi nhớ giúp tôi đơn vị triệu đồng',
    'giúp tôi đơn vị hiển thị mặc định là triệu đồng.',
    'Nhớ nhé.',
    'Sau này luôn thực hiện như vậy.',
])
def test_real_graph_memory_clarification_and_resume(pg_database, users, memory_question):
    from analytics_backend.agents.text_to_sql.graph import UC01Agent
    from analytics_backend.schemas.uc01 import SQLGenerationOutput, NaturalAnswer
    from analytics_backend.memories.analysis_state import TurnPlan
    from analytics_db_tools.contracts import SchemaInfo, TableInfo, ColumnInfo
    from analytics_db_tools.validator_tool import ValidateSQLTool
    class Model:
        seen = []
        def plan_turn(self, question, context, metadata):
            self.seen.append(context)
            if question == memory_question:
                return TurnPlan(kind='memory_only', preferences=[{'key': 'display_unit', 'value': 'million_vnd',
                    'evidence': 'đơn vị hiển thị mặc định là triệu đồng' if question.startswith('giúp tôi') else question,
                    'scope': 'persistent'}])
            if 'mơ hồ' in question and 'Thông tin làm rõ' not in question:
                return TurnPlan(kind='clarification', clarification_question='Bạn muốn năm nào?')
            if 'Thông tin làm rõ' in question:
                return TurnPlan(kind='followup', changes=[{'field': 'time_range', 'op': 'set',
                    'value': {'start': '2026-01-01', 'end': '2027-01-01'}}])
            return TurnPlan(kind='new', changes=[{'field': 'metric', 'op': 'set', 'value': 'order_count'},
                {'field': 'time_range', 'op': 'set', 'value': {'start': '2025-01-01', 'end': '2026-01-01'}}])
        def generate_sql(self, **kwargs):
            return SQLGenerationOutput(query_plan_summary='Đếm', sql_query='SELECT COUNT(*) n FROM orders', tables_used=['orders'])
        def compose_answer(self, **kwargs):
            return NaturalAnswer(answer_text='Có [[v1]] đơn hàng [[context]].')
    class Schema:
        def run(self):
            return SchemaInfo(tables=[TableInfo(table_name='orders', columns=[ColumnInfo(name='order_id', data_type='text')])])
    class Executor(LowCostExecutor):
        calls = 0
        def run(self, *args, **kwargs):
            type(self).calls += 1
            return ExecutionResult(success=True, data=[{'n': 3}], row_count=1, columns=[{'name': 'n'}])
        def cancel(self):
            pass
    def factory():
        return UC01Agent(Model(), Schema(), ValidateSQLTool(), Executor())
    db, actor = pg_database, users[0]
    repo, sid = create(db, actor)
    rid = run(db, repo, sid, actor, factory, memory_question)
    assert repo.run(actor, rid, 'test')['result']['assistant_message']['kind'] == 'memory'
    assert state(db, sid) is None and Executor.calls == 0
    assert Preferences(db).list(actor)[0]['value_safe'] == 'million_vnd'
    repo, sid = create(db, actor)
    rid = run(db, repo, sid, actor, factory, 'Đếm đơn năm 2025')
    assert Model.seen[-1]['preferences']['display_unit'] == 'million_vnd'
    saved = state(db, sid)
    rid = run(db, repo, sid, actor, factory, 'Câu mơ hồ so với cái kia')
    pending = repo.run(actor, rid, 'test')
    assert pending['status'] == 'waiting_input' and Executor.calls == 1
    assert state(db, sid) == saved
    repo.submit_input(actor, rid, SubmitInput(interaction_id=pending['interaction']['interaction_id'], answer='Năm 2026'), 'test')
    worker = Worker(db, Settings({}), agent_factory=factory)
    worker.run_once()
    assert repo.run(actor, rid, 'test')['status'] == 'succeeded' and Executor.calls == 2
    assert state(db, sid)['time_range']['start'] == '2026-01-01'


def test_filter_patch_survives_worker_restart_and_later_region_removal(pg_database, users):
    from analytics_backend.agents.text_to_sql.graph import UC01Agent
    from analytics_backend.schemas.uc01 import SQLGenerationOutput, NaturalAnswer
    from analytics_backend.memories.analysis_state import TurnPlan
    from analytics_db_tools.contracts import SchemaInfo, TableInfo, ColumnInfo
    from analytics_db_tools.validator_tool import ValidateSQLTool

    class Model:
        def plan_turn(self, question, context, metadata):
            if question == 'Đổi miền':
                return TurnPlan(kind='followup', changes=[{'field': 'filters', 'op': 'set', 'value': {'region_id': 'BAC'}}])
            if question == 'Bỏ miền':
                return TurnPlan(kind='followup', changes=[{'field': 'filters', 'op': 'remove', 'value': ['region_id']}])
            return TurnPlan(kind='new', changes=[
                {'field': 'metric', 'op': 'set', 'value': 'order_count'},
                {'field': 'filters', 'op': 'set', 'value': {'order_status': 'delivered', 'region_id': 'NAM'}},
                {'field': 'time_range', 'op': 'set', 'value': {'start': '2025-04-01', 'end': '2025-07-01'}}])

        def generate_sql(self, **kwargs):
            filters = kwargs['intent_spec']['filters']
            assert filters['order_status'] == 'delivered'
            query = "SELECT COUNT(*) n FROM orders WHERE order_status='delivered'"
            if filters.get('region_id'):
                assert filters['region_id'] in ('NAM', 'BAC')
                query += " AND region_id='" + filters['region_id'] + "'"
            return SQLGenerationOutput(query_plan_summary='Đếm đơn đã giao', sql_query=query, tables_used=['orders'])

        def compose_answer(self, **kwargs):
            return NaturalAnswer(answer_text='Có [[v1]] đơn [[context]].')

    class Schema:
        def run(self):
            return SchemaInfo(tables=[TableInfo(table_name='orders', columns=[
                ColumnInfo(name=name, data_type='text') for name in ('order_id', 'order_status', 'region_id')])])

    class Executor(LowCostExecutor):
        def run(self, *args, **kwargs):
            return ExecutionResult(success=True, data=[{'n': 3}], row_count=1, columns=[{'name': 'n'}])

        def cancel(self):
            pass

    def factory():
        return UC01Agent(Model(), Schema(), ValidateSQLTool(), Executor())

    db, actor = pg_database, users[0]
    repo, sid = create(db, actor)
    # run() builds a fresh Worker each time; context must come from PostgreSQL.
    for question, filters in [('Bắt đầu', {'order_status': 'delivered', 'region_id': 'NAM'}),
                              ('Đổi miền', {'order_status': 'delivered', 'region_id': 'BAC'}),
                              ('Bỏ miền', {'order_status': 'delivered'})]:
        rid = run(db, repo, sid, actor, factory, question)
        assert repo.run(actor, rid, 'test')['status'] == 'succeeded'
        assert state(db, sid)['filters'] == filters
        assert state(db, sid)['time_range'] == {'start': '2025-04-01', 'end': '2025-07-01'}


def test_token_trigger_compacts_before_six_turns(pg_database, users):
    db, actor = pg_database, users[0]
    repo, sid = create(db, actor)
    for _ in range(3):
        run(db, repo, sid, actor)
    pending = repo.create_run(actor, sid, CreateRun(question='Tiếp tục'), uuid4().hex, 'test')
    with db.connect() as conn:
        row = conn.execute('SELECT * FROM runs WHERE id=%s', (pending['run_id'],)).fetchone()
    class Model:
        def context_overhead(self):
            return 'context ' * 7000
        def summarize_context(self, **kwargs):
            return SummaryText(goal='Đếm đơn', conclusions=[], open_questions=[])
    context = prepare(db, row, principal(db, actor), Model(), Settings({'UC04_INPUT_BUDGET': '12000'}))
    assert context['summary'] is not None and context['summary']['analysis_state'] == state(db, sid)
    with db.connect() as conn:
        assert conn.execute('SELECT summary_through FROM session_memory WHERE session_id=%s', (sid,)).fetchone()['summary_through'] == 1
    repo.cancel(actor, pending['run_id'])
    Worker(db, Settings({}), agent_factory=Agent).run_once()


def test_duplicate_is_noop_and_conflicting_value_requires_confirmation(pg_database, users):
    db, actor = pg_database, users[0]
    with db.connect() as conn:
        original = Preferences.save(conn, actor, uuid4().hex, 'unit', 'display_unit', 'million_vnd')
    with db.connect() as conn:
        duplicate = Preferences.save(conn, actor, uuid4().hex, 'unit', 'display_unit', 'million_vnd')
        assert duplicate == {**original, 'status': 'unchanged'}
        rows = conn.execute('SELECT * FROM user_memories WHERE user_id=%s', (actor,)).fetchall()
        assert len(rows) == 1 and rows[0]['version'] == 1
    operation = uuid4().hex
    with db.connect() as conn:
        pending = Preferences.save(conn, actor, operation, 'unit', 'display_unit', 'vnd')
    assert pending['status'] == 'confirmation_required' and pending['existing']['value_safe'] == 'million_vnd'
    assert Preferences(db).list(actor)[0]['value_safe'] == 'million_vnd'
    with db.connect() as conn:
        updated = Preferences.save(conn, actor, operation, 'unit', 'display_unit', 'vnd', confirmation=pending['expected'])
    assert updated['status'] == 'saved' and updated['version'] == 2 and updated['id'] == original['id']
    Preferences(db).update(actor, original['id'], 'million_vnd', 2)
    with db.connect() as conn:
        assert Preferences.save(conn, actor, operation, 'unit', 'display_unit', 'vnd', confirmation=pending['expected']) == updated
    assert Preferences(db).list(actor)[0]['value_safe'] == 'million_vnd'


def test_changed_or_deleted_memory_must_be_reviewed_again(pg_database, users):
    db, actor = pg_database, users[0]
    with db.connect() as conn:
        original = Preferences.save(conn, actor, uuid4().hex, 'region', 'default_region', 'south')
        operation = uuid4().hex
        first = Preferences.save(conn, actor, operation, 'region', 'default_region', 'north')
    current = Preferences(db).update(actor, original['id'], 'central', 1)
    with db.connect() as conn:
        second = Preferences.save(conn, actor, operation, 'region', 'default_region', 'north', confirmation=first['expected'])
    assert second['status'] == 'confirmation_required' and second['changed_while_waiting']
    assert second['existing']['value_safe'] == 'central' and second['expected']['version'] == 2
    assert Preferences(db).list(actor)[0]['value_safe'] == 'central'
    Preferences(db).delete(actor, original['id'])
    with db.connect() as conn:
        third = Preferences.save(conn, actor, operation, 'region', 'default_region', 'north', confirmation=second['expected'])
    assert third['status'] == 'confirmation_required' and third['existing'] is None
    assert Preferences(db).list(actor) == []
    with db.connect() as conn:
        final = Preferences.save(conn, actor, operation, 'region', 'default_region', 'north', confirmation=third['expected'])
    assert final['status'] == 'saved' and final['id'] != original['id']


def test_expired_preference_can_be_saved_again_and_same_ui_value_is_noop(pg_database, users):
    db, actor = pg_database, users[0]
    with db.connect() as conn:
        original = Preferences.save(conn, actor, uuid4().hex, 'unit', 'display_unit', 'million_vnd')
    assert Preferences(db).update(actor, original['id'], 'million_vnd', 1) == {k: v for k, v in original.items() if k != 'status'}
    with db.connect() as conn:
        conn.execute("UPDATE user_memories SET expires_at=now()-interval '1 day' WHERE id=%s", (original['id'],))
    with db.connect() as conn:
        renewed = Preferences.save(conn, actor, uuid4().hex, 'unit', 'display_unit', 'million_vnd')
    assert renewed['status'] == 'saved' and renewed['id'] == original['id'] and renewed['version'] == 2


def test_concurrent_new_preferences_do_not_silently_overwrite(pg_database, users):
    from concurrent.futures import ThreadPoolExecutor
    db, actor = pg_database, users[0]
    def save(value):
        with db.connect() as conn:
            return Preferences.save(conn, actor, uuid4().hex, 'region', 'default_region', value)
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(save, ['north', 'south']))
    assert sorted(r['status'] for r in results) == ['confirmation_required', 'saved']
    assert len(Preferences(db).list(actor)) == 1


def memory_agent_factory():
    from analytics_backend.agents.text_to_sql.graph import UC01Agent
    from analytics_backend.memories.analysis_state import TurnPlan
    from analytics_backend.schemas.uc01 import NaturalAnswer, SQLGenerationOutput
    from analytics_db_tools.contracts import SchemaInfo, TableInfo, ColumnInfo
    from analytics_db_tools.validator_tool import ValidateSQLTool
    stats = {'plan_calls': 0, 'sql_calls': 0}
    class Model:
        def plan_turn(self, question, context, metadata):
            stats['plan_calls'] += 1
            analytics = 'phân tích' in question
            return TurnPlan(kind='new' if analytics else 'memory_only',
                changes=[{'field': 'metric', 'op': 'set', 'value': 'order_count'}] if analytics else [],
                preferences=[{'key': 'display_unit', 'value': 'vnd' if 'đồng mới' in question else 'million_vnd',
                              'evidence': question, 'scope': 'persistent'}])
        def generate_sql(self, **kwargs):
            return SQLGenerationOutput(query_plan_summary='Đếm', tables_used=['orders'], sql_query='SELECT COUNT(*) n FROM orders')
        def compose_answer(self, **kwargs):
            return NaturalAnswer(answer_text='Có [[v1]] đơn hàng [[context]].')
    class Schema:
        def run(self):
            return SchemaInfo(tables=[TableInfo(table_name='orders', columns=[ColumnInfo(name='order_id', data_type='text')])])
    class Executor(LowCostExecutor):
        def cancel(self):
            pass
        def run(self, *args, **kwargs):
            stats['sql_calls'] += 1
            return ExecutionResult(success=True, data=[{'n': 3}], row_count=1, columns=[{'name': 'n'}])
    return lambda: UC01Agent(Model(), Schema(), ValidateSQLTool(), Executor()), stats


def test_confirmation_keep_replace_refresh_scope_and_cancel(pg_database, users):
    db, actor = pg_database, users[0]
    repo, sid = create(db, actor)
    factory, stats = memory_agent_factory()
    rid = run(db, repo, sid, actor, factory, 'Nhớ triệu đồng.')
    item = Preferences(db).list(actor)[0]
    duplicate_id = run(db, repo, sid, actor, factory, 'Sau này dùng triệu đồng.')
    assert 'không lưu thêm bản trùng' in repo.run(actor, duplicate_id, 'test')['result']['assistant_message']['answer_text']
    assert Preferences(db).list(actor)[0] == item
    rid = run(db, repo, sid, actor, factory, 'Nhớ dùng đồng mới.')
    waiting = repo.run(actor, rid, 'test')
    assert waiting['status'] == 'waiting_input' and waiting['interaction']['kind'] == 'memory_confirmation'
    assert 'triệu đồng' in waiting['interaction']['payload']['question']
    assert repo.session(actor, sid, 'test')['runs'][-1]['interaction'] == waiting['interaction']
    assert Preferences(db).list(actor)[0] == item and state(db, sid) is None
    client = TestClient(create_app(Settings({}), db))
    path = f'/api/v1/runs/{rid}/inputs'
    body = {'interaction_id': waiting['interaction']['interaction_id'], 'answer': 'Có'}
    assert client.post(path, headers={'X-Demo-User-Id': actor}, json=body).status_code == 422
    assert client.post(path, headers={'X-Demo-User-Id': users[1]}, json={**body, 'memory_action': 'replace'}).status_code == 404
    response = client.post(path, headers={'X-Demo-User-Id': actor}, json={**body, 'memory_action': 'keep'})
    assert response.status_code == 202 and response.json()['run_id'] == rid
    assert client.post(path, headers={'X-Demo-User-Id': actor}, json={**body, 'memory_action': 'replace'}).status_code == 409
    Worker(db, Settings({}), agent_factory=factory).run_once()
    assert repo.run(actor, rid, 'test')['status'] == 'succeeded'
    assert Preferences(db).list(actor)[0] == item and stats['plan_calls'] == 3
    rid = run(db, repo, sid, actor, factory, 'Từ giờ dùng đồng mới.')
    old = repo.run(actor, rid, 'test')['interaction']['interaction_id']
    intermediate = Preferences(db).update(actor, item['id'], 'vnd', item['version'])
    Preferences(db).update(actor, item['id'], 'million_vnd', intermediate['version'])
    repo.submit_input(actor, rid, SubmitInput(interaction_id=old, answer='Có', memory_action='replace'), 'test')
    Worker(db, Settings({}), agent_factory=factory).run_once()
    newer = repo.run(actor, rid, 'test')
    assert newer['status'] == 'waiting_input' and newer['interaction']['interaction_id'] != old
    assert 'thay đổi trong lúc chờ' in newer['interaction']['payload']['question']
    assert Preferences(db).list(actor)[0]['value_safe'] == 'million_vnd'
    repo.submit_input(actor, rid, SubmitInput(interaction_id=newer['interaction']['interaction_id'], answer='Có', memory_action='replace'), 'test')
    Worker(db, Settings({}), agent_factory=factory).run_once()
    assert repo.run(actor, rid, 'test')['status'] == 'succeeded'
    assert Preferences(db).list(actor)[0]['value_safe'] == 'vnd' and stats['plan_calls'] == 4
    rid = run(db, repo, sid, actor, factory, 'Nhớ triệu đồng.')
    pending = repo.run(actor, rid, 'test')
    repo.cancel(actor, rid)
    Worker(db, Settings({}), agent_factory=factory).run_once()
    assert repo.run(actor, rid, 'test')['status'] == 'cancelled'
    assert Preferences(db).list(actor)[0]['value_safe'] == 'vnd'
    with pytest.raises(ApiError) as cancelled:
        repo.submit_input(actor, rid, SubmitInput(interaction_id=pending['interaction']['interaction_id'],
                          answer='Có', memory_action='replace'), 'test')
    assert getattr(cancelled.value, 'status', None) == 409


def test_mixed_analysis_waits_for_memory_confirmation_then_resumes(pg_database, users):
    db, actor = pg_database, users[0]
    with db.connect() as conn:
        Preferences.save(conn, actor, uuid4().hex, 'unit', 'display_unit', 'million_vnd')
    repo, sid = create(db, actor)
    factory, stats = memory_agent_factory()
    rid = run(db, repo, sid, actor, factory, 'Nhớ dùng đồng mới và phân tích số đơn.')
    waiting = repo.run(actor, rid, 'test')
    assert waiting['status'] == 'waiting_input' and stats['sql_calls'] == 0 and state(db, sid) is None
    repo.submit_input(actor, rid, SubmitInput(interaction_id=waiting['interaction']['interaction_id'],
                      answer='Giữ nguyên', memory_action='keep'), 'test')
    Worker(db, Settings({}), agent_factory=factory).run_once()
    assert repo.run(actor, rid, 'test')['status'] == 'succeeded' and stats['sql_calls'] == 1
    assert stats['plan_calls'] == 1 and state(db, sid)['metric'] == 'order_count'
    assert Preferences(db).list(actor)[0]['value_safe'] == 'million_vnd'


def test_freeform_semantic_duplicate_stale_reference_limit_and_api(pg_database, users):
    db, actor = pg_database, users[0]
    def save(key, value, **kwargs):
        reviewed = review_note(value, lambda _: {'category': 'presentation_only'}) if key.startswith('presentation.') else None
        with db.connect() as conn:
            return Preferences.save(conn, actor, uuid4().hex, key, key, value,
                                    reviewed_note=reviewed, **kwargs)
    original = save('presentation.examples', 'Ưu tiên ví dụ ngắn.')
    duplicate = save('presentation.examples', 'Giải thích kèm ví dụ súc tích.',
                     equivalent_value=original['value_safe'])
    assert duplicate == {**original, 'status': 'unchanged'}
    client = TestClient(create_app(Settings({}), db, note_reviewer=lambda _: {'category': 'presentation_only'}))
    path, headers = '/api/v1/memories/' + original['id'], {'X-Demo-User-Id': actor}
    assert client.patch(path, headers=headers, json={'value_safe': 'x' * 250, 'version': 1}).status_code == 200
    stale = save('presentation.examples', 'Giải thích kèm ví dụ súc tích.',
                 equivalent_value=original['value_safe'])
    assert stale['status'] == 'confirmation_required' and stale['existing']['version'] == 2
    assert client.patch(path, headers=headers, json={'value_safe': 'mail@example.test', 'version': 2}).status_code == 422
    assert Preferences(db).list(users[1]) == []
    for index in range(11):
        save(f'presentation.topic_{index}', f'Cách trình bày {index}')
    with pytest.raises(ApiError) as limit:
        save('presentation.extra', 'Ưu tiên dùng đoạn văn.')
    assert limit.value.code == 'MEMORY_LIMIT_REACHED'
    # Fixed style fields are independent of the freeform limit.
    assert save('response_tone', 'friendly')['status'] == 'saved'
    assert len(Preferences(db).list(actor)) == 13


def test_style_and_freeform_memory_new_session_transient_override_and_confirmation(pg_database, users):
    from analytics_backend.agents.text_to_sql.graph import UC01Agent
    from analytics_backend.memories.analysis_state import TurnPlan
    from analytics_backend.schemas.uc01 import NaturalAnswer, SQLGenerationOutput
    from analytics_db_tools.contracts import SchemaInfo, TableInfo, ColumnInfo
    from analytics_db_tools.validator_tool import ValidateSQLTool
    db, actor = pg_database, users[0]
    profiles, contexts, planned = [], [], []
    class Model:
        def review_memory(self, candidate):
            with db.connect() as conn:
                conn.execute("SET LOCAL lock_timeout='1s'")
                assert conn.execute('''SELECT j.id FROM run_jobs j JOIN runs r ON r.id=j.run_id
                    WHERE r.requested_by=%s AND r.status='running' FOR UPDATE OF j,r''', (actor,)).fetchall()
                conn.execute('SELECT id FROM demo_users WHERE id=%s FOR UPDATE', (actor,)).fetchone()
            if candidate == 'Tôi làm bác sĩ.':
                return {'category': 'personal_data'}
            assert candidate == 'Ưu tiên ví dụ ngắn.'
            return {'category': 'presentation_only'}
        def plan_turn(self, question, context, metadata):
            contexts.append(context)
            planned.append(question)
            if question == 'Nhớ nghề của tôi.':
                return TurnPlan(kind='memory_only', preferences=[
                    {'key': 'presentation.profession', 'value': 'Tôi làm bác sĩ.', 'evidence': question}])
            if question == 'Nhớ thân thiện, ngắn gọn, kèm ví dụ ngắn.':
                return TurnPlan(kind='memory_only', preferences=[
                    {'key': key, 'value': value, 'evidence': question} for key, value in [
                        ('response_tone', 'friendly'), ('response_length', 'concise'),
                        ('presentation.examples', 'Ưu tiên ví dụ ngắn.')]])
            if question == 'Sau này dùng giọng trang trọng.':
                return TurnPlan(kind='memory_only', preferences=[
                    {'key': 'response_tone', 'value': 'formal', 'evidence': question}])
            return TurnPlan(kind='new', changes=[{'field': 'metric', 'op': 'set', 'value': 'order_count'}],
                presentation={'length': 'detailed'} if question == 'Chỉ lần này giải thích chi tiết.' else {})
        def generate_sql(self, **kwargs):
            assert 'response_preferences' not in kwargs
            return SQLGenerationOutput(query_plan_summary='Đếm', tables_used=['orders'], sql_query='SELECT COUNT(*) n FROM orders')
        def compose_answer(self, **kwargs):
            profiles.append(kwargs['response_preferences'])
            return NaturalAnswer(answer_text='Có [[v1]] đơn hàng [[context]].')
    class Schema:
        def run(self):
            return SchemaInfo(tables=[TableInfo(table_name='orders', columns=[ColumnInfo(name='order_id', data_type='text')])])
    class Executor(LowCostExecutor):
        def cancel(self):
            pass
        def run(self, *args, **kwargs):
            return ExecutionResult(success=True, data=[{'n': 3}], row_count=1, columns=[{'name': 'n'}])
    def factory():
        return UC01Agent(Model(), Schema(), ValidateSQLTool(), Executor())
    repo, sid = create(db, actor)
    rid = run(db, repo, sid, actor, factory, 'Nhớ thân thiện, ngắn gọn, kèm ví dụ ngắn.')
    assert repo.run(actor, rid, 'test')['status'] == 'succeeded' and len(Preferences(db).list(actor)) == 3
    repo, sid = create(db, actor)
    rid = run(db, repo, sid, actor, factory, 'Đếm đơn.')
    assert contexts[-1]['preferences']['response_tone'] == 'friendly'
    assert profiles[-1] == {'tone': 'friendly', 'length': 'concise', 'saved_notes': ['Ưu tiên ví dụ ngắn.']}
    rid = run(db, repo, sid, actor, factory, 'Chỉ lần này giải thích chi tiết.')
    assert profiles[-1]['length'] == 'detailed'
    assert next(m for m in Preferences(db).list(actor) if m['key'] == 'response_length')['value_safe'] == 'concise'
    run(db, repo, sid, actor, factory, 'Đếm tiếp.')
    assert profiles[-1]['length'] == 'concise'
    rid = run(db, repo, sid, actor, factory, 'Sau này dùng giọng trang trọng.')
    waiting = repo.run(actor, rid, 'test')
    assert waiting['status'] == 'waiting_input' and 'giọng văn' in waiting['interaction']['payload']['question']
    calls = len(planned)
    repo.submit_input(actor, rid, SubmitInput(interaction_id=waiting['interaction']['interaction_id'],
                      answer='Cập nhật', memory_action='replace'), 'test')
    Worker(db, Settings({}), agent_factory=factory).run_once()
    assert repo.run(actor, rid, 'test')['status'] == 'succeeded' and len(planned) == calls
    repo, sid = create(db, actor)
    run(db, repo, sid, actor, factory, 'Đếm đơn.')
    assert profiles[-1]['tone'] == 'formal' and profiles[-1]['length'] == 'concise'
    assert len(Preferences(db).list(actor)) == 3 and Preferences(db).list(users[1]) == []
    before = Preferences(db).list(actor)
    rid = run(db, repo, sid, actor, factory, 'Nhớ nghề của tôi.')
    assert 'Mình chưa lưu' in repo.run(actor, rid, 'test')['result']['assistant_message']['answer_text']
    assert Preferences(db).list(actor) == before


def test_note_api_and_chat_share_fail_closed_review_without_mutating_memory(pg_database, users):
    from analytics_backend.memories.analysis_state import PreferenceProposal
    from analytics_backend.memories.tools import save_user_preference
    db, actor = pg_database, users[0]
    reviews = []
    def reviewer(value):
        reviews.append(value)
        if value == 'Ưu tiên ví dụ ngắn.':
            return {'category': 'presentation_only'}
        if value == 'Trả lời rõ ý.':
            raise TimeoutError()
        return {'category': 'personal_data'}
    reviewed = review_note('Ưu tiên ví dụ ngắn.', reviewer)
    with db.connect() as conn:
        original = Preferences.save(conn, actor, uuid4().hex, 'note', 'presentation.examples',
                                    'Ưu tiên ví dụ ngắn.', reviewed_note=reviewed)
    before = Preferences(db).list(actor)
    client = TestClient(create_app(Settings({}), db, note_reviewer=reviewer))
    headers, path = {'X-Demo-User-Id': actor}, '/api/v1/memories/' + original['id']
    for text, status in [('Tên tôi là Nguyễn Văn A, sinh ngày 01/01/1990.', 422),
                         ('GMV năm 2025 là 123 triệu đồng.', 422), ('Tôi làm bác sĩ.', 422),
                         ('Trả lời rõ ý.', 503)]:
        response = client.patch(path, headers=headers, json={'value_safe': text, 'version': 1})
        assert response.status_code == status
        assert Preferences(db).list(actor) == before
    # Ownership and stale-version failures never spend a review call.
    count = len(reviews)
    assert client.patch(path, headers={'X-Demo-User-Id': users[1]},
                        json={'value_safe': 'Trả lời rõ ý.', 'version': 1}).status_code == 404
    assert client.patch(path, headers=headers, json={'value_safe': 'Trả lời rõ ý.', 'version': 999}).status_code == 409
    assert client.patch(path, headers=headers, json={'value_safe': 'Ưu tiên ví dụ ngắn.', 'version': 1}).status_code == 200
    assert len(reviews) == count
    assert client.patch(path, headers=headers, json={'value_safe': 'Tôi làm bác sĩ.', 'version': 1,
                        'category': 'presentation_only'}).status_code == 422
    assert Preferences(db).list(actor) == before
    for text in ('Tôi làm bác sĩ.', 'Trả lời rõ ý.'):
        with pytest.raises(ApiError):
            reviewed = review_note(text, reviewer)
            with db.connect() as conn:
                save_user_preference(conn, actor=actor, run_id=uuid4().hex, operation='note',
                    proposal=PreferenceProposal(key='presentation.other', value=text, evidence='Nhớ'),
                    user_message='Nhớ', reviewed_note=reviewed)
    with pytest.raises(ApiError) as unavailable:
        with db.connect() as conn:
            Preferences.save(conn, actor, uuid4().hex, 'note', 'presentation.other', 'Ưu tiên đoạn văn.')
    assert unavailable.value.status == 503 and Preferences(db).list(actor) == before


def test_ui_rechecks_version_after_slow_content_review(pg_database, users):
    db, actor = pg_database, users[0]
    safe = lambda _: {'category': 'presentation_only'}
    reviewed = review_note('Ưu tiên ví dụ ngắn.', safe)
    with db.connect() as conn:
        original = Preferences.save(conn, actor, uuid4().hex, 'note', 'presentation.examples',
                                    'Ưu tiên ví dụ ngắn.', reviewed_note=reviewed)
    def concurrent_review(value):
        Preferences(db, safe).update(actor, original['id'], 'Ưu tiên giải thích bằng lời.', 1)
        return {'category': 'presentation_only'}
    with pytest.raises(ApiError) as conflict:
        Preferences(db, concurrent_review).update(actor, original['id'], 'Ưu tiên chia ý.', 1)
    assert conflict.value.code == 'MEMORY_VERSION_CONFLICT'
    current = Preferences(db).list(actor)[0]
    assert current['version'] == 2 and current['value_safe'] == 'Ưu tiên giải thích bằng lời.'


def test_legacy_blocked_note_is_not_reused_or_echoed_by_duplicate_and_keep(pg_database, users):
    from psycopg.types.json import Jsonb
    from analytics_backend.memories.preferences import defaults
    db, actor = pg_database, users[0]
    unsafe = 'Tên tôi là Nguyễn Văn A, sinh ngày 01/01/1990.'
    with db.connect() as conn:
        conn.execute('INSERT INTO user_memories(user_id,key,value_safe) VALUES(%s,%s,%s)',
                     (actor, 'presentation.addressing', Jsonb(unsafe)))
    assert defaults(Preferences(db).list(actor), principal(db, actor)) == {}
    reviewed = review_note('Xưng tôi và gọi người dùng là bạn.', lambda _: {'category': 'presentation_only'})
    with db.connect() as conn:
        pending = Preferences.save(conn, actor, uuid4().hex, 'note', 'presentation.addressing', reviewed.value,
                                    equivalent_value=unsafe, reviewed_note=reviewed)
    assert pending['status'] == 'confirmation_required'
    assert unsafe not in str(pending)
    with db.connect() as conn:
        kept = Preferences.save(conn, actor, uuid4().hex, 'note', 'presentation.addressing', reviewed.value,
                                 confirmation=pending['expected'], keep=True)
    assert kept['status'] == 'kept' and kept['value_safe'] is None
    assert defaults(Preferences(db).list(actor), principal(db, actor)) == {}
