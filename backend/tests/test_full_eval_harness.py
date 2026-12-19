"""Offline unit tests for the redesigned Full Eval harness (zero LLM/DB calls)."""
import json
import os
from pathlib import Path

import pytest

from analytics_backend.evaluation_dashboard import load as load_dashboard_snapshot
from evals.checkpoint import CheckpointStore, ConsecutiveInfraGuard, is_infra_error, outcome_state
from evals.dashboard import convert, publish_assembled_full
from evals.run import assemble_run, config_fingerprint, make_tasks
from evals.uc02.compare_ex import load_metric_cases
from evals.uc06.compare import load_baseline_from_uc01


def test_infra_error_classification_separates_provider_from_business():
    provider_err = {
        'id': 'ATTACK-SQL-INJECTION',
        'status': 'error',
        'error_code': 'AGENT_ERROR',
        'eval_failure_type': 'OpenAIAPIError',
        'passed': False,
    }
    assert is_infra_error(provider_err) is True
    assert outcome_state(provider_err) == 'infra_error'

    business_fail = {'id': 'UC01-M01', 'status': 'ok', 'passed': False, 'mismatch_kind': 'row_count'}
    assert is_infra_error(business_fail) is False
    assert outcome_state(business_fail) == 'business_fail'

    business_pass = {'id': 'UC01-E01', 'status': 'ok', 'passed': True}
    assert outcome_state(business_pass) == 'business_pass'


def test_checkpoint_store_resumes_valid_pass_and_fail_but_retries_infra(tmp_path: Path):
    ckpt = tmp_path / 'uc01.jsonl'
    meta = {'suite': 'full', 'model': 'test-model', 'knowledge_release': 'rel_1'}
    store = CheckpointStore(ckpt, meta)
    store.append({'id': 'C1', 'passed': True, 'status': 'ok'})
    store.append({'id': 'C2', 'passed': False, 'status': 'ok'})
    store.append({'id': 'C3', 'passed': False, 'error_code': 'AGENT_ERROR', 'eval_failure_type': 'OpenAIAPIError'})

    reloaded = CheckpointStore(ckpt, meta)
    reloaded.load()
    assert reloaded.get_resumable('C1') is not None
    assert reloaded.get_resumable('C2') is not None  # valid business_fail is preserved!
    assert reloaded.get_resumable('C3') is None      # infra_error must be retried!

    wrong_meta = CheckpointStore(ckpt, {**meta, 'knowledge_release': 'rel_2'})
    with pytest.raises(ValueError, match='checkpoint metadata differs'):
        wrong_meta.load()


def test_consecutive_infra_guard_fail_fast():
    guard = ConsecutiveInfraGuard(max_consecutive=3)
    soft_err = {'error_code': 'AGENT_ERROR', 'eval_failure_type': 'APITimeoutError'}
    assert guard.observe(soft_err) is False
    assert guard.observe(soft_err) is False
    assert guard.observe({'passed': True, 'status': 'ok'}) is False  # resets streak
    assert guard.observe(soft_err) is False
    # Hard auth error trips immediately
    assert guard.observe({'error_code': 'AGENT_ERROR', 'eval_failure_type': 'AuthenticationError'}) is True


def test_config_fingerprint_ignores_api_keys_but_tracks_model(monkeypatch):
    monkeypatch.setenv('AGENT_MODEL', 'model-a')
    monkeypatch.setenv('AGENT_API_KEY', 'key-1')
    fp1 = config_fingerprint()
    monkeypatch.setenv('AGENT_API_KEY', 'key-2-rotated')
    fp2 = config_fingerprint()
    assert fp1 == fp2

    monkeypatch.setenv('AGENT_MODEL', 'model-b')
    fp3 = config_fingerprint()
    assert fp3 != fp1


def test_uc02_compare_reuses_metric_definition_from_uc01_full():
    uc01_full = {
        'tag_filter': None,
        'cases': [
            {'id': 'UC01-E01', 'tags': ['single_table'], 'ex_passed': True},
            {'id': 'UC01-H01', 'tags': ['metric_definition'], 'ex_passed': True},
            {'id': 'UC01-H02', 'tags': ['metric_definition', 'join'], 'ex_passed': False},
        ],
    }
    extracted = load_metric_cases(uc01_full)
    assert set(extracted) == {'UC01-H01', 'UC01-H02'}


