from copy import deepcopy
import json
from pathlib import Path
import pytest
from evals.uc04.reporting import summarize, compare, suite_fingerprint, difficulty_for


def row(turn, passed=True):
    return {'conversation': 'UC04-01', 'turn': turn, 'expected': 'sql', 'followup': True,
            'passed': passed, 'duration_ms': 100 * turn,
            'tokens': {'input_tokens': 100, 'output_tokens': 10, 'total_tokens': 110}}


def test_offline_metrics_use_followup_denominator_and_do_not_invent_missing_usage_or_prices():
    report = {'cases': [row(2), row(3, False), {**row(1), 'followup': False}]}
    result = summarize(report)
    assert result['followup_sql'] == {'passed': 1, 'total': 2, 'ex': .5}
    assert result['followup_sql_by_difficulty']['hard']['ex'] == 1
    assert result['followup_sql_by_difficulty']['medium']['ex'] == 0
    assert result['latency_ms']['mean'] == 200
    assert result['tokens']['mean_per_measured_turn']['total_tokens'] == 110
    assert result['cost'] is None
    priced = summarize(report, {'input': 1, 'output': 2, 'currency': 'USD'})
    assert priced['cost']['estimated_total'] == pytest.approx(.00036)
    del report['cases'][0]['tokens']
    result = summarize(report, {'input': 1, 'output': 2})
    assert result['cost'] is None and result['tokens']['missing_turns'] == 1
    report['cases'][1]['usage_complete'] = False
    result = summarize(report)
    assert result['tokens']['missing_turns'] == 2


def test_comparison_requires_two_distinct_complete_runs_with_same_suite_and_snapshot():
    cases = [{'id': f'C{i}', 'turns': [{}] * 4} for i in range(5)]
    baseline = {'coverage_complete': True, 'evaluation_id': 'before', 'snapshot': 'fixed',
                'suite_fingerprint': suite_fingerprint(cases),
                'cases': [{**row(t), 'conversation': c['id']} for c in cases for t in range(1, 5)]}
    candidate = deepcopy(baseline)
    candidate['evaluation_id'] = 'after'
    assert compare(baseline, candidate, cases)['comparison_verified']
    assert not compare(baseline, baseline, cases)['comparison_verified']
    del candidate['suite_fingerprint']
    assert not compare(baseline, candidate, cases)['comparison_verified']
    candidate = deepcopy(baseline)
    candidate['evaluation_id'] = 'after'
    candidate['cases'].pop()
    assert not compare(baseline, candidate, cases)['comparison_verified']


def test_reviewed_core_fixture_has_difficulty_for_every_sql_turn():
    path = Path(__file__).resolve().parents[2] / 'evals/uc04/question/conversations.jsonl'
    cases = [json.loads(line) for line in path.read_text(encoding='utf-8').splitlines() if line.strip()]
    for case in cases:
        for index, turn in enumerate(case['turns'], 1):
            if turn['expected'] == 'sql':
                assert difficulty_for(case['id'], index) in ('easy', 'medium', 'hard')
    assert difficulty_for('unknown', 1) is None


@pytest.mark.parametrize(
    ('suite', 'turn', 'proof', 'required_field'),
    [
        ('clarification', {'expected': 'clarification'},
         {'status': 'waiting_input', 'execution_calls': 0, 'state_unchanged': True}, 'state_unchanged'),
        ('compaction', {'expected': 'sql', 'expect_compaction': True},
         {'compaction_passed': True}, 'compaction_passed'),
    ],
)
def test_supplementary_suite_requires_complete_coverage_and_behavior_evidence(suite, turn, proof, required_field):
    from evals.uc04.runner import score_suite

    fixtures = [{'id': 'UC04-01', 'turns': [turn]}]
    record = {**row(1), 'expected': turn['expected'], **proof}
    report = score_suite({'cases': [record]}, suite, fixtures)
    assert report['coverage_complete']
    assert report['behavior_gate_passed']
    assert not score_suite({'cases': [record, record]}, suite, fixtures)['coverage_complete']
    del record[required_field]
    assert not score_suite({'cases': [record]}, suite, fixtures)['behavior_gate_passed']
