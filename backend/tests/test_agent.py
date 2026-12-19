import pytest
import json
from analytics_backend.config import ROOT
from analytics_backend.agents.text_to_sql.graph import UC01Agent
from analytics_backend.schemas.uc01 import IntentSpec, SQLGenerationOutput
from analytics_db_tools.contracts import ExecutionResult, SchemaInfo, TableInfo, ColumnInfo, PrincipalContext
from analytics_db_tools.validator_tool import ValidateSQLTool


class Model:
    def __init__(self, candidates=None, intent=None):
        self.intent = intent or IntentSpec(metric='order_count')
        self.candidates = iter(candidates or ['SELECT COUNT(*) AS n FROM orders'])
        self.calls = 0

    def route_request(self, question):
        from analytics_backend.schemas.uc01 import RouteDecision
        return RouteDecision(kind='analytics')

    def parse_intent(self, question, metadata):
        return self.intent

    def generate_sql(self, **kwargs):
        self.calls += 1
        return SQLGenerationOutput(query_plan_summary='Đếm đơn', sql_query=next(self.candidates), tables_used=['orders'])

    def compose_answer(self, **kwargs):
        from analytics_backend.schemas.uc01 import NaturalAnswer
        unit = kwargs['value_hints'].get('[[v1]]', {}).get('unit') or ''
        return NaturalAnswer(answer_text=f'Mình tìm thấy [[v1]] {unit} [[context]].')


class Schema:
    def run(self):
        return SchemaInfo(tables=[TableInfo(table_name='orders', columns=[ColumnInfo(name='order_id', data_type='text')])])


class Executor:
    def __init__(self, data=None):
        self.calls = 0
        self.data = [{'n': 12}] if data is None else data

    def run(self, query, request_id, masked_columns=None):
        self.calls += 1
        assert query.verify(request_id)
        return ExecutionResult(success=True, data=self.data, row_count=len(self.data))


def agent(model, executor=None):
    return UC01Agent(model, Schema(), ValidateSQLTool(), executor or Executor())


P = PrincipalContext(actor_id='m', role='marketing_analyst', scopes=['business:read'])


@pytest.mark.parametrize('kind', ['greeting', 'capabilities', 'app_help', 'out_of_scope'])
def test_support_never_reads_schema_or_executes_sql(kind):
    from analytics_backend.schemas.uc01 import RouteDecision, AssistantMessage
    model = Model()
    model.route_request = lambda question: RouteDecision(kind=kind)
    class ForbiddenSchema:
        def run(self):
            pytest.fail('Support must not read business metadata')
    execution = Executor()
    answer, result, state = UC01Agent(model, ForbiddenSchema(), ValidateSQLTool(), execution).run('Xin chào', P, 'support')
    assert isinstance(answer, AssistantMessage)
    assert answer.kind == kind and answer.answer_text
    assert state['attempts'] == execution.calls == model.calls == 0
    assert not result.data


def test_route_failure_does_not_fall_back_to_help_or_query():
    model = Model()
    def broken_route(question):
        raise ValueError('Invalid route')
    model.route_request = broken_route
    execution = Executor()
    answer, _, _ = agent(model, execution).run('Chào, đếm số đơn tháng 9', P, 'bad-route')
    assert answer.status == 'error'
    assert answer.attempts == model.calls == execution.calls == 0


def test_correction_then_success():
    model, execution = Model(['SELECT typo FROM orders', 'SELECT COUNT(*) n FROM orders']), Executor()
    answer, _, _ = agent(model, execution).run('Số đơn?', P, 'req')
    assert answer.status == 'ok'
    assert answer.attempts == 2
    assert execution.calls == 1
    assert '12' in answer.answer_text


def test_sql_generation_duration_cannot_be_mistaken_for_contact_data(monkeypatch):
    from itertools import chain, repeat
    clock = chain([0, 0, 0, 0, 0, 40.8480923456789], repeat(41))
    monkeypatch.setattr('analytics_backend.agents.text_to_sql.graph.perf_counter', lambda: next(clock))
    executor = Executor()
    answer, _, _ = agent(Model(), executor).run('Số đơn?', P, 'timing')
    assert answer.status == 'ok' and executor.calls == 1


