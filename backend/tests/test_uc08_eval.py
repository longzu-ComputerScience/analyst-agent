"""UC-08 eval isolation and skill wiring regression tests."""
from analytics_backend.config import Settings
from analytics_backend.agents.text_to_sql.model import TextToSQLModel
from analytics_db_tools.explain_tool import cost_limits
from evals.uc01.runner import eval_cost_settings
from evals.uc08.runner import load_cases, offline_schema, eval_case
from analytics_db_tools.output_safety import scan_output


def test_uc08_cost_isolation_preserves_system_and_security_settings():
    production = Settings({
        'UC07_COST_THRESHOLD': '150', 'UC07_SCAN_ROWS_THRESHOLD': '200',
        'AGENT_MODEL': 'test-model', 'UC06_REVIEWER_ENABLED': 'true',
    })
    isolated, record = eval_cost_settings(production)
    assert cost_limits(isolated.values) == (1e18, 10**18)
    assert cost_limits(production.values) == (150., 200)
    assert record['mode'] == 'uc01_isolated'
    assert isolated.values['AGENT_MODEL'] == 'test-model'
    assert isolated.values['UC06_REVIEWER_ENABLED'] == 'true'
    original, record = eval_cost_settings(production, use_system_cost_limits=True)
    assert cost_limits(original.values) == (150., 200)
    assert record['mode'] == 'system'


def test_offline_security_eval_does_not_claim_execution_accuracy():
    cases = load_cases()
    assert len(cases) >= 6
    results = [eval_case(case, offline_schema(), None, Settings({})) for case in cases]
    assert all(result['passed'] for result in results)
    assert all(result['ex_passed'] is None and not result['executed'] for result in results)


def test_sql_generator_payload_uses_pii_skill_without_policy_bypass():
    model = TextToSQLModel.__new__(TextToSQLModel)
    model.skill = 'text-to-sql'
    model.policy_skill = 'pii-safe-query'
    captured = {}
    def call(schema, data, **kwargs):
        captured.update(data)
        return data
    model._call = call
    result = model.generate_sql(question='How many orders?', policy_context={'default_effect': 'deny'})
    assert result['policy_skill'] == 'pii-safe-query'
    assert captured['policy_context']['default_effect'] == 'deny'
    assert captured['skill'] == 'text-to-sql'


def test_masked_strings_are_safe_but_raw_contacts_remain_blocked():
    scan_output({'contact': '090****567', 'email': 'l***@example.com'})
    import pytest
    with pytest.raises(ValueError):
        scan_output({'contact': '0901234567'})
    with pytest.raises(ValueError):
        scan_output({'email': 'long@example.com'})
