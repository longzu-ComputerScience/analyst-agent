from datetime import datetime, timezone
from uuid import uuid4

from fastapi.testclient import TestClient
from pydantic import ValidationError
import pytest

from analytics_backend.api.dependencies import get_user
from analytics_backend.config import Settings
from analytics_backend.evaluation_dashboard import Case, Snapshot, view
from analytics_backend.main import create_app
from analytics_backend.observability import Capture, clean_span, usage
from analytics_db_tools.output_safety import safe_trace, trace_sink
from evals.dashboard import publish


def test_capture_excludes_raw_fields_and_unknown_strings():
    capture = Capture(limit=2)
    token = capture.start()
    try:
        safe_trace(stage='validate_sql', policy_decision='deny_column',
                   error_code='private-token-canary', tool='private-token-canary',
                   sql='SELECT secret', rows=['secret'], request_id='secret')
        safe_trace(stage='llm.call', tokens={'input_tokens': 10, 'output_tokens': 2,
                   'total_tokens': 12, 'secret': 'abc'})
        safe_trace(stage='finished')
    finally:
        trace_sink.reset(token)
    assert capture.dropped == 1
    assert capture.spans[0][1] == {
        'stage': 'validate_sql', 'policy_decision': 'deny', 'error_code': 'OTHER_ERROR'}
    assert capture.spans[1][1]['tokens'] == {
        'input_tokens': 10, 'output_tokens': 2, 'total_tokens': 12}
    assert 'secret' not in str(capture.spans)


def test_no_usage_is_not_zero_and_cost_only_with_complete_priced_calls():
    settings = Settings({'OBS_INPUT_VND_PER_MILLION': '1000000',
                         'OBS_OUTPUT_VND_PER_MILLION': '2000000'})
    one = clean_span({'stage': 'llm.call', 'tokens': {
        'input_tokens': 10, 'output_tokens': 2, 'total_tokens': 12}})
    unknown = clean_span({'stage': 'llm.call', 'tokens': {'input_tokens': None}})
    assert usage([], settings)['tokens'] is None
    assert usage([unknown], settings)['tokens'] is None
    assert usage([one], settings)['estimated_cost_vnd'] == 14
    assert usage([one, unknown], settings)['estimated_cost_vnd'] is None
    assert usage([one], settings, True)['estimated_cost_vnd'] is None
    assert usage([one], Settings({}))['estimated_cost_vnd'] is None


def fixture_snapshot(**kwargs):
    return Snapshot(schema_version=1, id=uuid4(), version='a7a5394',
                    created_at=datetime.now(timezone.utc), mode='offline', suite='UC08',
                    cases=[Case(id='D01', uc='UC-08', passed=True, latency_ms=10),
                           Case(id='D02', uc='UC-08', passed=False, latency_ms=40)], **kwargs)


def test_snapshot_diagnostic_does_not_claim_ex():
    result = view(fixture_snapshot(), include_cases=True)
    assert result['pass_rate'] == .5
    assert result['execution_accuracy'] is None
    assert result['avg_tokens'] is None
    assert result['avg_cost'] is None
    assert result['latency_p95_ms'] == 40
    assert result['cases'][0]['trace'] == []


def test_snapshot_rejects_extra_fields_and_fake_offline_ex():
    with pytest.raises(ValidationError):
        Case.model_validate({'id': 'D01', 'uc': 'UC-08', 'passed': True, 'sql': 'secret'})
    snapshot = fixture_snapshot().model_dump()
    snapshot['cases'][0]['ex_passed'] = True
    with pytest.raises(ValidationError):
        Snapshot.model_validate(snapshot)


