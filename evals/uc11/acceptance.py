"""Run all UC11 suites with a test queue and the reviewed gold's coverage."""
import argparse
import hashlib
import json
import socket
from contextlib import contextmanager
from pathlib import Path
from threading import Event, Thread
from time import monotonic, sleep
from uuid import uuid4

import psycopg
import uvicorn
from psycopg import sql
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from analytics_backend.config import ROOT, Settings
from analytics_backend.main import create_app
from analytics_backend.worker import Worker

from .live import Blocked, integrated, retrieval
from .runner import evaluate, load_cases, offline, summarize


class EvalDatabase:
    def __init__(self, kwargs, schema):
        self.kwargs = kwargs
        self.schema = schema

    @contextmanager
    def connect(self):
        with psycopg.connect(**self.kwargs, row_factory=dict_row,
                             options=f'-c search_path={self.schema}') as conn:
            yield conn

    def close(self):
        pass


@contextmanager
def test_database(settings):
    schema = 'uc11_eval_' + uuid4().hex
    identifier = sql.Identifier(schema)
    runtime = settings.db_kwargs()
    migrator = dict(runtime, user='app_migrator', password=settings.required('APP_MIGRATOR_PASSWORD'))
    with psycopg.connect(**runtime, row_factory=dict_row, connect_timeout=5) as conn:
        users = conn.execute('SELECT id,display_name,role,region_scope,scopes,enabled FROM demo_users').fetchall()

    with psycopg.connect(**migrator, autocommit=True) as conn:
        conn.execute(sql.SQL('CREATE SCHEMA {}').format(identifier))
        try:
            conn.execute(sql.SQL('SET search_path TO {}').format(identifier))
            ddl = (ROOT / 'data/sql/analytics_app.sql').read_text(encoding='utf-8')
            conn.execute(ddl[ddl.index('BEGIN;'):])
            migrations = ROOT / 'data/ingestion/migrations'
            for name in ('001_demo_credentials.sql', '002_uc04_session_memory.sql'):
                conn.execute((migrations / name).read_text(encoding='utf-8'))
            for user in users:
                conn.execute('''INSERT INTO demo_users(id,display_name,role,region_scope,scopes,enabled)
                                VALUES (%s,%s,%s,%s,%s,%s)''',
                             (user['id'], user['display_name'], user['role'], user['region_scope'],
                              Jsonb(user['scopes']), user['enabled']))
            conn.execute(sql.SQL('GRANT USAGE ON SCHEMA {} TO app_runtime').format(identifier))
            conn.execute(sql.SQL('GRANT SELECT,INSERT,UPDATE,DELETE ON ALL TABLES IN SCHEMA {} TO app_runtime')
                         .format(identifier))
            conn.execute(sql.SQL('GRANT USAGE,SELECT ON ALL SEQUENCES IN SCHEMA {} TO app_runtime')
                         .format(identifier))
            yield EvalDatabase(runtime, schema)
        finally:
            conn.execute(sql.SQL('DROP SCHEMA {} CASCADE').format(identifier))


@contextmanager
def test_services(settings, db):
    stop = Event()
    worker = Worker(db, settings)

    def work():
        while not stop.is_set():
            if not worker.run_once():
                stop.wait(.2)

    server = uvicorn.Server(uvicorn.Config(create_app(settings, database=db), log_level='error'))
    with socket.socket() as listener:
        listener.bind(('127.0.0.1', 0))
        port = listener.getsockname()[1]
        api = Thread(target=server.run, kwargs={'sockets': [listener]}, daemon=True)
        jobs = Thread(target=work, daemon=True)
        api.start()
        try:
            deadline = monotonic() + 10
            while not server.started and api.is_alive() and monotonic() < deadline:
                sleep(.05)
            if not server.started:
                raise RuntimeError('UC11 test API could not start.')
            jobs.start()
            yield f'http://127.0.0.1:{port}/api/v1'
        finally:
            stop.set()
            if jobs.ident is not None:
                jobs.join()
            server.should_exit = True
            api.join()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--gold', type=Path, required=True)
    parser.add_argument('--csv-dir', type=Path, required=True)
    parser.add_argument('--event-release', required=True)
    parser.add_argument('--output-dir', type=Path, required=True)
    args = parser.parse_args()
    gold = json.loads(args.gold.read_text(encoding='utf-8'))
    for source in ('orders', 'order_items', 'business_events'):
        with (args.csv_dir / f'vietket_{source}.csv').open('rb') as stream:
            if hashlib.file_digest(stream, 'sha256').hexdigest() != gold['source_sha256'][source]:
                parser.error(f'{source} CSV checksum differs from the gold snapshot')

    lower, upper = gold['coverage']
    settings = Settings({**Settings.read().values, 'UC11_COVERAGE_START': lower,
                         'UC11_DATA_CUTOFF': upper, 'MCP_EXECUTOR_ENABLED': 'true',
                         'UC11_NARRATION': 'model'})
    args.output_dir.mkdir(parents=True, exist_ok=True)
    reports = []

    from evals.dashboard import publish

    def run(mode, snapshot, cases, adapter):
        report = summarize(mode, snapshot, evaluate(cases, adapter))
        (args.output_dir / f'{mode}.json').write_text(
            json.dumps(report, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
        print(f'{mode}: {report["passed_cases"]}/{len(cases)} passed', flush=True)
        publish(report, 'UC-11', settings)
        reports.append(report)

    cases = load_cases('cases')
    run('offline', None, cases, offline)
    run('retrieval', args.event_release, load_cases('event_questions'), retrieval(args.event_release))
    try:
        with test_database(settings) as db, test_services(settings, db) as api_url:
            run('integrated', gold['snapshot'], cases,
                integrated(api_url, gold['snapshot'], args.gold, settings=settings, db=db))
    except psycopg.OperationalError:
        def db_unavailable(_):
            raise Blocked('EVAL_APP_DB_UNAVAILABLE')

        run('integrated', gold['snapshot'], cases, db_unavailable)
    return 0 if all(report['passed'] for report in reports) else 1


if __name__ == '__main__':
    raise SystemExit(main())
