"""Vietnamese summaries grounded in returned values; no extra provider call."""
from datetime import date
from decimal import Decimal
import json
import re
from analytics_backend.agents.insights.charts import ResultShape, folded, number, period

COUNTS = {
    'order_count': 'đơn hàng', 'total_orders': 'đơn hàng', 'orders_count': 'đơn hàng',
    'customer_count': 'khách hàng', 'total_customers': 'khách hàng',
    'unique_customers_with_orders': 'khách hàng khác nhau đã có đơn hàng',
    'customers_with_orders': 'khách hàng đã có đơn hàng',
    'unique_customers': 'khách hàng khác nhau', 'distinct_customers': 'khách hàng khác nhau',
    'unique_customer_count': 'khách hàng khác nhau', 'distinct_customer_count': 'khách hàng khác nhau',
    'product_count': 'sản phẩm', 'total_products': 'sản phẩm',
    'seller_count': 'nhà bán', 'employee_count': 'nhân viên',
}
MONEY = {'gmv': 'GMV', 'net_gmv': 'GMV thuần', 'aov': 'Giá trị đơn hàng trung bình',
         'revenue': 'Doanh thu', 'total_revenue': 'Tổng doanh thu', 'refund_amount': 'Tiền hoàn trả'}
LABELS = {
    **{key: 'Số ' + noun for key, noun in COUNTS.items()}, **MONEY,
    'category': 'Danh mục', 'category_name': 'Danh mục',
    'product_category_name_vietnamese': 'Danh mục',
    'channel': 'Kênh bán', 'channel_name': 'Kênh bán',
    'region_name': 'Miền', 'province_name': 'Tỉnh/thành', 'month': 'Tháng', 'year': 'Năm',
    'order_status': 'Trạng thái đơn hàng', 'product_name': 'Sản phẩm',
    'cancel_rate': 'Tỷ lệ hủy đơn', 'cancellation_rate': 'Tỷ lệ hủy đơn',
    'cancel_rate_pct': 'Tỷ lệ hủy đơn', 'cancellation_rate_pct': 'Tỷ lệ hủy đơn',
    'return_rate': 'Tỷ lệ hoàn trả', 'growth_rate': 'Tỷ lệ tăng trưởng',
    'n': 'Số lượng', 'count': 'Số lượng', 'total': 'Tổng', 'value': 'Giá trị',
}


def _key(key):
    return re.sub(r'(?<=[a-z])(?=[A-Z])', '_', key).lower()


def _value(value):
    if value is None:
        return 'chưa có giá trị'
    if isinstance(value, bool):
        return 'có' if value else 'không'
    if isinstance(value, (int, float, Decimal)):
        # Decimal(str(...)) preserves the returned precision without rounding to millions.
        number = Decimal(str(value))
        if not number.is_finite():
            return str(value)
        text = format(number, ',f')
        if '.' in text:
            text = text.rstrip('0').rstrip('.')
        return text.replace(',', ' ').replace('.', ',').replace(' ', '.')
    return json.dumps(value, ensure_ascii=False, default=str) if isinstance(value, (list, dict)) else str(value)


def _label(key, index=1):
    normalized = _key(key)
    if normalized in LABELS:
        return LABELS[normalized]
    # Keep Vietnamese display aliases, but never use an unknown English alias as prose.
    return key.replace('_', ' ') if re.search(r'[À-ỹĐđ]', key) else f'Chỉ số {index}'


def column_labels(rows):
    keys = dict.fromkeys(key for row in rows for key in row)
    return {key: _label(key, index) for index, key in enumerate(keys, start=1)}


def _metric(key, intent, single=False):
    normalized = _key(key)
    # Generic aliases may use the parsed metric only for a single scalar result.
    if single and normalized in ('n', 'count', 'total', 'value') and intent.metric:
        metric = _key(intent.metric)
        if metric in COUNTS or metric in MONEY:
            return metric
    return normalized


def _amount(key, value, display_unit='vnd'):
    text = _value(value)
    if value is not None and isinstance(value, (int, float, Decimal)) and not isinstance(value, bool):
        if key in COUNTS:
            return f'{text} {COUNTS[key]}'
        if key in MONEY:
            if display_unit == 'million_vnd':
                return f'{_value(Decimal(str(value)) / Decimal(1000000))} triệu đồng'
            return f'{text} đồng'
    return text


def query_context(intent, principal):
    region = {'BAC': 'miền Bắc', 'TRUNG': 'miền Trung', 'NAM': 'miền Nam'}.get(principal.assigned_region)
    context = f' ở {region}' if principal.role == 'regional_manager' and region else ''
    def day(value):
        try:
            return date.fromisoformat(value).strftime('%d/%m/%Y')
        except ValueError:
            return value
    if intent.time_range.start:
        context += f' từ ngày {day(intent.time_range.start)}'
    if intent.time_range.end:
        context += f' đến trước ngày {day(intent.time_range.end)}' if intent.time_range.start else f' trước ngày {day(intent.time_range.end)}'
    return context


