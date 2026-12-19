import json
from types import SimpleNamespace
from unittest.mock import Mock
import pytest
from analytics_backend.config import Settings
from analytics_backend.agents.model import AnalyticsModel
from analytics_backend.agents.text_to_sql.model import TextToSQLModel
from analytics_backend.agents.text_to_sql.prompts import SYSTEM
from analytics_backend.llm import client
from analytics_backend.llm.client import ModelOutputError
from analytics_backend.memories.model import MemoryModel
from analytics_backend.memories.prompts import TASK_SYSTEMS


def model_with_fake_provider(monkeypatch):
    provider = Mock()
    provider.max_tokens = 999
    factory = Mock(return_value=provider)
    monkeypatch.setattr(client, 'ChatOpenAI', factory)
    model = AnalyticsModel(Settings({'AGENT_API_KEY': 'test-only', 'AGENT_MODEL': 'fake',
                                     'AGENT_ENDPOINT': 'http://127.0.0.1/unused'}))
    assert factory.call_count == 1
    return model, provider


def test_uc04_and_uc01_select_own_prompts_and_share_usage_without_extra_requests(monkeypatch):
    model, provider = model_with_fake_provider(monkeypatch)
    captured = []
    outputs = {
        'RouteDecision': {'kind': 'analytics'},
        'SQLGenerationOutput': {'query_plan_summary': 'Đếm', 'sql_query': 'SELECT COUNT(*) FROM orders', 'tables_used': ['orders']},
        'NaturalAnswer': {'answer_text': 'Câu trả lời có kiểm chứng.'},
        'TurnPlan': {'kind': 'new'},
        'SummaryText': {'goal': 'Đếm đơn', 'conclusions': [], 'open_questions': []},
        'MemoryReview': {'category': 'presentation_only'},
    }
    def structured(schema, **kwargs):
        def invoke(messages):
            data = json.loads(messages[1][1])
            captured.append((data['task'], messages[0][1]))
            if data['task'] == 'uc04_review_memory':
                assert provider.max_tokens == 250
            return {'parsed': outputs[schema.__name__], 'raw': SimpleNamespace(
                usage_metadata={'input_tokens': 10, 'output_tokens': 5, 'total_tokens': 15})}
        return SimpleNamespace(invoke=invoke)
    provider.with_structured_output.side_effect = structured
    model.route_request('Đếm đơn')
    model.generate_sql(question='Đếm đơn')
    model.compose_answer(question='Đếm đơn')
    model.plan_turn('Năm 2026', {}, 'orders')
    model.summarize_context(history=[], previous_summary=None, analysis_state={})
    model.review_memory('Ưu tiên ví dụ ngắn.')
    model.compose_support(question='Bạn là ai?', base_answer='Tôi hỗ trợ phân tích dữ liệu.')
    assert len(captured) == 7
    for task, system in captured:
        assert system == TASK_SYSTEMS.get(task, model.default_system)
    assert model.tokens == {'input_tokens': 70, 'output_tokens': 35, 'total_tokens': 105}
    assert model.usage_requests == model.usage_observations == 7
    assert provider.max_tokens == 999


def test_output_repair_budget_remains_shared_between_memory_and_sql(monkeypatch):
    model, provider = model_with_fake_provider(monkeypatch)
    invalid = {'parsed': None, 'raw': None, 'parsing_error': 'bad'}
    provider.with_structured_output.return_value.invoke.side_effect = [invalid, invalid,
        {'parsed': {'kind': 'new'}, 'raw': None}, invalid]
    assert model.plan_turn('Đếm đơn', {}, 'orders').kind == 'new'
    assert model.output_repairs == 2
    with pytest.raises(ModelOutputError):
        model.generate_sql(question='Đếm đơn')
    assert provider.with_structured_output.return_value.invoke.call_count == 4


def test_plain_uc01_and_uc04_adapters_do_not_expose_each_others_business_methods():
    from analytics_backend.agents.text_to_sql.prompts import OpenAIModel
    assert OpenAIModel is TextToSQLModel  # Compatibility for existing UC01 callers.
    assert not hasattr(TextToSQLModel, 'plan_turn')
    assert not hasattr(TextToSQLModel, 'summarize_context')
    assert not hasattr(MemoryModel, 'generate_sql')
    assert 'response_preferences' not in SYSTEM


def test_uc04_english_instructions_require_vietnamese_prose_and_keep_source_evidence():
    from analytics_backend.memories import prompts
    from analytics_backend.memories.analysis_state import TurnPlan
    for name in ('MEMORY_SYSTEM', 'REVIEW_SYSTEM', 'PLAN_RULES', 'SUMMARY_RULES',
                 'PRESENTATION_RULES', 'SUPPORT_SYSTEM'):
        assert getattr(prompts, name).isascii()
    assert 'Vietnamese' in prompts.MEMORY_SYSTEM
    assert 'Vietnamese' in prompts.PLAN_RULES
    assert 'Vietnamese' in prompts.SUMMARY_RULES
    assert 'without translation' in prompts.PLAN_RULES
    assert json.dumps(TurnPlan.model_json_schema(), ensure_ascii=False).isascii()
