import pytest
from unittest.mock import MagicMock
from analytics_backend.config import Settings
from analytics_backend.worker import Worker
from analytics_backend.agents.text_to_sql.nodes import Nodes
from analytics_backend.agents.text_to_sql.model import TextToSQLModel
from analytics_backend.services.errors import ApiError


def test_settings_isolation_flags():
    s_default = Settings({})
    assert s_default.uc02_enabled is False
    assert s_default.uc02_sql_context_enabled is False
    assert s_default.uc02_indexer_enabled is False

    s_on = Settings({
        'UC02_ENABLED': 'true',
        'UC02_SQL_CONTEXT_ENABLED': '1',
        'UC02_INDEXER_ENABLED': 'yes',
    })
    assert s_on.uc02_enabled is True
    assert s_on.uc02_sql_context_enabled is True
    assert s_on.uc02_indexer_enabled is True

    # SQL context disabled if UC02_ENABLED is false
    s_partial = Settings({
        'UC02_ENABLED': 'false',
        'UC02_SQL_CONTEXT_ENABLED': 'true',
    })
    assert s_partial.uc02_enabled is False
    assert s_partial.uc02_sql_context_enabled is False


def test_core_worker_agent_when_uc02_disabled(monkeypatch):
    """When UC02 is disabled, core agent creates with semantic_layer=None and no RAG connections."""
    settings = Settings({
        'POSTGRES_HOST': '127.0.0.1',
        'POSTGRES_PORT': '5432',
        'MCP_READER_PASSWORD': 'test_reader_pw',
        'APP_RUNTIME_PASSWORD': 'test_app_pw',
        'AGENT_API_KEY': 'test_key',
        'AGENT_MODEL': 'test_model',
        'AGENT_ENDPOINT': 'http://localhost/v1',
        'UC02_ENABLED': 'false',
    })
    # Mock ReadOnlyDatabase and AnalyticsModel so we don't need real DB or LLM
    monkeypatch.setattr('analytics_backend.worker.ReadOnlyDatabase', MagicMock())
    monkeypatch.setattr('analytics_backend.worker.AnalyticsModel', MagicMock())
    monkeypatch.setattr('analytics_backend.worker.GetTableSchemaTool', MagicMock())
    monkeypatch.setattr('analytics_backend.worker.ValidateSQLTool', MagicMock())
    monkeypatch.setattr('analytics_backend.worker.ExecuteSQLTool', MagicMock())

    worker = Worker(MagicMock(), settings)
    agent = worker._agent()

    # Agent must have semantic_layer=None and semantic_answerer=None
    assert agent.semantic_layer is None
    assert agent.semantic_answerer is None


def test_route_request_skips_semantic_answer_when_disabled():
    """Definition keywords should NOT route to semantic_answer if semantic_layer is None."""
    nodes = Nodes(
        model=MagicMock(),
        schema_tool=MagicMock(),
        validator=MagicMock(),
        executor=MagicMock(),
        principal=MagicMock(),
        request_id='req_1',
        checkpoint=MagicMock(),
        semantic_layer=None,
        semantic_answerer=None,
    )
    nodes.model.route_request.return_value = MagicMock(kind='analytics', examples_requested=False)
    decision = nodes.route_request({'question': 'Định nghĩa doanh thu là gì?'})
    assert decision['route'] != 'semantic_answer'


def test_parse_intent_skips_retrieval_when_sql_context_disabled():
    """parse_intent does not call retrieve when uc02_sql_context_enabled is False."""
    mock_semantic = MagicMock()
    mock_model = MagicMock()
    mock_model.settings = Settings({'UC02_ENABLED': 'true', 'UC02_SQL_CONTEXT_ENABLED': 'false'})
    mock_model.parse_intent.return_value = MagicMock(
        is_ambiguous=False, cannot_answer_reason=None, filters={}, time_range=MagicMock(start='2025-01-01', end='2026-01-01'),
        model_dump=lambda: {}
    )

    nodes = Nodes(
        model=mock_model,
        schema_tool=MagicMock(),
        validator=MagicMock(),
        executor=MagicMock(),
        principal=MagicMock(),
        request_id='req_1',
        checkpoint=MagicMock(),
        semantic_layer=mock_semantic,
    )
    mock_schema = MagicMock()
    mock_schema.model_dump.return_value = {'tables': {}, 'enums': {}}
    nodes.schema_tool.run.return_value = mock_schema
    nodes.parse_intent({'question': 'Có bao nhiêu đơn hàng?'})

    # mock_semantic.retrieve must NOT have been called
    mock_semantic.retrieve.assert_not_called()
    mock_semantic.retrieve_exact_metrics.assert_not_called()


