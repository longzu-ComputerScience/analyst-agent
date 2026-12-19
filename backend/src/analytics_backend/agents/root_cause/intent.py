"""Deterministic parsing of a Vietnamese "why" question.

Only whitelisted values come out of here: a metric key, ISO periods, a direction
and focus filters whose values exist in the schema catalogs.
"""
import re
import unicodedata
from dataclasses import dataclass, field
from datetime import date
from .metrics import find_metric
from .sql_builder import Period

DECREASE = ('giảm', 'sụt', 'đi xuống', 'tụt', 'thấp hơn', 'kém đi', 'đi xuống')
INCREASE = ('tăng', 'đi lên', 'cao hơn')
REGION_WORDS = {'miền bắc': 'BAC', 'miền trung': 'TRUNG', 'miền nam': 'NAM'}
MONTH = re.compile(r'tháng\s*(\d{1,2})(?:\s*(?:/|-|năm)\s*(\d{4}))?')
QUARTER = re.compile(r'quý\s*([1-4])(?:\s*(?:/|-|năm)\s*(\d{4}))?')


@dataclass
class RootCauseIntent:
    metric: str | None = None
    current: Period | None = None
    baseline: Period | None = None
    direction: str = 'none'
    scope: list[dict] = field(default_factory=list)
    missing: list[str] = field(default_factory=list)


def normalize(text: str) -> str:
    return re.sub(r'\s+', ' ', unicodedata.normalize('NFC', text).lower()).strip()


def _month(year, month):
    start = date(year, month, 1)
    end = date(year + (month == 12), month % 12 + 1, 1)
    return Period(start, end)


def _previous(period: Period) -> Period:
    months = (period.end.year - period.start.year) * 12 + period.end.month - period.start.month
    index = period.start.year * 12 + period.start.month - 1 - months
    return Period(date(index // 12, index % 12 + 1, 1), period.start)


def _periods(text):
    found = []
    for match in MONTH.finditer(text):
        month, year = int(match.group(1)), match.group(2)
        if 1 <= month <= 12:
            found.append((match.start(), 'm', month, int(year) if year else None))
    for match in QUARTER.finditer(text):
        year = match.group(2)
        found.append((match.start(), 'q', int(match.group(1)), int(year) if year else None))
    found.sort()
    known = next((y for *_, y in found if y), None)
    periods = []
    for _, kind, value, year in found:
        year = year or known
        if not year:
            continue
        if kind == 'm':
            periods.append(_month(year, value))
        else:
            start = _month(year, 3 * value - 2).start
            periods.append(Period(start, _month(year, 3 * value).end))
    return periods


def _direction(text):
    hits = [(text.find(w), 'decrease') for w in DECREASE if w in text]
    hits += [(text.find(w), 'increase') for w in INCREASE if w in text]
    return min(hits)[1] if hits else 'none'


def parse(question: str, catalogs: dict | None = None) -> RootCauseIntent:
    text = normalize(question)
    intent = RootCauseIntent(metric=find_metric(text), direction=_direction(text))
    periods = _periods(text)
    if periods:
        intent.current = periods[0]
        intent.baseline = periods[1] if len(periods) > 1 else _previous(periods[0])
        if 'cùng kỳ' in text and len(periods) == 1:
            p = periods[0]
            intent.baseline = Period(p.start.replace(year=p.start.year - 1), p.end.replace(year=p.end.year - 1))
    for word, region in REGION_WORDS.items():
        if word in text:
            intent.scope.append({'dimension': 'region', 'value': region})
            break
    for channel_id, name in (catalogs or {}).get('channel', {}).items():
        brand = normalize(name).replace('việt kết', '').strip()
        if brand and re.search(rf'(?<!\w){re.escape(brand)}(?!\w)', text):
            intent.scope.append({'dimension': 'channel', 'value': channel_id})
            break
    if not intent.metric:
        intent.missing.append('metric')
    if not intent.current:
        intent.missing.append('period')
    return intent