def test_publish_uc04_preserves_followup_ex_and_redacts_report(tmp_path):
    settings = Settings({'EVAL_DASHBOARD_DIR': str(tmp_path)})
    report = {'timestamp': '2026-12-04T05:43:49Z', 'snapshot': 'dataset-v2', 'coverage_complete': True,
              'cases': [
                  {'conversation': 'C01', 'turn': 1, 'expected': 'sql', 'followup': False,
                   'passed': False, 'actual_sql': 'private SQL'},
                  {'conversation': 'C01', 'turn': 2, 'expected': 'sql', 'followup': True,
                   'passed': True, 'tokens': {'total_tokens': 50}, 'usage_complete': True,
                   'trace': [{'stage': 'validate_sql', 'policy_decision': 'allow', 'sql': 'private SQL'},
                             {'stage': 'execute_sql', 'duration_ms': 20, 'rows': ['private rows']}]},
                  {'conversation': 'C01', 'turn': 3, 'expected': 'memory', 'followup': True,
                   'passed': True, 'tokens': {'total_tokens': 0}, 'usage_complete': False},
              ]}
    publish(report, 'UC-04', settings)
    path, = tmp_path.glob('*.json')
    assert 'private SQL' not in path.read_text(encoding='utf-8')

    app = create_app(settings)
    app.dependency_overrides[get_user] = lambda: {'role': 'data_admin'}
    client = TestClient(app)
    summary, = client.get('/api/v1/evals/runs').json()
    assert summary['suite'] == 'UC04-full'
    assert summary['pass_rate'] == 2 / 3
    assert summary['ex_verified_cases'] == 1
    assert summary['execution_accuracy'] == 1
    assert summary['token_cases'] == 1
    detail = client.get(f'/api/v1/evals/runs/{summary["id"]}').json()
    assert [c['id'] for c in detail['cases']] == ['UC-04:C01-1', 'UC-04:C01-2', 'UC-04:C01-3']
    assert [c['ex_passed'] for c in detail['cases']] == [None, True, None]
    assert detail['cases'][1]['trace'] == [{'stage': 'validate_sql', 'policy_decision': 'allow'},
                                          {'stage': 'execute_sql', 'duration_ms': 20}]


def test_saved_reviewer_result_does_not_invent_runtime_trace(tmp_path):
    settings = Settings({'EVAL_DASHBOARD_DIR': str(tmp_path)})
    publish({'timestamp': '2026-11-24T04:49:47Z', 'mode': 'offline', 'cases': [
        {'id': 'B09', 'expected': 'request_changes', 'predicted': 'approve', 'source': 'rules_only',
         'expected_category': 'missing_filter', 'observed_categories': [], 'duration_ms': 1.64},
    ]}, 'UC-06', settings)
    path, = tmp_path.glob('*.json')
    case, = view(Snapshot.model_validate_json(path.read_bytes()), include_cases=True)['cases']
    assert case['passed'] is False
    assert case['review']['expected_category'] == 'missing_filter'
    assert case['review']['predicted'] == 'approve'
    assert case['trace'] == []


def test_routes_require_admin_and_snapshot_path_is_bounded(tmp_path):
    app = create_app(Settings({'EVAL_DASHBOARD_DIR': str(tmp_path)}))
    client = TestClient(app)
    for path in ('/api/v1/observability/overview', '/api/v1/evals/runs'):
        assert client.get(path).status_code == 401
    app.dependency_overrides[get_user] = lambda: {'role': 'marketing_analyst'}
    for path in ('/api/v1/observability/overview', '/api/v1/evals/runs',
                 f'/api/v1/observability/runs/{uuid4()}', f'/api/v1/evals/runs/{uuid4()}'):
        assert client.get(path).status_code == 403
    app.dependency_overrides[get_user] = lambda: {'role': 'data_admin'}
    snapshot = fixture_snapshot()
    (tmp_path / f'{snapshot.id}.json').write_text(snapshot.model_dump_json())
    (tmp_path / 'invalid.json').write_text('{"secret":"must not be shown"}')
    assert len(client.get('/api/v1/evals/runs').json()) == 1
    response = client.get(f'/api/v1/evals/runs/{snapshot.id}')
    assert response.status_code == 200
    assert response.json()['execution_accuracy'] is None
    assert 'secret' not in response.text
    assert client.get(f'/api/v1/evals/runs/{uuid4()}').status_code == 404
    assert client.get('/api/v1/observability/overview?hours=1000').status_code == 422