def test_parse_intent_retrieves_exact_metric_before_semantic_search():
    from analytics_backend.retrieval.semantic_layer import RetrievedKnowledge
    from analytics_backend.schemas.uc01 import IntentSpec
    from analytics_db_tools.contracts import SchemaInfo

    calls = []
    exact_chunk = {
        'chunk_id': 'metric-cancel',
        'citation_ref': 'METRIC_CANCEL_RATE',
        'content': 'Tỷ lệ hủy đơn = đơn hủy / tổng số đơn cùng kỳ.',
        'metadata': {'title': 'Tỷ lệ hủy đơn'},
        'version': 1,
    }
    related_chunk = {
        'chunk_id': 'join-orders-items',
        'citation_ref': 'document:join-rules#section=orders-order_items',
        'content': 'Đếm đơn bằng COUNT(DISTINCT order_id) sau join dòng hàng.',
        'metadata': {'title': 'Join đơn hàng với dòng hàng'},
        'version': 1,
    }

    class FakeSemanticLayer:
        def retrieve_exact_metrics(self, question, *, role):
            assert 'tỷ lệ hủy đơn' in question.casefold()
            assert role == 'marketing_analyst'
            calls.append('exact')
            return RetrievedKnowledge('release-1', [exact_chunk], 'exact_alias')

        def retrieve(self, question, *, role):
            assert 'tỷ lệ hủy đơn' in question.casefold()
            assert role == 'marketing_analyst'
            calls.append('semantic')
            return RetrievedKnowledge('release-1', [related_chunk], 'vector')

    captured = {}
    model = MagicMock()
    model.settings = Settings({'UC02_ENABLED': 'true', 'UC02_SQL_CONTEXT_ENABLED': 'true'})
    def parse_intent(question, context):
        assert 'tỷ lệ hủy đơn' in question.casefold()
        captured['context'] = context
        return IntentSpec(metric='cancel_rate')
    model.parse_intent.side_effect = parse_intent
    nodes = Nodes(
        model=model,
        schema_tool=MagicMock(run=lambda: SchemaInfo(tables=[])),
        validator=MagicMock(),
        executor=MagicMock(),
        principal=MagicMock(role='marketing_analyst'),
        request_id='req_1',
        checkpoint=MagicMock(),
        semantic_layer=FakeSemanticLayer(),
    )

    result = nodes.parse_intent({'question': 'Tính tỷ lệ hủy đơn theo ngày'})

    assert calls == ['exact', 'semantic']
    assert 'Tỷ lệ hủy đơn = đơn hủy / tổng số đơn cùng kỳ.' in captured['context']
    assert 'COUNT(DISTINCT order_id)' in captured['context']
    assert result['semantic_citations'] == [
        'METRIC_CANCEL_RATE',
        'document:join-rules#section=orders-order_items',
    ]


def test_exact_metric_lookup_matches_full_alias_from_published_index():
    from analytics_backend.retrieval.semantic_layer import SemanticLayer

    rows = [{
        'chunk_id': 'chunk-cancel',
        'document_id': 'doc-cancel',
        'content': 'Định nghĩa tỷ lệ hủy đơn.',
        'metadata': {
            'metric_name': 'Tỷ lệ hủy đơn',
            'aliases': ['tỷ lệ hủy', 'cancel rate'],
            'sensitivity': 'internal',
            'status': 'active',
            'citation_ref': 'METRIC_CANCEL_RATE',
        },
        'version': 1,
        'source_ref': 'metric:METRIC_CANCEL_RATE',
    }]

    class Result:
        def __init__(self, value):
            self.value = value

        def fetchone(self):
            return self.value

        def fetchall(self):
            return self.value

    class Connection:
        def execute(self, query, params=()):
            if query == 'SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY':
                return Result(None)
            if 'knowledge_releases' in query:
                assert not params
                return Result({'version': 'release-1'})
            assert "d.doc_type='metric'" in query
            assert params[0] == 'embedding-model'
            return Result(rows)

    from contextlib import contextmanager
    @contextmanager
    def connect():
        yield Connection()

    layer = SemanticLayer.__new__(SemanticLayer)
    layer.connect = connect
    layer.model_id = 'embedding-model'

    matched = layer.retrieve_exact_metrics('Cho biết ty le huy don theo ngày')
    partial = layer.retrieve_exact_metrics('Cho biết huy đơn theo ngày')

    assert matched.knowledge_version == 'release-1'
    assert [chunk['citation_ref'] for chunk in matched.chunks] == ['METRIC_CANCEL_RATE']
    assert partial.chunks == []


def test_generate_sql_omits_semantic_instruction_when_no_context():
    """TextToSQLModel.generate_sql should not inject semantic instruction when semantic_context is empty."""
    model = TextToSQLModel.__new__(TextToSQLModel)
    model.skill = 'SKILL'
    model.policy_skill = 'pii-safe-query'
    captured = {}
    def mock_call(schema, payload):
        captured.update(payload)
        return MagicMock()
    model._call = mock_call

    model.generate_sql(question='Count orders', intent_spec={}, schema_context='')
    assert 'semantic_layer_instruction' not in captured

    model.generate_sql(question='Count orders', intent_spec={}, schema_context='', semantic_context='Revenue is total money')
    assert 'semantic_layer_instruction' in captured


