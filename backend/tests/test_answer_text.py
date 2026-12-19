from decimal import Decimal
from analytics_backend.agents.text_to_sql.answer_text import result_text
from analytics_backend.schemas.uc01 import IntentSpec, TimeRange
from analytics_db_tools.contracts import ExecutionResult, PrincipalContext

SOUTH = PrincipalContext(actor_id='demo', role='regional_manager', scopes=['business:read'], assigned_region='NAM')


def result(rows, truncated=False):
    return ExecutionResult(success=True, data=rows, row_count=len(rows), truncated=truncated)


def test_order_count_reads_as_a_sentence_with_scope_and_vietnamese_number():
    text = result_text(IntentSpec(metric='order_count'), result([{'order_count': 624474}]), SOUTH)
    assert text == 'Hiện có 624.474 đơn hàng ở miền Nam trong dữ liệu hiện có.'
    assert 'order_count' not in text


def test_unique_customers_with_orders_is_vietnamese_and_preserves_distinct_meaning():
    text = result_text(IntentSpec(metric='customer_count'), result([{'unique_customers_with_orders': 623590}]), SOUTH)
    assert '623.590 khách hàng khác nhau đã có đơn hàng' in text
    assert 'miền Nam' in text and 'unique' not in text and 'customers' not in text


def test_unrecognized_alias_does_not_leak_english_into_answer_or_labels():
    from analytics_backend.agents.text_to_sql.answer_text import column_labels
    rows = [{'unexpected_metric_alias': 42, 'another_metric': 7}]
    text = result_text(IntentSpec(), result(rows), SOUTH)
    assert 'unexpected' not in text and 'another' not in text
    assert column_labels(rows) == {'unexpected_metric_alias': 'Chỉ số 1', 'another_metric': 'Chỉ số 2'}


def test_zero_count_is_a_valid_result_and_has_no_invented_period():
    text = result_text(IntentSpec(metric='order_count'), result([{'n': 0}]), SOUTH)
    assert '0 đơn hàng' in text
    assert '2026' not in text


def test_gmv_keeps_decimal_precision_and_half_open_period():
    intent = IntentSpec(metric='gmv', time_range=TimeRange(start='2026-09-01', end='2026-10-01'))
    text = result_text(intent, result([{'gmv': Decimal('1234567.89')}]), SOUTH)
    assert '1.234.567,89 đồng' in text
    assert '01/09/2026' in text and 'trước ngày 01/10/2026' in text


def test_grouped_results_summarize_actual_values_without_inventing_a_trend():
    text = result_text(IntentSpec(metric='gmv', dimensions=['category']), result([
        {'category_name': 'Điện tử', 'gmv': 1200000},
        {'category_name': 'Thời trang', 'gmv': 800000},
    ]), SOUTH)
    assert '2 kết quả' in text
    assert 'Điện tử' in text and '1.200.000 đồng' in text
    assert 'Thời trang' in text and '800.000 đồng' in text
    assert 'tăng' not in text and 'category_name' not in text


def test_multiple_metrics_use_labels_and_do_not_turn_a_ratio_into_percent():
    text = result_text(IntentSpec(), result([{'order_count': 100, 'gmv': 250000, 'cancel_rate': 0.12}]), SOUTH)
    assert 'Số đơn hàng' in text and 'GMV' in text
    assert '0,12' in text and '12%' not in text


def test_null_is_not_reported_as_zero_and_unknown_units_are_not_invented():
    text = result_text(IntentSpec(), result([{'custom_value': None}]), SOUTH)
    assert 'chưa có giá trị' in text.lower()
    assert 'đồng' not in text and '0' not in text


def test_identifier_strings_keep_leading_zeroes_and_do_not_gain_a_currency():
    text = result_text(IntentSpec(), result([{'reference_code': '001234'}]), SOUTH)
    assert '001234' in text and 'đồng' not in text


def test_truncated_preview_does_not_claim_a_total_and_limits_examples():
    text = result_text(IntentSpec(metric='order_count', dimensions=['channel']), result([
        {'channel_name': f'Kênh {i}', 'order_count': i} for i in range(6)
    ], truncated=True), SOUTH)
    assert 'một phần' in text.lower() and 'giới hạn' in text.lower()
    assert 'Kênh 0' in text and 'Kênh 3' not in text
    assert 'tổng cộng' not in text.lower()


def test_monthly_gmv_difference_is_calculated_and_missing_month_is_explicit():
    from analytics_backend.agents.text_to_sql.answer_text import monthly_gmv_difference_text

    intent = IntentSpec(metric='GMV', dimensions=['month'],
                        time_range=TimeRange(start='2026-07-01', end='2026-10-01'))
    question = 'Tháng nào có GMV cao nhất, kèm mức chênh lệch so với tháng đứng thứ hai?'
    rows = [{'Tháng': '2026-07-01', 'GMV': 25726550200}, {'Tháng': '2026-08-01', 'GMV': 27877676950}]
    text = monthly_gmv_difference_text(question, intent, result(rows), 'vnd')
    assert '2.151.126.750 đồng' in text and 'chưa có số liệu GMV cho tháng 09/2026' in text

    text = monthly_gmv_difference_text(question, intent, result(rows + [{'Tháng': '2026-09-01', 'GMV': 0}]), 'vnd')
    assert '2.151.126.750 đồng' in text and 'chưa có số liệu' not in text