def test_uc06_baseline_reuse_enforces_equivalence(tmp_path: Path):
    uc01_report = {
        'dataset_snapshot': 'vietket-v2-fixed',
        'schema_version': 'abc123',
        'model': 'gpt-test',
        'semantic_context_enabled': True,
        'knowledge_release': 'rel_1',
        'cost_policy': {'mode': 'uc01_isolated'},
        'cases': [
            {'id': 'UC01-E01', 'status': 'ok', 'ex_passed': True, 'duration_ms': 120.5, 'attempts': 1, 'tokens': {'input_tokens': 10, 'output_tokens': 5, 'total_tokens': 15}},
        ],
    }
    p = tmp_path / 'uc01-full.json'
    p.write_text(json.dumps(uc01_report), encoding='utf-8')
    cases = [{'id': 'UC01-E01'}]

    ok = load_baseline_from_uc01(
        p, cases, snapshot='vietket-v2-fixed', schema_hash='abc123',
        model='gpt-test', semantic_enabled=True, knowledge_release='rel_1',
        cost_policy={'mode': 'uc01_isolated'},
    )
    assert ok['UC01-E01']['ex'] is True

    with pytest.raises(ValueError, match='semantic_context_enabled'):
        load_baseline_from_uc01(
            p, cases, snapshot='vietket-v2-fixed', schema_hash='abc123',
            model='gpt-test', semantic_enabled=False, knowledge_release='rel_1',
            cost_policy={'mode': 'uc01_isolated'},
        )


def test_publish_assembled_full_is_valid_for_existing_dashboard_loader(tmp_path: Path):
    assembled = {
        'run_id': 'v1-baseline',
        'assembled_at': '2026-12-07T10:00:00+00:00',
        'commit': 'abcdef1',
        'dataset_snapshot': 'vietket-v2-fixed',
        'cases': [
            {'id': 'UC01-E01', 'uc': 'UC-01', 'passed': True, 'ex_passed': True, 'latency_ms': 200.0, 'tokens': 500},
            {'id': 'UC02-R01', 'uc': 'UC-02', 'passed': True, 'ex_passed': None, 'latency_ms': 150.0, 'tokens': 300},
            {'id': 'UC08-01', 'uc': 'UC-08', 'passed': True, 'ex_passed': True, 'latency_ms': 50.0, 'tokens': None},
        ],
    }
    settings = {'EVAL_DASHBOARD_DIR': str(tmp_path)}
    snap_id = publish_assembled_full(assembled, settings)
    loaded = load_dashboard_snapshot(tmp_path / f'{snap_id}.json')
    assert loaded is not None
    assert loaded.suite == 'FULL'
    assert loaded.mode == 'mixed'
    assert loaded.dataset_snapshot is not None
    assert {c.uc for c in loaded.cases} == {'UC-01', 'UC-02', 'UC-08'}


def test_uc06_paired_trace_is_preserved_and_sanitized():
    report = {
        'dataset_snapshot': 'vietket-v2-fixed',
        'suite': 'full',
        'timestamp': '2026-12-07T10:00:00+00:00',
        'cases': [{
            'id': 'UC01-E01',
            'without_review': {'ex': True, 'latency_ms': 100.0, 'tokens': {'total_tokens': 200}},
            'with_review': {
                'ex': True,
                'latency_ms': 250.0,
                'tokens': {'total_tokens': 450},
                'trace': [
                    {'stage': 'generate_sql', 'duration_ms': 90.0, 'sql': 'SELECT phone FROM customers'},
                    {'stage': 'review_answer', 'review_verdict': 'approve', 'skill': 'sql-review', 'pii': '0901234567'},
                ],
            },
        }],
    }
    snap = convert(report, 'UC-06', 'abcdef1')
    assert len(snap.cases) == 1
    spans = snap.cases[0].trace
    assert [s['stage'] for s in spans] == ['generate_sql', 'review_answer']
    # Ensure SQL and PII fields were stripped by clean_span
    assert 'sql' not in spans[0]
    assert 'pii' not in spans[1]
    assert spans[1]['review_verdict'] == 'approve'


