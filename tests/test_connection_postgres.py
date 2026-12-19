import psycopg
import pytest
from analytics_backend.config import Settings
from analytics_backend.database.connection import AppDatabase

pytestmark = pytest.mark.postgres


def test_sqlalchemy_pool_uses_dict_rows(pg_database):
    settings = Settings({})
    kw = psycopg.conninfo.conninfo_to_dict(pg_database.dsn)
    settings.db_kwargs = lambda **_: {**kw, 'password': kw.get('password', '')}
    db = AppDatabase(settings)
    try:
        for _ in range(2):
            with db.connect() as conn:
                assert conn.execute('SELECT 42 AS value').fetchone() == {'value': 42}
    finally:
        db.close()


def test_backend_preserves_original_schema(pg_database, users):
    from uuid import uuid4
    from analytics_backend.database.repositories import Repository
    from analytics_backend.schemas.api import CreateRun
    from analytics_backend.worker import Worker
    from analytics_backend.schemas.uc01 import SQLAnswer, IntentSpec
    from analytics_db_tools.contracts import ExecutionResult

    def layout():
        with pg_database.connect() as conn:
            columns = conn.execute('''SELECT table_name,column_name,data_type,is_nullable,column_default
                FROM information_schema.columns WHERE table_schema='public'
                ORDER BY table_name,ordinal_position''').fetchall()
            indexes = conn.execute("SELECT tablename,indexname,indexdef FROM pg_indexes WHERE schemaname='public' ORDER BY indexname").fetchall()
            return columns, indexes

    original = layout()
    columns = {r['column_name'] for r in original[0] if r['table_name'] in ('sessions', 'runs')}
    assert not columns & {'pinned', 'options_json', 'output_json', 'interaction_json', 'graph_state_json', 'event_seq'}
    repo = Repository(pg_database)
    sid = repo.create_session(users[0], 'Original schema')['session_id']
    rid = repo.create_run(users[0], sid, CreateRun(question='Thiếu nguồn Ads'), uuid4().hex, 'req')['run_id']
    assert repo.update_session(users[0], sid, {'pinned': True})['pinned']
    assert Repository(pg_database).session(users[0], sid, 'req')['pinned']

    class Agent:
        def run(self, *args, **kwargs):
            return SQLAnswer(intent=IntentSpec(cannot_answer_reason='Thiếu nguồn'), status='cannot_answer',
                             answer_text='Thiếu nguồn dữ liệu.'), ExecutionResult(), {}

    worker = Worker(pg_database, Settings({}), agent_factory=Agent)
    while worker.run_once():
        pass
    snapshot = Repository(pg_database).run(users[0], rid, 'new_request')
    assert snapshot['result']['sql_answer']['answer_text'] == 'Thiếu nguồn dữ liệu.'
    assert layout() == original
