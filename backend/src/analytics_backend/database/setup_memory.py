"""Idempotent UC04 upgrade. Run as app_migrator, never as the runtime role."""
import psycopg
from psycopg.rows import dict_row
from langgraph.checkpoint.postgres import PostgresSaver
from analytics_backend.config import Settings, ROOT


def setup_checkpointer(conn, grant_runtime=True):
    # Library setup contains CREATE INDEX CONCURRENTLY, so it requires autocommit.
    conn.execute('CREATE SCHEMA IF NOT EXISTS agent_checkpoints')
    conn.execute('SET search_path TO agent_checkpoints,public')
    PostgresSaver(conn).setup()
    conn.execute('SET search_path TO public')
    if grant_runtime:
        conn.execute('GRANT USAGE ON SCHEMA agent_checkpoints TO app_runtime')
        conn.execute('GRANT SELECT,INSERT,UPDATE,DELETE ON ALL TABLES IN SCHEMA agent_checkpoints TO app_runtime')


def main():
    settings = Settings.read()
    kw = settings.db_kwargs()
    kw.update(user='app_migrator', password=settings.required('APP_MIGRATOR_PASSWORD'))
    with psycopg.connect(**kw, autocommit=True, row_factory=dict_row) as conn:
        with conn.transaction():
            conn.execute("SELECT pg_advisory_xact_lock(hashtext('uc04-schema-upgrade'))")
            if not conn.execute("SELECT to_regclass('public.session_memory') AS name").fetchone()['name']:
                conn.execute((ROOT / 'data/ingestion/migrations/002_uc04_session_memory.sql').read_text(encoding='utf-8'))
        setup_checkpointer(conn)
    print('UC04 schema and checkpointer ready.')


if __name__ == '__main__':
    main()