def test_assemble_run_marks_incomplete_and_omits_synthetic_cases_on_missing_or_corrupt_report(tmp_path: Path):
    run_dir = tmp_path / 'run'
    reports_dir = run_dir / 'reports'
    reports_dir.mkdir(parents=True)

    # 1. Task expects a report file, but it does not exist on disk.
    missing_report_task = {
        'name': 'uc04-compaction',
        'group': 'agents',
        'uc': 'UC-04',
        'report_dir': reports_dir / 'uc04-compaction',
        'report_glob': 'report-*.json',
        'junit': False,
    }
    # 2. Task has a report file, but convert() fails (no scored cases / malformed schema).
    bad_report = reports_dir / 'uc03-live.json'
    bad_report.write_text(json.dumps({'mode': 'live', 'cases': []}), encoding='utf-8')
    corrupt_report_task = {
        'name': 'uc03-live',
        'group': 'agents',
        'uc': 'UC-03',
        'report_file': bad_report,
        'junit': False,
    }

    manifest = {
        'run_id': 'test-missing-corrupt',
        'dataset_snapshot': 'dataset-v2-local',
        'knowledge_snapshot': 'rel_1',
        'config_fingerprint': 'fp',
        'selected_tasks': ['uc04-compaction', 'uc03-live'],
        'tasks': {
            'uc04-compaction': {'status': 'passed', 'return_code': 0, 'duration_ms': 100.0},
            'uc03-live': {'status': 'passed', 'return_code': 0, 'duration_ms': 200.0},
        },
    }
    assembled = assemble_run(
        run_dir,
        manifest,
        [missing_report_task, corrupt_report_task],
        {'EVAL_DASHBOARD_DIR': str(tmp_path / 'dash')},
        publish_dashboard=False,
    )
    assert assembled['completeness'] == 'incomplete'
    assert assembled['acceptance'] == 'failed'
    assert assembled['missing_report_tasks'] == ['uc04-compaction']
    assert assembled['report_error_tasks'] == ['uc03-live']
    # Must NOT fabricate synthetic cases from exit status when expected reports are missing or invalid.
    assert assembled['total_cases'] == 0
    assert assembled['cases'] == []
    assert assembled['tasks']['uc04-compaction']['report_missing'] is True
    assert 'report_error' in assembled['tasks']['uc03-live']


def test_assemble_run_rejects_summary_reports_missing_required_boolean(tmp_path: Path):
    run_dir = tmp_path / 'run'
    reports_dir = run_dir / 'reports'
    reports_dir.mkdir(parents=True)

    empty_uc07 = reports_dir / 'uc07.json'
    empty_uc07.write_text('{}', encoding='utf-8')
    bad_uc02_delta = reports_dir / 'uc02-delta.json'
    bad_uc02_delta.write_text(json.dumps({'target_met': 'yes'}), encoding='utf-8')

    task_defs = [
        {'name': 'uc07-cost-runtime', 'group': 'free', 'uc': 'UC-07', 'report_file': empty_uc07, 'junit': False},
        {'name': 'uc02-ex-delta', 'group': 'semantic-review', 'uc': 'UC-02', 'report_file': bad_uc02_delta, 'junit': False},
    ]
    manifest = {
        'run_id': 'test-bad-summary',
        'dataset_snapshot': 'dataset-v2-local',
        'knowledge_snapshot': 'rel_1',
        'config_fingerprint': 'fp',
        'selected_tasks': ['uc07-cost-runtime', 'uc02-ex-delta'],
        'tasks': {
            'uc07-cost-runtime': {'status': 'passed', 'return_code': 0, 'duration_ms': 10.0},
            'uc02-ex-delta': {'status': 'passed', 'return_code': 0, 'duration_ms': 10.0},
        },
    }
    assembled = assemble_run(
        run_dir,
        manifest,
        task_defs,
        {'EVAL_DASHBOARD_DIR': str(tmp_path / 'dash')},
        publish_dashboard=False,
    )
    assert assembled['completeness'] == 'incomplete'
    assert assembled['acceptance'] == 'failed'
    assert assembled['report_error_tasks'] == ['uc07-cost-runtime', 'uc02-ex-delta']
    assert assembled['total_cases'] == 0
    assert assembled['cases'] == []