def result_text(intent, execution, principal, display_unit='vnd'):
    rows = execution.data
    labels = column_labels(rows)
    context = query_context(intent, principal)
    if len(rows) == 1 and len(rows[0]) == 1:
        key, value = next(iter(rows[0].items()))
        metric = _metric(key, intent, single=True)
        amount = _amount(metric, value, display_unit)
        if metric in COUNTS and isinstance(value, (int, float, Decimal)) and not isinstance(value, bool):
            timed = intent.time_range.start or intent.time_range.end
            text = f'{"Có" if timed else "Hiện có"} {amount}{context}'
            text += '.' if timed else ' trong dữ liệu hiện có.'
        else:
            label = LABELS.get(metric, labels[key])
            text = f'{label}{context}: chưa có giá trị để hiển thị.' if value is None else f'{label}{context} là {amount}.'
    elif len(rows) == 1:
        text = f'Các thông tin tìm được{context} như sau:\n' + '\n'.join(
            f'• {labels[key]}: {_amount(_key(key), value, display_unit)}' for key, value in rows[0].items())
    else:
        text = f'Dưới đây là một phần kết quả{context}.' if execution.truncated else f'Mình tìm thấy {_value(len(rows))} kết quả phù hợp{context}.'
        text += '\n' + '\n'.join('• ' + '; '.join(
            f'{labels[key]}: {_amount(_key(key), value, display_unit)}' for key, value in row.items()) for row in rows[:3])
        if len(rows) > 3:
            text += '\nBạn có thể xem các kết quả còn lại trong bảng bên dưới.'
    if execution.truncated:
        text += '\nKết quả đang hiển thị đã được giới hạn, nên chưa phản ánh toàn bộ dữ liệu phù hợp.'
    return text


def daily_maximum_text(question, intent, execution, principal, display_unit, english=False):
    request = folded(question)
    if (execution.truncated or execution.masked_columns
            or not re.search(r'\b(?:ngay nao|which day|what day)\b', request)
            or not re.search(r'\b(?:cao nhat|lon nhat|highest|maximum)\b', request)):
        return None
    shape = ResultShape(execution.columns, execution.data)
    if len(shape.roles) != 2 or len(shape.times) != 1 or len(shape.metrics) != 1:
        return None
    axis, metric = shape.times[0], shape.metrics[0]
    day_dimensions = {'day', 'date', 'ngay', 'order_date'}
    if (not shape.unique(axis) or shape.cadence(axis) not in (None, 'day')
            or not (shape.cadence(axis) == 'day'
                    or any(folded(dimension) in day_dimensions for dimension in intent.dimensions))):
        return None
    if any(not re.fullmatch(r'\d{4}-\d{2}-\d{2}', str(row.get(axis))) for row in execution.data):
        return None
    days = [period(row[axis], axis) for row in execution.data]
    if any(day is None for day in days) or len({day.date() for day in days}) != len(days):
        return None
    observed = [(day.date(), number(row.get(metric))) for day, row in zip(days, execution.data)]
    values = [value for _, value in observed if value is not None]
    if not values:
        return None
    maximum = max(values)
    amount = _amount(_key(metric), maximum, display_unit)
    if metric.endswith(' (%)') or re.search(r'(?:pct|percent|phan_tram)$', folded(metric)):
        amount += '%'
    winners = sorted(day for day, value in observed if value == maximum)
    if english:
        dates = ', '.join(day.isoformat() for day in winners)
        if _key(metric) in MONEY:
            amount = (f'{maximum / Decimal(1000000):f} million VND' if display_unit == 'million_vnd'
                      else f'{maximum:f} VND')
        else:
            amount = f"{maximum:f}{'%' if amount.endswith('%') else ''}"
        return f'The highest value in the returned data was {amount}, recorded on {dates}. See the table for each day.'
    dates = ', '.join(day.strftime('%d/%m/%Y') for day in winners)
    label = _label(metric.removesuffix(' (%)')) if metric.endswith(' (%)') else LABELS.get(_key(metric), 'Giá trị')
    context = query_context(intent, principal)
    return f'{label} cao nhất trong dữ liệu truy vấn{context} là {amount}, ghi nhận ngày {dates}. Bạn có thể xem số liệu từng ngày trong bảng.'


def monthly_gmv_difference_text(question, intent, execution, display_unit):
    request = folded(question)
    if (execution.truncated or execution.masked_columns
            or not all(term in request for term in ('gmv', 'thang', 'cao nhat', 'chenh lech'))
            or not re.search(r'\b(?:thu hai|thu 2)\b', request)):
        return None
    shape = ResultShape(execution.columns, execution.data)
    if len(shape.roles) != 2 or len(shape.times) != 1 or len(shape.metrics) != 1:
        return None
    axis, metric = shape.times[0], shape.metrics[0]
    if shape.cadence(axis) != 'month' or _key(metric) not in ('gmv', 'gmv_(vnd)', 'gmv_(đồng)'):
        return None
    months = {}
    for row in execution.data:
        timestamp = period(row.get(axis), axis)
        if timestamp is None:
            return None
        month = timestamp.year * 12 + timestamp.month - 1
        if month in months:
            return None
        months[month] = number(row.get(metric))
    ranked = sorted(((value, month) for month, value in months.items() if value is not None), reverse=True)
    if len(ranked) < 2 or ranked[0][0] == ranked[1][0]:
        return None

    def month_label(month):
        return f'{month % 12 + 1:02}/{month // 12}'

    high, first = ranked[0]
    next_high, second = ranked[1]
    text = (f'Trong các tháng có số liệu, tháng {month_label(first)} có GMV cao nhất '
            f'({_amount("gmv", high, display_unit)}), hơn tháng {month_label(second)} đứng thứ hai '
            f'({_amount("gmv", next_high, display_unit)}) đúng {_amount("gmv", high - next_high, display_unit)}.')
    if intent.time_range.start and intent.time_range.end:
        start = date.fromisoformat(intent.time_range.start)
        end = date.fromisoformat(intent.time_range.end)
        start_month = start.year * 12 + start.month - 1
        end_month = end.year * 12 + end.month - 1 + (end.day != 1)
        missing = [month_label(month) for month in range(start_month, end_month) if months.get(month) is None]
        if missing:
            text += f' Bảng kết quả chưa có số liệu GMV cho tháng {", ".join(missing)}.'
    return text
