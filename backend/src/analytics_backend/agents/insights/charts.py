"""Choose and build Plotly traces using only matched cells of the final result."""
import re
import unicodedata
from datetime import date, datetime, timezone
from decimal import Decimal

from analytics_backend.schemas.uc03 import ChartChoice

CHART_REASON = {
    'bar': 'Biểu đồ cột so sánh cùng một chỉ số giữa các nhóm.',
    'line': 'Biểu đồ đường thể hiện chỉ số theo thứ tự thời gian.',
    'scatter': 'Mỗi điểm biểu diễn hai chỉ số quan sát trên cùng một dòng.',
    'pie': 'Biểu đồ tròn thể hiện cơ cấu giữa các nhóm trong phạm vi truy vấn.',
    'table': 'Bảng cho phép đối chiếu các giá trị theo từng dòng.',
    'none': 'Kết quả không cần biểu đồ.',
}


def folded(value):
    return ''.join(c for c in unicodedata.normalize('NFD', value.casefold().replace('đ', 'd'))
                   if not unicodedata.combining(c))


def number(value):
    if type(value) in (int, float, Decimal):
        parsed = Decimal(str(value))
        if parsed.is_finite():
            return parsed
    return None


def period(value, column):
    """Comparable UTC instant, or None when this is not a supported time axis."""
    name = folded(column)
    text = str(value)
    try:
        if re.fullmatch(r'\d{4}', text) and re.search(r'year|nam', name):
            return datetime(int(text), 1, 1)
        if re.fullmatch(r'\d{1,2}', text) and name in ('month', 'thang', 'month_number'):
            return datetime(2000, int(text), 1)
        if re.fullmatch(r'\d{4}-\d{2}', text):
            return datetime.fromisoformat(text + '-01')
        if re.fullmatch(r'\d{4}-[Qq][1-4]', text):
            return datetime(int(text[:4]), 1 + 3 * (int(text[-1]) - 1), 1)
        if re.match(r'\d{4}-\d{2}-\d{2}(?:$|[ T])', text):
            instant = datetime.fromisoformat(text.replace('Z', '+00:00'))
            return instant.astimezone(timezone.utc).replace(tzinfo=None) if instant.tzinfo else instant
    except (ValueError, OverflowError):
        pass
    return None


def safe_label(value):
    if type(value) is int:
        return True
    return isinstance(value, str) and 0 < len(value.strip()) <= 120 and not any(
        c in '<>«»' or unicodedata.category(c).startswith('C') for c in value)


