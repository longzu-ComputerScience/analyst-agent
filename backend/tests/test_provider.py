from unittest.mock import Mock
from types import SimpleNamespace
import json
import pytest
from analytics_backend.agents.text_to_sql.model import TextToSQLModel
from analytics_backend.llm.client import ModelOutputError
from analytics_backend.schemas.uc01 import IntentSpec


def test_output_repair_is_global_and_limited():
    provider = object.__new__(TextToSQLModel)
    provider.model = Mock()
    provider.model.with_structured_output.return_value.invoke.return_value = {'parsed': None, 'raw': None, 'parsing_error': 'bad'}
    provider.output_repairs = 0
    provider.tokens = {'input_tokens': 0, 'output_tokens': 0, 'total_tokens': 0}
    with pytest.raises(ModelOutputError):
        provider._call(IntentSpec, {'question': 'test'})
    assert provider.output_repairs == 2
    assert provider.model.with_structured_output.return_value.invoke.call_count == 3
    with pytest.raises(ModelOutputError):
        provider._call(IntentSpec, {'question': 'test'})
    assert provider.output_repairs == 2


def test_summary_accepts_schema_valid_json_when_gateway_omits_tool_call():
    from analytics_backend.memories.compaction import SummaryText
    provider = object.__new__(TextToSQLModel)
    provider.model = Mock()
    provider.output_repairs = 0
    provider.tokens = {'input_tokens': 0, 'output_tokens': 0, 'total_tokens': 0}
    provider.model.with_structured_output.return_value.invoke.return_value = {
        'parsed': None, 'parsing_error': None,
        'raw': SimpleNamespace(content=json.dumps({'goal': 'Đếm đơn', 'conclusions': [], 'open_questions': []}),
            tool_calls=[], invalid_tool_calls=[], usage_metadata={'input_tokens': 10, 'output_tokens': 5, 'total_tokens': 15})}
    result = provider._call(SummaryText, {'task': 'uc04_summarize'})
    assert result.goal == 'Đếm đơn'
    assert provider.output_repairs == 0 and provider.tokens['total_tokens'] == 15
    assert provider.last_output_format == 'json_content'
    assert provider.model.with_structured_output.call_args.kwargs['tool_choice'] == 'SummaryText'


@pytest.mark.parametrize('content', [
    'Tóm tắt không phải JSON',
    '{"goal":"Đếm đơn","conclusions":"sai kiểu","open_questions":[]}',
    '{"goal":"Đếm đơn","conclusions":[],"open_questions":[],"analysis_state":{}}',
])
def test_invalid_summary_text_never_bypasses_validation_and_diagnostics_do_not_echo_it(content):
    from analytics_backend.memories.compaction import SummaryText
    provider = object.__new__(TextToSQLModel)
    provider.model = Mock()
    provider.output_repairs = 0
    provider.tokens = {'input_tokens': 0, 'output_tokens': 0, 'total_tokens': 0}
    provider.model.with_structured_output.return_value.invoke.return_value = {
        'parsed': None, 'raw': SimpleNamespace(content=content, tool_calls=[], invalid_tool_calls=[], usage_metadata={})}
    with pytest.raises(ModelOutputError) as failure:
        provider._call(SummaryText, {'task': 'uc04_summarize'})
    assert provider.output_repairs == 2
    assert content not in json.dumps(failure.value.diagnostics, ensure_ascii=False)
    assert failure.value.diagnostics[-1]['reason'] in ('invalid_json_content', 'schema_validation_failed')
    assert provider.model.with_structured_output.return_value.invoke.call_count == 3
