import pytest

from evals.uc03.adverse import run_adverse
from evals.uc03.runner import read_cases, run_case, score


@pytest.mark.parametrize('case', read_cases(), ids=lambda case: case['id'])
def test_fixture_report_is_grounded(case):
    result = score(case, *run_case(case))
    assert result['chart_correct'] and result['axes_correct'] and result['chart_valid']
    assert result['claim_count_ok'] and result['caveat_ok']
    assert result['claims_verified'] == result['claims_published']


def test_rejects_invalid_claims_and_caps_repairs():
    assert not [probe for probe in run_adverse() if not probe['passed']]


@pytest.mark.parametrize('month,metric', [('Tháng', 'Số đơn hàng'), ('month', 'order_count')])
def test_monthly_report_preserves_column_aliases(month, metric):
    rows = [[f'2025-{i:02}-01', i * 100] for i in range(12, 0, -1)]
    report, _, _ = run_case({'id': 'monthly-alias', 'columns': {month: '1082', metric: '20'},
                             'data': rows, 'intent': {}, 'question': 'Số đơn hàng từng tháng?'})
    chart = report['chart_spec']
    assert chart['type'] == 'line' and chart['fields'] == {'x': month, 'y': metric}
    assert list(zip(chart['data'][0]['x'], chart['data'][0]['y'])) == [tuple(r) for r in reversed(rows)]
    assert report['insights']
    for insight in report['insights']:
        for cell in insight['evidence']:
            assert cell['value'] == dict(zip((month, metric), rows[cell['row_key']]))[cell['column']]


@pytest.mark.parametrize('name,kind', [('Số đơn hàng', 'none'), ('Mã đơn hàng', 'table')])
def test_single_number_with_display_alias(name, kind):
    report, _, _ = run_case({'id': 'scalar-alias', 'columns': {name: '20'}, 'data': [[43353]],
                             'intent': {}, 'question': 'Tổng số đơn quý IV?'})
    assert report['chart_spec']['type'] == kind
    assert bool(report['insights']) == (kind == 'none')


def test_daily_line_chart_accepts_percent_unit_in_display_alias():
    from unittest.mock import Mock

    metric = 'Tỷ lệ hủy đơn (%)'
    rows = [[f'2026-04-{day:02}', 0.81 if day == 6 else 0] for day in range(1, 8)]
    model = Mock(propose_insights=Mock(return_value={'chart': {'type': 'table'}, 'claims': []}),
                 tokens={}, usage_observations=0, usage_requests=0)
    report, _, _ = run_case({'id': 'daily-percent-alias', 'columns': {'Ngày': '1082', metric: '1700'},
                             'data': rows, 'intent': {}, 'question': 'Vẽ biểu đồ đường tỷ lệ hủy đơn theo ngày.'}, model)
    model.propose_insights.assert_not_called()
    chart = report['chart_spec']
    assert chart['type'] == 'line' and chart['fields'] == {'x': 'Ngày', 'y': metric}
    assert list(zip(chart['data'][0]['x'], chart['data'][0]['y'])) == [tuple(row) for row in rows]


def test_explicit_monthly_bar_chart_keeps_zero_month_and_sorts_dates():
    report, _, _ = run_case({'id': 'monthly-bar', 'columns': {'Tháng': '1082', 'GMV': '20'},
                             'data': [['2026-09-01', 0], ['2026-07-01', 25726550200], ['2026-08-01', 27877676950]],
                             'intent': {}, 'question': 'Vẽ biểu đồ cột GMV theo từng tháng.'})
    chart = report['chart_spec']
    assert chart['type'] == 'bar'
    assert chart['data'][0]['x'] == ['2026-07-01', '2026-08-01', '2026-09-01']
    assert chart['data'][0]['y'] == [25726550200, 27877676950, 0]