@pytest.mark.parametrize('outcome', ['resolved', 'unresolved', 'empty', 'unavailable'])
def test_plan_looks_up_knowledge_before_asking_user(outcome):
    from analytics_backend.retrieval.semantic_layer import RetrievedKnowledge
    from analytics_db_tools.contracts import SchemaInfo

    question = 'Trong miền Nam, hãy tính tỷ lệ hủy đơn theo định nghĩa của công ty và vẽ biểu đồ đường.'
    clarification = 'Công ty tính tỷ lệ hủy đơn như thế nào?'
    state = {'question': question, 'memory_context': {'analysis_state': {}}}
    initial_plan = {'kind': 'clarification', 'clarification_question': clarification}
    resolved_plan = {'kind': 'new', 'changes': [{'field': 'metric', 'op': 'set', 'value': 'cancel_rate'}]}
    remaining = 'Bạn muốn nhóm theo ngày đặt đơn hay ngày hủy đơn?'
    unresolved_plan = {'kind': 'clarification', 'clarification_question': remaining}
    model = MagicMock()
    model.settings = Settings({'UC02_ENABLED': 'true', 'UC02_SQL_CONTEXT_ENABLED': 'true'})
    model.plan_turn.side_effect = [initial_plan, resolved_plan if outcome == 'resolved' else unresolved_plan]
    lookup = MagicMock()
    chunk = {'citation_ref': 'METRIC_CANCEL_RATE', 'content': 'Tỷ lệ hủy đơn là số đơn hủy chia tổng số đơn.',
             'metadata': {'title': 'Tỷ lệ hủy đơn'}, 'version': 1}
    lookup.retrieve.return_value = RetrievedKnowledge('release-1', [] if outcome == 'empty' else [chunk], 'vector')
    if outcome == 'unavailable':
        lookup.retrieve.side_effect = TimeoutError
    calls = MagicMock()
    calls.attach_mock(model.plan_turn, 'plan')
    calls.attach_mock(lookup.retrieve, 'retrieve')
    nodes = Nodes(model, MagicMock(run=lambda: SchemaInfo(tables=[])), None, None,
                  MagicMock(role='regional_manager'), 'req_1', MagicMock(), semantic_layer=lookup)

    decision = nodes.route_request(state)

    expected = ['plan', 'retrieve'] if outcome in ('empty', 'unavailable') else ['plan', 'retrieve', 'plan']
    assert [call[0] for call in calls.mock_calls] == expected
    lookup.retrieve.assert_called_once_with(question, role='regional_manager')
    if outcome in ('resolved', 'unresolved'):
        retry = model.plan_turn.call_args.kwargs
        assert chunk['content'] in retry['semantic_context']
        assert retry['clarification_question'] == clarification
    if outcome == 'resolved':
        assert decision['route'] == 'analytics'
        assert 'answer' not in decision
        parsed = nodes.parse_intent({**state, **decision})
        assert parsed['intent']['metric'] == 'cancel_rate'
        assert parsed['semantic_citations'] == ['METRIC_CANCEL_RATE']
        assert lookup.retrieve.call_count == 1
    else:
        assert decision['answer'].status == 'ambiguous'
        assert decision['answer'].answer_text == (remaining if outcome == 'unresolved' else clarification)


@pytest.mark.parametrize('changes,metric', [
    ([], 'gmv'),
    ([{'field': 'metric', 'op': 'set', 'value': 'cancellation_rate'}], 'cancellation_rate'),
])
def test_followup_rag_uses_the_effective_metric(changes, metric):
    from analytics_backend.retrieval.semantic_layer import RetrievedKnowledge
    from analytics_db_tools.contracts import SchemaInfo

    semantic = MagicMock()
    semantic.retrieve.return_value = RetrievedKnowledge('release-1', [{
        'citation_ref': 'metric-definition', 'content': 'Định nghĩa chỉ số.',
        'metadata': {'title': 'Định nghĩa'}, 'version': 1,
    }], 'vector')
    model = MagicMock()
    model.settings = Settings({'UC02_ENABLED': 'true', 'UC02_SQL_CONTEXT_ENABLED': 'true'})
    nodes = Nodes(model, MagicMock(run=lambda: SchemaInfo(tables=[])), None, None,
                  MagicMock(role='regional_manager'), 'req_1', MagicMock(), semantic_layer=semantic)
    question = 'còn tháng 5 thì sao'
    may = {'start': '2026-05-01', 'end': '2026-06-01'}
    state = {
        'question': question,
        'memory_context': {'analysis_state': {'metric': 'gmv', 'dimensions': ['channel_name'],
                                              'filters': {'region_name': 'Nam'}}},
        'turn_plan': {'kind': 'followup', 'changes': [
            {'field': 'time_range', 'op': 'set', 'value': may}, *changes]},
    }

    result = nodes.parse_intent(state)

    semantic.retrieve.assert_called_once_with(f'{question}\nChỉ số phân tích: {metric}', role='regional_manager')
    assert result['intent']['metric'] == metric
    assert result['intent']['dimensions'] == ['channel_name']
    assert result['intent']['filters'] == {'region_name': 'Nam'}
    assert result['intent']['time_range'] == may
    assert result['semantic_citations'] == ['metric-definition']
