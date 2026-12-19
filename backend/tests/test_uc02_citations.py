from analytics_backend.agents.text_to_sql.nodes import Nodes
from analytics_backend.retrieval.semantic_answer import AnswerClaim, SemanticAnswer, UNKNOWN_DEFINITION_REPLY


class Retrieval:
    knowledge_version = 'knowledge-v1'
    retrieval_mode = 'cascade'

    def __init__(self, chunks):
        self.chunks = chunks


class SemanticLayer:
    def __init__(self, chunks):
        self.result = Retrieval(chunks)

    def retrieve(self, question, role):
        return self.result


class SemanticAnswerer:
    def __init__(self, generated):
        self.generated = generated

    def search_more(self, question, chunks, semantic_layer, role):
        return []

    def answer(self, question, chunks):
        return self.generated


def nodes_with_semantic(question='Công thức tính GMV là gì?', chunks=None, generated=None):
    chunks = chunks or [{
        'chunk_id': 'chunk-1',
        'citation_ref': 'METRIC_GMV',
        'content': 'GMV bằng tổng giá trị đơn hàng hợp lệ.',
        'metadata': {'title': 'Định nghĩa GMV'},
        'version': 'v2',
    }]
    generated = generated or SemanticAnswer(
        answer_text='',
        citations=['METRIC_GMV'],
        claims=[AnswerClaim(text='GMV bằng tổng giá trị đơn hàng hợp lệ.', citations=['METRIC_GMV'])],
        abstained=False,
    )
    semantic_layer = SemanticLayer(chunks)
    answerer = SemanticAnswerer(generated)
    return Nodes(None, None, None, None, type('Principal', (), {'role': 'marketing_analyst'})(),
                 'request-1', lambda state, node: None, semantic_layer, answerer)


def test_routes_formula_and_calculation_questions_to_uc02():
    nodes = nodes_with_semantic()
    for question in (
        'Công thức tính GMV là gì?',
        'Quy tắc tính GMV?',
        'GMV được xác định như thế nào?',
    ):
        result = nodes.route_request({'question': question})
        assert result['route'] == 'semantic_answer'


def test_chart_using_a_business_definition_enters_analytics():
    from analytics_backend.schemas.uc01 import RouteDecision
    from unittest.mock import Mock

    question = ('Trong miền Nam, từ ngày 01/04/2026 đến hết ngày 07/04/2026, hãy tính tỷ lệ hủy đơn '
                'theo từng ngày theo định nghĩa của công ty, vẽ biểu đồ đường và cho biết ngày nào '
                'có tỷ lệ cao nhất, kèm số liệu từ kết quả.')
    nodes = nodes_with_semantic()
    nodes.model = Mock()
    nodes.model.route_request.return_value = RouteDecision(kind='analytics')
    assert nodes.route_request({'question': question})['route'] == 'analytics'
    nodes.model.route_request.assert_called_once_with(question)


def test_accepts_claim_citations_from_retrieved_context():
    answer = nodes_with_semantic().semantic_answer({
        'question': 'Công thức tính GMV là gì?',
    })['answer']
    assert answer.kind == 'semantic_answer'
    assert '[S1]' in answer.answer_text
    assert answer.citations == [{
        'id': 'S1',
        'title': 'Định nghĩa GMV',
        'content': 'GMV bằng tổng giá trị đơn hàng hợp lệ.',
        'version': 'v2',
        'source_ref': 'METRIC_GMV',
    }]


def test_semantic_answer_runs_exact_metric_lookup_before_semantic_search():
    from analytics_backend.retrieval.semantic_layer import RetrievedKnowledge

    calls = []
    exact_chunk = {
        'chunk_id': 'metric-cancel',
        'citation_ref': 'METRIC_CANCEL_RATE',
        'content': 'Định nghĩa tỷ lệ hủy đơn.',
        'metadata': {'title': 'Tỷ lệ hủy đơn'},
        'version': 1,
    }
    semantic_chunk = {
        'chunk_id': 'metric-gmv',
        'citation_ref': 'METRIC_GMV',
        'content': 'Định nghĩa GMV.',
        'metadata': {'title': 'GMV'},
        'version': 1,
    }

    class ExactSemanticLayer:
        def retrieve_exact_metrics(self, question, *, role):
            calls.append('exact')
            return RetrievedKnowledge('release-1', [exact_chunk], 'exact_alias')

        def retrieve(self, question, *, role):
            calls.append('semantic')
            return RetrievedKnowledge('release-1', [semantic_chunk], 'vector')

    generated = SemanticAnswer(
        answer_text='',
        citations=['METRIC_CANCEL_RATE'],
        claims=[AnswerClaim(text='Tỷ lệ hủy đơn theo định nghĩa công ty.', citations=['METRIC_CANCEL_RATE'])],
        abstained=False,
    )

    class CapturingAnswerer(SemanticAnswerer):
        def answer(self, question, chunks):
            self.seen_chunks = chunks
            return generated

    nodes = nodes_with_semantic(
        question='Tỷ lệ hủy đơn theo quy định công ty là gì?',
        generated=generated,
    )
    nodes.semantic_layer = ExactSemanticLayer()
    nodes.semantic_answerer = CapturingAnswerer(generated)

    answer = nodes.semantic_answer({'question': 'Tỷ lệ hủy đơn theo quy định công ty là gì?'})['answer']

    assert calls == ['exact', 'semantic']
    assert [chunk['citation_ref'] for chunk in nodes.semantic_answerer.seen_chunks] == [
        'METRIC_CANCEL_RATE',
        'METRIC_GMV',
    ]
    assert answer.citations[0]['source_ref'] == 'METRIC_CANCEL_RATE'