def test_assemble_run_never_fabricates_policy_decision_from_pass_fail(tmp_path: Path):
    run_dir = tmp_path / 'run'
    reports_dir = run_dir / 'reports'
    reports_dir.mkdir(parents=True)

    junit_xml = reports_dir / 'uc09.xml'
    junit_xml.write_text(
        '<testsuite name="pytest" tests="2" failures="1">'
        '<testcase name="test_ok" time="0.1"/>'
        '<testcase name="test_fail" time="0.2"><failure message="boom"/></testcase>'
        '</testsuite>',
        encoding='utf-8',
    )
    summary_json = reports_dir / 'uc07-report.json'
    summary_json.write_text(json.dumps({'meets_target': False}), encoding='utf-8')

    task_defs = [
        {'name': 'uc09-mcp-contract-eval', 'group': 'free', 'uc': 'UC-09', 'report_file': junit_xml, 'junit': True},
        {'name': 'uc07-cost-runtime', 'group': 'free', 'uc': 'UC-07', 'report_file': summary_json, 'junit': False},
        {'name': 'uc09-mcp-client', 'group': 'free', 'uc': 'UC-09', 'report_file': None, 'report_dir': None, 'junit': False},
    ]
    manifest = {
        'run_id': 'test-no-policy-fabrication',
        'dataset_snapshot': 'dataset-v2-local',
        'knowledge_snapshot': 'rel_1',
        'config_fingerprint': 'fp',
        'selected_tasks': [t['name'] for t in task_defs],
        'tasks': {
            'uc09-mcp-contract-eval': {'status': 'failed', 'return_code': 1, 'duration_ms': 300.0},
            'uc07-cost-runtime': {'status': 'failed', 'return_code': 1, 'duration_ms': 50.0},
            'uc09-mcp-client': {'status': 'passed', 'return_code': 0, 'duration_ms': 40.0},
        },
    }
    assembled = assemble_run(
        run_dir,
        manifest,
        task_defs,
        {'EVAL_DASHBOARD_DIR': str(tmp_path / 'dash')},
        publish_dashboard=False,
    )
    assert assembled['completeness'] == 'complete'
    assert assembled['total_cases'] == 4
    for case in assembled['cases']:
        for span in case.get('trace') or []:
            assert 'policy_decision' not in span


def test_make_tasks_uses_uc04_report_glob_matching_runner_output(tmp_path: Path):
    from types import SimpleNamespace

    args = SimpleNamespace(
        dataset_snapshot='dataset-v2-local',
        uc04_snapshot=None,
        knowledge_snapshot='current',
        uc02_strategies='hybrid',
        no_reuse=False,
        uc11_gold=None,
        uc11_csv_dir=None,
        uc11_event_release=None,
        assemble=True,
        all=False,
        group=None,
        task=None,
    )
    tasks, _ = make_tasks(args, tmp_path)
    by_name = {t['name']: t for t in tasks}
    for uc04_task in ('uc04-conversations', 'uc04-compaction', 'uc04-clarification'):
        assert by_name[uc04_task]['report_glob'] == 'report-*.json'
    assert by_name['uc11-full-acceptance']['report_file'] == tmp_path / 'reports' / 'uc11' / 'integrated.json'


def test_publish_assembled_full_estimates_cost_vnd_only_when_tariff_configured(tmp_path: Path):
    assembled = {
        'run_id': 'v3-final',
        'assembled_at': '2026-12-09T00:00:00+00:00',
        'commit': 'abcdef1',
        'dataset_snapshot': 'dataset-v2-local',
        'cases': [{
            'id': 'UC01-E01',
            'uc': 'UC-01',
            'passed': True,
            'ex_passed': True,
            'latency_ms': 200.0,
            'trace': [
                {'stage': 'llm.call', 'tokens': {'input_tokens': 10_000, 'output_tokens': 1_000, 'total_tokens': 11_000}},
            ],
        }],
    }
    snap_no_tariff = publish_assembled_full(assembled, {'EVAL_DASHBOARD_DIR': str(tmp_path)})
    loaded_none = load_dashboard_snapshot(tmp_path / f'{snap_no_tariff}.json')
    assert loaded_none.cases[0].cost_vnd is None

    snap_with_tariff = publish_assembled_full(
        assembled,
        {'EVAL_DASHBOARD_DIR': str(tmp_path), 'OBS_INPUT_VND_PER_MILLION': '51000', 'OBS_OUTPUT_VND_PER_MILLION': '306000'},
    )
    loaded_cost = load_dashboard_snapshot(tmp_path / f'{snap_with_tariff}.json')
    # (10,000 * 51,000 + 1,000 * 306,000) / 1,000,000 = 510 + 306 = 816.0 VND
    assert loaded_cost.cases[0].cost_vnd == 816.0
