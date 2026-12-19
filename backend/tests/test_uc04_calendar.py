from copy import deepcopy
import pytest
from analytics_backend.memories.calendar import calendar_reference


@pytest.mark.parametrize('start,end,expected_start,expected_end', [
    ('2025-09-01', '2025-10-01', '2025-04-01', '2025-07-01'),
    ('2025-07-01', '2025-10-01', '2025-04-01', '2025-07-01'),
    ('2026-01-01', '2026-02-01', '2025-10-01', '2026-01-01'),
    ('2024-02-01', '2024-03-01', '2023-10-01', '2024-01-01'),
    ('2025-04-01', '2025-07-01', '2025-01-01', '2025-04-01'),
])
def test_previous_quarter_uses_analyzed_period_and_exclusive_end(start, end, expected_start, expected_end):
    state = {'metric': 'order_count', 'time_range': {'start': start, 'end': end}}
    original = deepcopy(state)
    assert calendar_reference(state) == {'status': 'single_quarter',
        'previous_quarter': {'start': expected_start, 'end': expected_end}}
    assert state == original


@pytest.mark.parametrize('period,status', [
    ({'start': '2025-01-01', 'end': '2026-01-01'}, 'multiple_quarters'),
    ({'start': '2025-09-01', 'end': '2025-10-02'}, 'multiple_quarters'),
    ({}, 'missing_or_invalid_period'),
    ({'start': None, 'end': None}, 'missing_or_invalid_period'),
    ({'start': 'invalid', 'end': '2025-10-01'}, 'missing_or_invalid_period'),
    ({'start': '2025-09-01', 'end': '2025-09-01'}, 'missing_or_invalid_period'),
    ({'start': '2025-10-01', 'end': '2025-09-01'}, 'missing_or_invalid_period'),
    ({'start': '0001-01-01', 'end': '0001-04-01'}, 'previous_quarter_out_of_range'),
])
def test_calendar_does_not_guess_missing_ambiguous_or_invalid_reference(period, status):
    assert calendar_reference({'time_range': period}) == {'status': status}


def test_planner_receives_calendar_facts_without_mutating_context_or_an_extra_call():
    from analytics_backend.memories.model import MemoryModel
    from analytics_backend.memories.analysis_state import TurnPlan
    model = object.__new__(MemoryModel)
    captured = []
    def call(schema, data):
        captured.append(data)
        return TurnPlan(kind='followup')
    model._call = call
    context = {'analysis_state': {'metric': 'order_count',
        'time_range': {'start': '2025-09-01', 'end': '2025-10-01'}}}
    original = deepcopy(context)
    model.plan_turn('Previous quarter?', context, 'orders')
    assert len(captured) == 1
    assert captured[0]['calendar_reference']['previous_quarter'] == {
        'start': '2025-04-01', 'end': '2025-07-01'}
    assert context == original
