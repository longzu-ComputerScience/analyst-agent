from copy import deepcopy
import os
from types import SimpleNamespace
import pytest
from analytics_backend.config import Settings
from analytics_db_tools.explain_tool import cost_action, cost_limits
from evals.uc04.runner import eval_cost_settings


@pytest.mark.parametrize('system_limits', [False, True])
def test_eval_limits_are_local_and_reported_without_disabling_join_guard(system_limits, monkeypatch):
    monkeypatch.setenv('UC07_COST_THRESHOLD', '50')
    original = Settings({'UC07_COST_THRESHOLD': '50', 'UC07_SCAN_ROWS_THRESHOLD': '100',
                         'UC04_NARRATION': 'model'})
    before = deepcopy(original.values)
    configured, policy = eval_cost_settings(original, use_system_cost_limits=system_limits)
    estimate = dict(total_cost=500, max_scan_rows=1000, has_cartesian_join=False)
    assert cost_action(estimate, float(configured.get('UC07_COST_THRESHOLD')),
                       int(configured.get('UC07_SCAN_ROWS_THRESHOLD'))) == (
                           'require_approval' if system_limits else 'allow')
    assert policy == {'mode': 'system' if system_limits else 'uc04_isolated',
        'cost_threshold': 50.0 if system_limits else 1e18,
        'scan_rows_threshold': 100 if system_limits else 10**18}
    assert cost_action({**estimate, 'has_cartesian_join': True},
                       policy['cost_threshold'], policy['scan_rows_threshold']) == 'block'
    configured.values['UC04_NARRATION'] = 'deterministic'
    assert original.values == before
    assert os.environ['UC07_COST_THRESHOLD'] == '50'


def test_system_mode_keeps_normal_defaults_when_not_configured():
    _, policy = eval_cost_settings(Settings({}), use_system_cost_limits=True)
    assert policy == {'mode': 'system', 'cost_threshold': 50000.0, 'scan_rows_threshold': 1000000}


def test_eval_mcp_points_to_disposable_database_and_uses_eval_thresholds(monkeypatch):
    from analytics_db_tools.mcp_config import McpSettings
    from evals.uc04 import runner

    config = Settings({
        'MCP_EXECUTOR_ENABLED': 'true',
        'MCP_APP_ACCESS_PASSWORD': 'app-fixture',
        'MCP_READER_PASSWORD': 'reader-fixture',
        'UC07_COST_THRESHOLD': '1',
    })
    settings, _ = eval_cost_settings(config)
    db = SimpleNamespace(kwargs={'dbname': 'uc04_eval_test', 'host': 'db.test', 'port': 6543})
    observed = {}

    class Session:
        def __init__(self, actor, *, run_id, timeout, server_env):
            observed.update(actor=actor, run_id=run_id, settings=McpSettings(server_env))

        def __enter__(self):
            return self

    monkeypatch.setattr(runner, 'SyncSession', Session)
    original_environment = dict(os.environ)
    session = runner.EvalWorker(db, settings)._open_mcp_session({'requested_by': 'actor', 'id': 'run'})

    assert isinstance(session, Session)
    assert observed['actor'] == 'actor'
    assert observed['run_id'] == 'run'
    assert observed['settings'].app_kwargs() == {
        'host': 'db.test', 'port': 6543, 'user': 'mcp_app_access', 'password': 'app-fixture', 'dbname': 'uc04_eval_test',
    }
    assert cost_limits(observed['settings'].values) == (1e18, 10**18)
    assert dict(os.environ) == original_environment