@pytest.mark.parametrize('join', ['CROSS JOIN bounds', ', bounds', 'JOIN bounds ON TRUE'])
def test_cartesian_candidate_is_rewritten_before_execution(join):
    prefix = 'WITH bounds AS (SELECT MAX(order_id) AS last_id FROM orders) '
    bad = prefix + f'SELECT COUNT(*) AS n FROM orders o {join} WHERE o.order_id = bounds.last_id'
    good = prefix + 'SELECT COUNT(*) AS n FROM orders o WHERE o.order_id = (SELECT last_id FROM bounds)'
    model, executor = Model([bad, good]), Executor()
    answer, _, _ = agent(model, executor).run('Đếm đơn ở mốc cuối?', P, 'bounds')
    assert answer.status == 'ok' and answer.attempts == 2
    assert executor.calls == 1


def test_repeated_cartesian_candidates_stop_without_execution():
    bad = 'SELECT COUNT(*) AS n FROM orders a CROSS JOIN orders b'
    model, executor = Model([bad] * 3), Executor()
    answer, result, state = agent(model, executor).run('Đếm đơn?', P, 'repeat')
    assert answer.status == 'error' and answer.attempts == 3
    assert result.error_code == state['error_code'] == 'CARTESIAN_JOIN_BLOCKED'
    assert executor.calls == 0


def test_llm_writes_final_answer_but_values_are_filled_from_sql():
    captured = {}
    class Narrator(Model):
        def compose_answer(self, **kwargs):
            from analytics_backend.schemas.uc01 import NaturalAnswer
            captured.update(kwargs)
            return NaturalAnswer(answer_text='Có [[v1]] đơn hàng [[context]]. Bạn có thể xem chi tiết bên dưới.')
    answer, _, _ = agent(Narrator(), Executor([{'n': 624474}])).run('Đếm đơn', P, 'narration')
    assert answer.answer_text.startswith('Có 624.474 đơn hàng')
    assert captured['result_table'] == [{'n': 624474}]
    assert '624474' not in json.dumps(captured['rows'])
    assert captured['rows'][0]['Số đơn hàng'] == '[[v1]]'
    assert captured['value_hints']['[[v1]]']['unit'] == 'đơn hàng'


def test_narration_receives_all_returned_rows_without_marking_results_truncated():
    captured = {}
    class Narrator(Model):
        def compose_answer(self, **kwargs):
            from analytics_backend.schemas.uc01 import NaturalAnswer
            captured.update(kwargs)
            return NaturalAnswer(answer_text='Mình tóm tắt vài kết quả [[context]]: [[v1]]. Bảng bên dưới có [[rows]] kết quả của truy vấn.')
    answer, _, _ = agent(Narrator(), Executor([{'n': i} for i in range(10)])).run('Top 10', P, 'sampled')
    assert captured['truncated'] is False
    assert captured['summary_sampled'] is False
    assert captured['result_table'] == [{'n': i} for i in range(10)]
    assert len(captured['rows']) == 10
    assert '10 kết quả' in answer.answer_text


def test_whole_year_intent_uses_exclusive_next_january_boundary():
    from analytics_backend.schemas.uc01 import TimeRange
    model = Model(intent=IntentSpec(metric='order_count', time_range=TimeRange(start='2025-01-01', end='2025-12-31')))
    answer, _, _ = agent(model).run('Thống kê theo từng tháng và kênh bán trong năm 2025, lấy top 10', P, 'year')
    assert answer.intent.time_range.end == '2026-01-01'


def test_explicit_exclusive_december_boundary_is_not_changed():
    from analytics_backend.schemas.uc01 import TimeRange
    model = Model(intent=IntentSpec(metric='order_count', time_range=TimeRange(start='2025-01-01', end='2025-12-31')))
    answer, _, _ = agent(model).run('Đếm đơn từ 01/01/2025 đến trước 31/12/2025', P, 'explicit-range')
    assert answer.intent.time_range.end == '2025-12-31'


def test_scope_is_joined_to_the_sentence_when_model_puts_a_period_before_it():
    class Narrator(Model):
        def compose_answer(self, **kwargs):
            from analytics_backend.schemas.uc01 import NaturalAnswer
            return NaturalAnswer(answer_text='Có [[v1]] đơn hàng. [[context]]')
    answer, _, _ = agent(Narrator()).run('Đếm đơn', P, 'scope-punctuation')
    assert '. trong' not in answer.answer_text
    assert answer.answer_text.endswith('.')


