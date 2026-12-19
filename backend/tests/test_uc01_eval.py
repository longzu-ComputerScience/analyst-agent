import hashlib
import json
import sys
from types import SimpleNamespace

import pytest

from analytics_backend.config import Settings
from analytics_backend.evaluation_dashboard import snapshots
from analytics_db_tools.contracts import ExecutionResult, SchemaInfo
from analytics_db_tools.output_safety import safe_trace, trace_sink
from evals.uc01 import runner


@pytest.mark.parametrize(('suite', 'case_id'), [('full', 'UC01-M01'), ('smoke', 'UC01-EVAL-01')])
def test_benchmark_rejects_stale_gold_before_creating_model(tmp_path, monkeypatch, capsys, suite, case_id):
    folder = tmp_path / 'gold' / 'fixture'
    folder.mkdir(parents=True)
    (folder / f'{case_id}.json').write_text(json.dumps({
        'case_id': case_id, 'dataset_snapshot': 'fixture', 'schema_version': 'old', 'rows': [],
    }), encoding='utf-8')
    monkeypatch.setattr(runner.Settings, 'read', lambda: Settings({'MCP_READER_PASSWORD': 'fixture'}))
    monkeypatch.setattr(runner, 'GetTableSchemaTool', lambda db: SimpleNamespace(run=lambda: SchemaInfo(tables=[])))

    def forbidden_model(settings):
        pytest.fail('Stale gold must be rejected before the model is created')

    monkeypatch.setattr(runner, 'OpenAIModel', forbidden_model)
    monkeypatch.setattr(sys, 'argv', [
        'runner', '--suite', suite, '--case-id', case_id, '--snapshot', 'fixture', '--output', str(tmp_path),
    ])
    with pytest.raises(SystemExit) as error:
        runner.main()
    assert error.value.code == 2
    assert f'{case_id}: gold schema version differs' in capsys.readouterr().err


def test_gold_matches_current_sql_and_accepts_legacy_files_with_matching_metadata(tmp_path):
    case = {'id': 'fixture', 'gold_sql': 'SELECT 1 AS n'}
    gold_path = tmp_path / 'fixture.json'
    gold = {'case_id': 'fixture', 'dataset_snapshot': 'v2', 'schema_version': 'current', 'rows': [{'n': 1}]}
    gold_path.write_text(json.dumps(gold), encoding='utf-8')
    assert runner.load_gold(case, tmp_path, 'v2', 'current') == [{'n': 1}]

    gold['gold_sql_sha256'] = runner.sql_hash(case)
    gold_path.write_text(json.dumps(gold), encoding='utf-8')
    assert runner.load_gold(case, tmp_path, 'v2', 'current') == [{'n': 1}]
    with pytest.raises(ValueError, match='gold SQL changed'):
        runner.load_gold({**case, 'gold_sql': 'SELECT 2 AS n'}, tmp_path, 'v2', 'current')


@pytest.mark.parametrize(('status', 'expected_rows', 'actual_rows', 'passed', 'failure'), [
    ('ok', [{'n': 10}], [{'n': 10}], True, None),
    ('ok', [{'n': 10}], [{'n': 21}], False, 'value_or_row_set_mismatch'),
    ('no_data', [], [], False, 'status_mismatch'),
])
def test_smoke_requires_expected_status_and_gold_rows(
    tmp_path, monkeypatch, status, expected_rows, actual_rows, passed, failure,
):
    case_id = 'UC01-EVAL-01'
    schema = SchemaInfo(tables=[])
    folder = tmp_path / 'gold' / 'fixture'
    folder.mkdir(parents=True)
    (folder / f'{case_id}.json').write_text(json.dumps({
        'case_id': case_id,
        'dataset_snapshot': 'fixture',
        'schema_version': hashlib.sha256(schema.model_dump_json().encode()).hexdigest(),
        'rows': expected_rows,
    }), encoding='utf-8')
    settings = Settings({'MCP_READER_PASSWORD': 'fixture', 'EVAL_DASHBOARD_DIR': str(tmp_path / 'dashboard')})
    monkeypatch.setattr(runner.Settings, 'read', lambda: settings)
    monkeypatch.setattr(runner, 'GetTableSchemaTool', lambda db: SimpleNamespace(run=lambda: schema))
    monkeypatch.setattr(runner, 'OpenAIModel', lambda settings: SimpleNamespace(output_repairs=0, tokens={}))

    class Agent:
        def __init__(self, *args, **kwargs):
            pass

        def run(self, question, principal, request_id):
            safe_trace(stage='execute_sql', duration_ms=7)
            answer = SimpleNamespace(status=status, attempts=1)
            return answer, ExecutionResult(success=True, data=actual_rows, row_count=len(actual_rows)), {}

    monkeypatch.setattr(runner, 'UC01Agent', Agent)
    monkeypatch.setattr(sys, 'argv', [
        'runner', '--suite', 'smoke', '--case-id', case_id, '--snapshot', 'fixture', '--output', str(tmp_path),
    ])
    runner.main()
    report_path, = tmp_path.glob('smoke-*.json')
    record, = json.loads(report_path.read_text(encoding='utf-8'))['cases']
    assert record['passed'] is passed
    assert record.get('failure_class') == failure
    snapshot, = snapshots(settings)
    assert (snapshot.suite, snapshot.mode) == ('UC01-smoke', 'postgres')
    case, = snapshot.cases
    assert case.passed is case.ex_passed is passed
    assert case.trace == [{'stage': 'execute_sql', 'duration_ms': 7}]
    assert trace_sink.get() is None
