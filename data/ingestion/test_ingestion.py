from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase, main
from unittest.mock import Mock, patch

from pglast import parse_sql

from .common import ROOT, Config, IngestionError
from .resources import choose_workers
from .schema import Column, Table, canonical_index, parse_plan
from .vietket import Progress, convert


class IngestionTests(TestCase):
    def test_handed_off_sql_is_parsed_without_createdb_or_transaction(self):
        expected = [('vietket_analytics', 15), ('analytics_app', 14), ('analytics_rag', 5)]
        for name, tables in expected:
            plan = parse_plan(name)
            self.assertEqual(len(plan.tables), tables)
            self.assertFalse(any(s.startswith(('CREATE DATABASE', 'BEGIN', 'COMMIT')) for s in plan.ddl))
            self.assertIn(f'CREATE DATABASE {name};', plan.path.read_text(encoding='utf-8-sig'))
        plan = parse_plan('analytics_app')
        self.assertTrue(any('uq_runs_one_active_per_session' in statement for statement in plan.ddl))
        self.assertFalse(any(name == 'uq_runs_one_active_per_session' for name, _ in plan.indexes))
        self.assertEqual(len(parse_plan('analytics_app', plan.path).tables), 12)

    def test_all_password_overrides_only_demo_passwords(self):
        config = Config({'ALL_PASSWORD': 'shared-test', 'DEMO_NORTH_PASSWORD': 'individual-test', 'POSTGRES_PASSWORD': 'db-test'})
        self.assertEqual(config.demo_password('DEMO_NORTH_PASSWORD'), 'shared-test')
        self.assertEqual(config.values['POSTGRES_PASSWORD'], 'db-test')
        config.values['ALL_PASSWORD'] = ''
        self.assertEqual(config.demo_password('DEMO_NORTH_PASSWORD'), 'individual-test')
        with self.assertRaises(IngestionError):
            config.demo_password('DEMO_HR_PASSWORD')
        self.assertNotIn('individual-test', repr(config))

    def test_source_and_mode_configuration(self):
        config = Config({'INGESTION_SOURCE': '_local/example', 'INGESTION_WORKERS': '2', 'INGESTION_MODE': 'resume'})
        self.assertEqual(config.source_path(), (ROOT / '_local/example').resolve())
        self.assertEqual(config.source_path('_local/override'), (ROOT / '_local/override').resolve())
        self.assertEqual(config.workers(), '2')
        self.assertEqual(config.workers('1'), '1')
        self.assertEqual(config.mode(), 'resume')
        self.assertEqual(config.mode('auto'), 'auto')
        with self.assertRaises(IngestionError):
            Config({'INGESTION_MODE': 'reload'}).mode()

    def test_parser_does_not_split_semicolons_in_strings(self):
        with TemporaryDirectory(dir=ROOT / '_local') as folder:
            path = Path(folder) / 'fixture.sql'
            path.write_text("CREATE DATABASE fixture; BEGIN; CREATE TABLE t(id integer); COMMENT ON TABLE t IS 'one;two'; COMMIT;", encoding='utf-8')
            plan = parse_plan('fixture', path)
            self.assertEqual(len(plan.ddl), 2)
            self.assertIn('one;two', plan.ddl[1])
            path.write_text('CREATE DATABASE wrong; CREATE TABLE t(id integer);', encoding='utf-8')
            with self.assertRaises(IngestionError):
                parse_plan('fixture', path)

    def test_integer_conversion_rejects_fraction_and_preserves_null(self):
        table = Table('products', [Column('quantity', 'int4', (), False)])
        self.assertEqual(convert(['123.0'], table), [123])
        self.assertEqual(convert([''], table), [None])
        for bad in ('123.5', 'NaN', 'Infinity', str(2**31)):
            with self.assertRaises(IngestionError):
                convert([bad], table)
        with self.assertRaises(IngestionError) as ctx:
            convert(['private-value'], table)
        self.assertNotIn('private-value', str(ctx.exception))

    def test_text_codes_and_source_timezone(self):
        table = Table('customer', [Column('phone', 'varchar', (32,), True)])
        self.assertEqual(convert(['0012345'], table), ['0012345'])
        with self.assertRaises(IngestionError):
            convert([''], table)
        time = Table('orders', [Column('time', 'timestamp', (), True)])
        with self.assertRaises(IngestionError):
            convert(['2026-01-01T00:00:00+07:00'], time)

    def test_journal_refuses_source_change_and_accidental_append(self):
        with TemporaryDirectory(dir=ROOT / '_local') as folder:
            path = Path(folder) / 'progress.json'
            journal = Progress(path, {'sql': 'v1'}, False)
            journal.record('orders', 10)
            resumed = Progress(path, {'sql': 'v1'}, True)
            self.assertEqual(resumed.data['loaded']['orders'], 10)
            with self.assertRaises(IngestionError):
                Progress(path, {'sql': 'v2'}, True)
            with self.assertRaises(IngestionError):
                Progress(path, {'sql': 'v1'}, False)

    def test_auto_workers_fall_back_when_docker_unavailable(self):
        conn = Mock()
        conn.execute.return_value.fetchone.side_effect = [('100',), (6,)]
        with patch('data.ingestion.resources.subprocess.run', side_effect=OSError):
            self.assertEqual(choose_workers(conn)['workers'], 1)

    def test_docker_utf8_output_survives_windows_default_encoding(self):
        import json
        import subprocess
        import sys
        real_run = subprocess.run
        info = json.dumps({'NCPU': 4, 'MemTotal': 8 * 1024**3,
                           'DockerRootDir': 'D:/ĐỒ ÁN'}, ensure_ascii=False).encode('utf-8')
        def docker_output(command, **kwargs):
            # Exercise real pipe decoding, emulating the user's Windows default.
            kwargs.setdefault('encoding', 'cp1252')
            output = info if command[1] == 'info' else b''
            script = f'import sys; sys.stdout.buffer.write({output!r})'
            return real_run([sys.executable, '-c', script], **kwargs)
        conn = Mock()
        conn.execute.return_value.fetchone.side_effect = [('100',), (6,)]
        with patch('data.ingestion.resources.subprocess.run', side_effect=docker_output), \
             patch('data.ingestion.resources.psutil.virtual_memory', return_value=Mock(available=10 * 1024**3)), \
             patch('data.ingestion.resources.os.cpu_count', return_value=8):
            profile = choose_workers(conn)
        self.assertEqual(profile['docker_cpu'], 4)
        self.assertEqual(profile['workers'], 2)

    def test_worker_cap_uses_memory_and_container_quota(self):
        import json
        responses = [
            Mock(stdout=json.dumps({'NCPU': 20, 'MemTotal': 12 * 1024**3})),
            Mock(stdout='container-id'),
            Mock(stdout=json.dumps({'NanoCpus': 4_000_000_000, 'Memory': 8 * 1024**3})),
        ]
        conn = Mock()
        conn.execute.return_value.fetchone.side_effect = [('100',), (6,)]
        with patch('data.ingestion.resources.subprocess.run', side_effect=responses), \
             patch('data.ingestion.resources.psutil.virtual_memory', return_value=Mock(available=10 * 1024**3)), \
             patch('data.ingestion.resources.os.cpu_count', return_value=20):
            self.assertEqual(choose_workers(conn)['workers'], 2)

    def test_index_comparison_handles_postgresql_text_coercion(self):
        expected = parse_sql("CREATE INDEX ix ON public.jobs USING btree(lease_until) WHERE state='claimed'")[0].stmt
        observed = parse_sql("CREATE INDEX ix ON public.jobs USING btree(lease_until) WHERE ((state)::text='claimed'::text)")[0].stmt
        wrong = parse_sql("CREATE INDEX ix ON public.jobs USING btree(lease_until) WHERE state='queued'")[0].stmt
        self.assertEqual(canonical_index(expected), canonical_index(observed))
        self.assertNotEqual(canonical_index(expected), canonical_index(wrong))

    def test_unique_partial_index_in_list_matches_postgresql_any_array(self):
        original = "CREATE UNIQUE INDEX uq ON public.runs USING btree(session_id) WHERE status IN ('queued','running')"
        catalog = "CREATE UNIQUE INDEX uq ON public.runs USING btree(session_id) WHERE ((status)::text = ANY ((ARRAY['queued'::character varying,'running'::character varying])::text[]))"
        self.assertEqual(canonical_index(parse_sql(original)[0].stmt), canonical_index(parse_sql(catalog)[0].stmt))


if __name__ == '__main__':
    main()