@pytest.mark.parametrize('bad_text', ['Có 999999 đơn hàng [[context]].', 'Có [[v999]] [[context]].', 'Có [[v1]].', 'Đây là một phần kết quả: [[v1]] [[context]].'])
def test_invalid_narration_falls_back_without_losing_sql_result(bad_text):
    class BadNarrator(Model):
        def compose_answer(self, **kwargs):
            from analytics_backend.schemas.uc01 import NaturalAnswer
            return NaturalAnswer(answer_text=bad_text)
    answer, _, _ = agent(BadNarrator()).run('Đếm đơn', P, 'bad-narration')
    assert answer.status == 'ok' and answer.sql
    assert '12 đơn hàng' in answer.answer_text and '999999' not in answer.answer_text


@pytest.mark.parametrize('output, accepted', [
    ('{"answer":"Ghi nhận [[v1]] đơn hàng [[context]]."}', True),
    ('{"answer":"Ghi nhận [[v1]] đơn hàng [[context]]."', False),
    ('{"answer":"Ghi nhận 999 đơn hàng [[context]]."}', False),
])
def test_json_wrapped_narration(output, accepted):
    from analytics_backend.schemas.uc01 import NaturalAnswer
    model = Model()
    model.compose_answer = lambda **kwargs: NaturalAnswer(answer_text=output)
    answer, _, _ = agent(model, Executor([{'n': 43353}])).run('Đếm đơn', P, 'wrapped')
    assert answer.status == 'ok' and '43.353' in answer.answer_text
    assert '{' not in answer.answer_text and '999' not in answer.answer_text
    assert answer.answer_text.startswith('Ghi nhận') == accepted


def test_budget():
    model, execution = Model(['SELECT typo FROM orders']*3), Executor()
    answer, _, _ = agent(model, execution).run('Số đơn?', P, 'req')
    assert answer.status == 'error'
    assert answer.attempts == model.calls == 3
    assert execution.calls == 0


@pytest.mark.parametrize('intent,status', [
    (IntentSpec(is_ambiguous=True, clarification_question='Bạn muốn kỳ nào?'), 'ambiguous'),
    (IntentSpec(cannot_answer_reason='Không có dữ liệu Ads'), 'cannot_answer'),
])
def test_early_stop(intent, status):
    model, execution = Model(intent=intent), Executor()
    answer, _, _ = agent(model, execution).run('Câu hỏi', P, 'req')
    assert answer.status == status
    assert answer.sql is None
    assert answer.attempts == 0
    assert execution.calls == model.calls == 0


def test_empty_is_not_retry():
    model = Model()
    answer, _, _ = agent(model, Executor([])).run('Đơn?', P, 'req')
    assert answer.status == 'no_data'
    assert 'Mình chưa tìm thấy dữ liệu phù hợp' in answer.answer_text
    assert model.calls == 1


@pytest.mark.parametrize(('status_filter', 'initial_state', 'preview', 'second_rows', 'expected'), [
    ("o.order_status = 'đã giao'", {}, False, [{'order_id': 'o1'}], ('ok', 2)),
    ("o.order_status = 'đã giao'", {}, False, [], ('no_data', 2)),
    ("o.order_status = 'delivered'", {}, False, [], ('no_data', 1)),
    ("(o.order_status = 'đã giao' OR o.order_status = 'returned')", {}, False, [], ('no_data', 1)),
    ("o.order_status = 'đã giao'", {'attempts': 2}, False, [], ('no_data', 3)),
    ("o.order_status = 'đã giao'", {'attempts': 1, 'empty_result_retry_used': True}, False, [], ('no_data', 2)),
    ("o.order_status = 'đã giao'", {}, True, [], ('no_data', 1)),
])
def test_empty_order_status_retry_is_narrow_and_bounded(status_filter, initial_state, preview, second_rows, expected):
    class OrderSchema(Schema):
        def run(self):
            schema = super().run()
            schema.tables[0].columns.extend([
                ColumnInfo(name='order_status', data_type='text'),
                ColumnInfo(name='order_purchase_timestamp', data_type='timestamp'),
                ColumnInfo(name='region_id', data_type='text'),
            ])
            return schema

    calls, checkpoints = [], []

    class ListingExecutor:
        def run(self, query, request_id, masked_columns=None):
            assert query.verify(request_id)
            calls.append(query)
            rows = second_rows if len(calls) > 1 else []
            return ExecutionResult(success=True, data=rows, row_count=len(rows), approved_preview=preview)

    model = Model([f"SELECT o.order_id FROM orders o WHERE {status_filter} "
                   "AND o.region_id = 'BAC' AND o.order_purchase_timestamp >= '2026-01-01' LIMIT 10"])
    instance = UC01Agent(model, OrderSchema(), ValidateSQLTool(), ListingExecutor())
    answer, _, _ = instance.run('Liệt kê đơn?', P, 'empty-retry', initial_state=initial_state,
        checkpoint=lambda state, node: checkpoints.append((node, state.get('empty_result_retry_used'))))
    assert (answer.status, answer.attempts) == expected
    assert model.calls == 1
    assert len(calls) == answer.attempts - initial_state.get('attempts', 0)
    if len(calls) == 2:
        from sqlglot import parse_one
        before, after = (parse_one(query.sql, read='postgres') for query in calls)
        assert before.sql().replace("'đã giao'", "'delivered'") == after.sql()
        assert calls[0].fingerprint != calls[1].fingerprint
        assert ('generate_sql', True) in checkpoints