class ResultShape:
    def __init__(self, columns, rows):
        self.rows = rows
        if not isinstance(rows, list) or any(not isinstance(row, dict) for row in rows):
            raise ValueError('UC03_SOURCE_INVALID')
        names = [c['name'] for c in columns] if columns else list(rows[0]) if rows else []
        if len(set(names)) != len(names):
            raise ValueError('UC03_SOURCE_INVALID')
        self.metrics, self.times, self.groups = [], [], []
        self.roles = {}
        for name in names:
            # SQL display aliases may contain spaces and a percent unit. Only normalize the lookup key:
            # chart axes and evidence must still address the original result column.
            key = name.removesuffix(' (%)').replace(' ', '_') if isinstance(name, str) else ''
            if not re.fullmatch(r'[^\W\d]\w{0,62}', key):
                self.roles[name] = 'detail'
                continue
            values = [r.get(name) for r in rows if r.get(name) is not None]
            key = folded(key)
            if not values or re.search(r'(?:^|_)(?:id|uuid|sku|code|ma)(?:_|$)', key):
                role = 'detail'
            elif all(period(v, name) is not None for v in values):
                self.times.append(name)
                role = 'time'
            elif all(number(v) is not None for v in values):
                self.metrics.append(name)
                role = 'metric'
            elif all(safe_label(v) for v in values):
                self.groups.append(name)
                role = 'group'
            else:
                role = 'detail'
            self.roles[name] = role

    def unique(self, column):
        keys = [row.get(column) for row in self.rows]
        return all(safe_label(k) for k in keys) and len(keys) == len(set(keys))

    def scalar(self):
        return len(self.rows) == 1 and len(self.roles) == 1 and len(self.metrics) == 1

    def choose(self, question, partial):
        if not self.rows or self.scalar():
            return ChartChoice(type='none')
        if len(self.roles) != 2 or len(self.rows) < 2:
            return ChartChoice(type='table')
        intent = folded(question)
        if len(self.metrics) == 2:
            if re.search(r'quan he|tuong quan|lien he|scatter|relationship|correlat|versus', intent):
                return ChartChoice(type='scatter', x=self.metrics[0], y=self.metrics[1])
        elif len(self.metrics) == 1:
            metric = self.metrics[0]
            if self.times and self.unique(self.times[0]):
                kind = 'bar' if re.search(r'\b(?:bieu do cot|bar (?:chart|graph|plot))\b', intent) else 'line'
                return ChartChoice(type=kind, x=self.times[0], y=metric)
            if self.groups and self.unique(self.groups[0]):
                labels = self.groups[0]
                kind = 'bar'
                if (not partial and 2 <= len(self.rows) <= 6
                        and re.search(r'co cau|t[iy] trong|phan bo|t[iy] le dong gop|share|composition|breakdown|proportion', intent)
                        and self.pie_ok(labels, metric)):
                    kind = 'pie'
                return ChartChoice(type=kind, x=labels, y=metric)
        return ChartChoice(type='table')

    def pie_ok(self, label, metric):
        key = folded(metric)
        # Ratios, averages and counts of distinct people across overlapping
        # categories are not additive even when they happen to sum to 100.
        additive = re.search(r'gmv|revenue|sales|amount|count|orders|transactions|quantity|units|doanh_thu|so_don', key)
        if not additive or re.search(r'avg|mean|rate|pct|percent|distinct|unique|customer|ratio', key):
            return False
        if re.search(r'(?:^|_)(?:tag|tags|segment|cohort)(?:_|$)', folded(label)):
            return False
        nums = [number(row.get(metric)) for row in self.rows]
        return all(n is not None and n >= 0 for n in nums) and sum(nums) > 0

    def ordered(self, column):
        return sorted(range(len(self.rows)), key=lambda i: period(self.rows[i][column], column))

    def cadence(self, column):
        name = folded(column)
        if 'month' in name or 'thang' in name:
            return 'month'
        if 'quarter' in name or 'quy' in name:
            return 'quarter'
        if 'year' in name or name == 'nam':
            return 'year'
        if 'week' in name or 'tuan' in name:
            return 'week'
        if name in ('day', 'date', 'ngay', 'order_date'):
            return 'day'
        return None

    def discontinuity(self, column, left, right):
        previous, current = (period(self.rows[i][column], column) for i in (left, right))
        steps = (current.year - previous.year) * 12 + current.month - previous.month
        cadence = self.cadence(column)
        if cadence in ('month', 'quarter', 'year'):
            return steps > {'month': 1, 'quarter': 3, 'year': 12}[cadence]
        if cadence in ('day', 'week'):
            return (current.date() - previous.date()).days > (1 if cadence == 'day' else 7)
        return False

    def period_gap(self, axis, metric, start=None, end=None):
        keys = self.ordered(axis)
        if any(self.rows[i].get(metric) is None for i in keys):
            return True
        if any(self.discontinuity(axis, a, b) for a, b in zip(keys, keys[1:])):
            return True
        try:
            # UC-01 time_range.end is exclusive. A mid-month boundary proves
            # that at least one returned monthly bucket covers only part of it.
            if self.cadence(axis) == 'month':
                months = {(p.year, p.month) for p in (period(self.rows[i][axis], axis) for i in keys)}
                return any(d.day != 1 and (d.year, d.month) in months
                           for d in (date.fromisoformat(v) for v in (start, end) if v))
        except (ValueError, TypeError):
            pass
        return False


def build_chart(shape, chart, partial):
    kind, x, y = chart.type, chart.x, chart.y
    rows = shape.rows
    if kind in ('none', 'table'):
        if x is not None or y is not None or (kind == 'none' and rows and not shape.scalar()):
            raise ValueError('UC03_CHART_TYPE')
        return {'type': kind, 'fields': {}, 'data': []}
    if (len(shape.roles) != 2 or len(rows) < 2 or x == y or y not in shape.metrics
            or x not in shape.roles):
        raise ValueError('UC03_CHART_FIELDS')
    fields = {'x': x, 'y': y}
    if kind == 'scatter':
        if x not in shape.metrics:
            raise ValueError('UC03_CHART_FIELDS')
        points = [r for r in rows if number(r.get(x)) is not None and number(r.get(y)) is not None]
        if len(points) < 2:
            raise ValueError('UC03_CHART_PAIRS')
        data = [{'type': 'scatter', 'mode': 'markers', 'x': [r[x] for r in points], 'y': [r[y] for r in points]}]
    elif kind == 'line':
        if x not in shape.times or not shape.unique(x):
            raise ValueError('UC03_CHART_FIELDS')
        keys = shape.ordered(x)
        segments = [[]]
        for i in keys:
            if segments[-1] and shape.discontinuity(x, segments[-1][-1], i):
                segments.append([])
            segments[-1].append(i)
        data = [{'type': 'scatter', 'mode': 'lines+markers', 'x': [rows[i][x] for i in segment],
                 'y': [rows[i].get(y) for i in segment]} for segment in segments]
    else:
        if (x not in shape.groups and not (kind == 'bar' and x in shape.times)) or not shape.unique(x):
            raise ValueError('UC03_CHART_FIELDS')
        keys = shape.ordered(x) if x in shape.times else range(len(rows))
        labels, values = [rows[i][x] for i in keys], [rows[i].get(y) for i in keys]
        if kind == 'pie':
            if partial or not 2 <= len(rows) <= 6 or not shape.pie_ok(x, y):
                raise ValueError('UC03_PIE_SCOPE')
            fields = {'labels': x, 'values': y}
            data = [{'type': 'pie', 'labels': labels, 'values': values}]
        else:
            data = [{'type': 'bar', 'x': labels, 'y': values}]
    return {'type': kind, 'fields': fields, 'data': data}

