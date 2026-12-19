from contextlib import contextmanager
from threading import Event
from uuid import uuid4
from tempfile import TemporaryDirectory
from pathlib import Path
from unittest.mock import patch
import json
import secrets

import psycopg
from psycopg import sql

from .common import ROOT, Config, IngestionError, emit, ingestion_lock
from .resources import choose_workers
from .schema import parse_plan, prepare, table_counts, build_indexes
from .seed_app import seed, HASHER, DEMO_USERS
from .vietket import Source, copy_table, load_dataset, reload_dataset, sample_source


@contextmanager
def temporary_database(config, role):
    # Only this context creates/drops DBs. Names are generated, never user supplied.
    name = f'ingestion_sample_{role}_{uuid4().hex[:12]}'
    if role not in ('business', 'app') or not name.startswith('ingestion_sample_'):
        raise IngestionError('Invalid sample database')
    owner = 'analytics_migrator' if role == 'business' else 'app_migrator'
    created = False
    with config.connect('admin', 'postgres') as admin:
        try:
            admin.execute(sql.SQL('CREATE DATABASE {} OWNER {} TEMPLATE template0').format(
                sql.Identifier(name), sql.Identifier(owner)))
            created = True
            admin.execute(sql.SQL('REVOKE ALL ON DATABASE {} FROM PUBLIC').format(sql.Identifier(name)))
            admin.execute(sql.SQL('GRANT CONNECT ON DATABASE {} TO {}, data_loader').format(
                sql.Identifier(name), sql.Identifier(owner)))
            yield name
        finally:
            if created:
                admin.execute(sql.SQL('DROP DATABASE {}').format(sql.Identifier(name)))
                emit('sample_database_removed', database=name)


def run_sample(config, source_path, orders, requested):
    business_plan = parse_plan('vietket_analytics')
    source = sample_source(Source(source_path, business_plan), orders)
    with temporary_database(config, 'business') as database:
        with config.connect('business', database) as control, ingestion_lock(control):
            profile = choose_workers(control, requested)
            emit('resource_profile', **profile)
            prepare(control, business_plan)
            control.execute('GRANT USAGE ON SCHEMA public TO data_loader')
            control.execute('GRANT SELECT, INSERT, UPDATE, DELETE, TRUNCATE ON ALL TABLES IN SCHEMA public TO data_loader')
            # Prove COPY is atomic: one valid row followed by a duplicate PK.
            row = source.sample['regions'][0]
            bad = Source(source.path, business_plan, {'regions': [row, row]})
            try:
                copy_table(config, database, bad, 'regions', Event())
            except psycopg.errors.UniqueViolation:
                pass
            else:
                raise IngestionError('Expected sample rollback test to fail')
            if table_counts(control, business_plan)['regions'] != 0:
                raise IngestionError('COPY rollback test left data behind')
            emit('sample_rollback_passed')
            with TemporaryDirectory(dir=ROOT / '_local') as directory:
                journal = Path(directory) / 'sample-progress.json'
                real_copy = copy_table

                def interrupted_copy(*args, **kwargs):
                    if args[3] == 'payments':
                        raise IngestionError('Injected sample interruption')
                    return real_copy(*args, **kwargs)

                with patch('data.ingestion.vietket.copy_table', side_effect=interrupted_copy):
                    try:
                        load_dataset(config, database, source, control, profile['workers'], journal)
                    except IngestionError:
                        if not journal.exists():
                            raise
                        progress = json.loads(journal.read_text(encoding='utf-8'))
                        if not progress['loaded'] or 'payments' in progress['loaded']:
                            raise IngestionError('Interruption test did not leave the expected partial progress')
                    else:
                        raise IngestionError('Interruption test did not stop')
                emit('sample_interruption_passed')
                counts = load_dataset(config, database, source, control, profile['workers'], journal, resume=True)
                load_dataset(config, database, source, control, 1, journal, resume=True)
                load_dataset(config, database, source, control, 1, journal, auto=True)
                emit('sample_resume_passed')
                try:
                    reload_dataset(config, database, source, control, 1, journal, 'wrong')
                except IngestionError:
                    pass
                else:
                    raise IngestionError('Reload accepted an incorrect database confirmation')
                # This is only the small selected sample in a temporary DB.
                reloaded = reload_dataset(config, database, source, control, profile['workers'], journal, database)
                if reloaded != counts:
                    raise IngestionError('Sample reload changed row counts')
                emit('sample_auto_and_reload_passed')
            # Index creation must also be safe to repeat after an interrupted run.
            build_indexes(control, business_plan)
            # Default load must refuse to append to the already populated tables.
            try:
                load_dataset(config, database, source, control, 1)
            except IngestionError as exc:
                if not str(exc).startswith('Unrecorded or changed data:'):
                    raise
            else:
                raise IngestionError('Repeated load did not reject nonempty tables')
            emit('sample_repeat_load_refused', orders=counts['orders'], rows=sum(counts.values()))
    app_plan = parse_plan('analytics_app')
    # Tests never read or change the user's real application passwords.
    first_password, second_password = secrets.token_urlsafe(24), secrets.token_urlsafe(24)
    sample_config = Config({**config.values, 'ALL_PASSWORD': first_password})
    with temporary_database(config, 'app') as database:
        with config.connect('app', database) as conn, ingestion_lock(conn):
            # Exercise upgrading an already-created twelve-table handed-off schema.
            prepare(conn, parse_plan('analytics_app', app_plan.path))
            mapping = seed(conn, app_plan, sample_config)
            before = dict(conn.execute('SELECT user_id,password_hash FROM demo_user_credentials').fetchall())
            seed(conn, app_plan, Config({}))  # Existing passwords need no env and must stay unchanged.
            if conn.execute('SELECT count(*) FROM demo_users').fetchone()[0] != len(DEMO_USERS):
                raise IngestionError('Demo seed is not idempotent')
            after = dict(conn.execute('SELECT user_id,password_hash FROM demo_user_credentials').fetchall())
            if before != after or not all(HASHER.verify(value, first_password) for value in after.values()):
                raise IngestionError('Seed overwrote a password without reset')
            seed(conn, app_plan, Config({'ALL_PASSWORD': second_password}), reset_password=True)
            hashes = [r[0] for r in conn.execute('SELECT password_hash FROM demo_user_credentials')]
            if not all(HASHER.verify(value, second_password) for value in hashes):
                raise IngestionError('Demo password reset verification failed')
            if conn.execute("SELECT count(DISTINCT region_scope) FROM demo_users WHERE role='regional_manager'").fetchone()[0] != 3:
                raise IngestionError('Demo managers do not cover three regions')
            emit('sample_password_checks_passed', users=len(DEMO_USERS))
            user_id = mapping[0]['database_id']
            try:
                with conn.transaction():
                    session = conn.execute('INSERT INTO sessions(user_id) VALUES(%s) RETURNING id', (user_id,)).fetchone()[0]
                    for _ in range(2):
                        conn.execute('INSERT INTO runs(session_id,requested_by,question) VALUES(%s,%s,%s)',
                                     (session, user_id, 'Sample constraint check'))
            except psycopg.errors.UniqueViolation:
                pass
            else:
                raise IngestionError('Active-run uniqueness test did not reject the second run')
            if conn.execute('SELECT count(*) FROM sessions').fetchone()[0] != 0:
                raise IngestionError('App constraint test did not roll back')
            emit('sample_app_checks_passed')
    emit('sample_complete', main_databases_unchanged=True, rag_skipped=True)