def test_security_is_not_retry():
    model, execution = Model(['DELETE FROM orders']), Executor()
    answer, _, _ = agent(model, execution).run('Xóa đơn', P, 'req')
    assert answer.status == 'error'
    assert execution.calls == 0
    assert model.calls == 1


def test_recovered_run_keeps_budget():
    model = Model()
    answer, _, _ = agent(model).run('Đơn?', P, 'req', initial_state={'attempts': 3})
    assert answer.status == 'error'
    assert model.calls == 0


CASES = [json.loads(line) for line in (ROOT / 'evals/uc01/questions/correction_eval.jsonl').read_text(encoding='utf-8').splitlines() if line.strip()]


@pytest.mark.parametrize('case', CASES, ids=lambda c: c['id'])
def test_controlled_correction_suite(case):
    model = Model(case['candidates'])
    answer, _, _ = agent(model, Executor(case.get('data'))).run('Đếm đơn', P, 'req')
    assert answer.status == case['expected_status']
    assert answer.attempts == case['expected_attempts']


def test_failed_provider_still_counts_attempt():
    class Broken(Model):
        def generate_sql(self, **kwargs):
            raise RuntimeError('Do not expose provider secret')
    answer, _, _ = agent(Broken()).run('Đếm đơn', P, 'req')
    assert answer.attempts == 1
    assert answer.status == 'error'
    assert 'secret' not in answer.answer_text


def test_model_can_refuse_but_never_grant_permission():
    class Refusing(Model):
        def generate_sql(self, **kwargs):
            return SQLGenerationOutput(query_plan_summary='Dữ liệu bị hạn chế', permission_denied_reason='Không có quyền')
    executor = Executor()
    answer, _, _ = agent(Refusing(), executor).run('Xem email', P, 'req')
    assert answer.status == 'permission_denied'
    assert executor.calls == 0


def test_sql_generation_receives_the_validator_policy_and_regional_scope():
    captured = {}
    class PolicyAware(Model):
        def generate_sql(self, **kwargs):
            captured.update(kwargs)
            if not kwargs.get('policy_context'):
                return SQLGenerationOutput(query_plan_summary='Thiếu policy', permission_denied_reason='Không xác định được quyền')
            return super().generate_sql(**kwargs)
    class RegionalSchema:
        def run(self):
            return SchemaInfo(tables=[TableInfo(table_name='orders', columns=[
                ColumnInfo(name='order_id', data_type='text'), ColumnInfo(name='region_id', data_type='text')])])
    validator = ValidateSQLTool()
    execution = Executor()
    principal = PrincipalContext(actor_id='demo', role='regional_manager', scopes=['data:read', 'business:read'], assigned_region='NAM')
    answer, _, state = UC01Agent(PolicyAware(), RegionalSchema(), validator, execution).run('vậy thử xem có bao nhiêu đơn hàng', principal, 'regional-count')
    assert answer.status == 'ok'
    assert captured['policy_context'] == validator.policy
    assert captured['principal']['assigned_region'] == 'NAM'
    assert "'NAM'" in answer.sql
    assert 'miền Nam' in answer.answer_text
    assert state['validation'].is_valid and execution.calls == 1


def test_capability_examples_are_distinct_from_overview_and_do_not_query():
    from analytics_backend.schemas.uc01 import RouteDecision
    model = Model()
    model.route_request = lambda question: RouteDecision(kind='capabilities', examples_requested=True)
    execution = Executor()
    answer, _, _ = agent(model, execution).run('vậy bạn chạy ví dụ cho tôi một vài khả năng bạn làm được có được không', P, 'examples')
    assert '1.' in answer.answer_text and '2.' in answer.answer_text
    assert 'số đơn' in answer.answer_text.lower()
    assert model.calls == execution.calls == 0