def test_rejects_citation_not_present_in_retrieved_context():
    nodes = nodes_with_semantic(generated=SemanticAnswer(
        answer_text='',
        citations=['METRIC_UNKNOWN'],
        claims=[AnswerClaim(text='Thông tin không có trong context.', citations=['METRIC_UNKNOWN'])],
        abstained=False,
    ))
    answer = nodes.semantic_answer({'question': 'Công thức tính GMV là gì?'})['answer']
    assert answer.citations == []
    assert answer.answer_text == UNKNOWN_DEFINITION_REPLY


def test_rejects_claim_without_citation_or_empty_claim():
    nodes = nodes_with_semantic(generated=SemanticAnswer(
        answer_text='',
        citations=['METRIC_GMV'],
        claims=[AnswerClaim(text=' ', citations=['METRIC_GMV'])],
        abstained=False,
    ))
    answer = nodes.semantic_answer({'question': 'Công thức tính GMV là gì?'})['answer']
    assert answer.citations == []
    assert answer.answer_text == UNKNOWN_DEFINITION_REPLY


def test_unknown_definition_asks_for_clarification_even_with_retrieved_chunks():
    from evals.uc02.runner import read_cases

    questions = [case['question'] for case in read_cases() if case.get('expected_no_match')]
    assert len(questions) == 5
    for question in questions:
        nodes = nodes_with_semantic(generated=SemanticAnswer(
            answer_text='Không đủ thông tin.',
            abstained=True,
        ))
        answer = nodes.semantic_answer({'question': question})['answer']
        assert answer.citations == []
        assert 'chưa có đủ thông tin' in answer.answer_text
        assert 'được định nghĩa hay tính như thế nào không?' in answer.answer_text


def test_semantic_graph_coexists_with_memory_reviewer_and_approval_router():
    from analytics_backend.agents.text_to_sql.graph import UC01Agent
    from analytics_db_tools.contracts import PrincipalContext

    nodes = nodes_with_semantic()
    class Forbidden:
        output_repairs = 0

        def __getattr__(self, name):
            raise AssertionError(f'Definition answer must not invoke {name}')
    class Approvals:
        def resume_sql(self, request_id, principal):
            return None
    agent = UC01Agent(Forbidden(), Forbidden(), Forbidden(), Forbidden(),
        semantic_layer=nodes.semantic_layer, semantic_answerer=nodes.semantic_answerer,
        reviewer=Forbidden(), approvals=Approvals())
    principal = PrincipalContext(actor_id='uc02', role='marketing_analyst', scopes=['business:read'])
    answer, execution, state = agent.run('Công thức tính GMV là gì?', principal, 'uc02-integration',
        memory_context={'analysis_state': {}, 'preferences': {}})
    assert answer.kind == 'semantic_answer'
    assert answer.citations[0]['source_ref'] == 'METRIC_GMV'
    assert state['knowledge_version'] == 'knowledge-v1'
    assert state['resume_query'] is False
    assert state['attempts'] == 0 and not execution.data


def test_worker_checkpoint_keeps_semantic_sources_for_approval_resume(monkeypatch):
    from unittest.mock import MagicMock
    from analytics_backend import worker as module
    from analytics_backend.config import Settings

    db = MagicMock()
    worker = module.Worker(db, Settings({}))
    run = {'id': 'uc02-run', 'uc01': {}, 'cancel_requested_at': None}
    monkeypatch.setattr(worker, '_owned', lambda conn, job: run)
    saved = []
    monkeypatch.setattr(module, 'save_state', lambda conn, rid, value: saved.append(value))
    monkeypatch.setattr(module.checkpoints, 'put', lambda *args: None)
    monkeypatch.setattr(module, 'event', lambda *args, **kwargs: None)
    semantic = {'semantic_context': '[METRIC_GMV] Reviewed definition',
        'semantic_citations': ['METRIC_GMV'],
        'citations': [{'id': 'METRIC_GMV', 'source_ref': 'METRIC_GMV'}],
        'knowledge_version': 'knowledge-v1'}
    worker.checkpoint({}, {**semantic, 'attempts': 1}, 'parse_intent.completed')
    assert all(saved[0]['graph'][key] == value for key, value in semantic.items())
