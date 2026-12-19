from dataclasses import dataclass
from datetime import date, timedelta

from analytics_backend.schemas.uc11 import PeriodInput, Window

DAY = timedelta(days=1)


@dataclass(frozen=True)
class Period:
    start: date
    end: date

    @property
    def days(self):
        return (self.end - self.start).days


def shift_month(start, offset):
    year, month = divmod(start.year * 12 + start.month - 1 + offset, 12)
    return date(year, month + 1, 1)


def normalize(period: PeriodInput):
    start, end = period.start_date, period.end_date
    if not 1900 <= start.year <= 2100 or not start <= end <= date(2101, 1, 1):
        raise ValueError('INVALID_REPORT_PERIOD')
    stop = end + DAY
    iso_year, week, weekday = start.isocalendar()
    if period.kind == 'week' or period.kind is None and weekday == 1 and stop - start == 7 * DAY:
        if weekday != 1 or stop - start != 7 * DAY or not 1900 <= iso_year <= 2100:
            raise ValueError('INVALID_REPORT_PERIOD')
        try:
            year_start = date.fromisocalendar(iso_year - 1, week, 1)
            yoy = Period(year_start, year_start + 7 * DAY)
        except ValueError:
            yoy = None
        return 'week', f'Tuần {week:02}/{iso_year}', dict(
            current=Period(start, stop), prev=Period(start - 7 * DAY, start), yoy=yoy)
    if start.day != 1:
        raise ValueError('INVALID_REPORT_PERIOD')
    for kind, count, label in (
        ('year', 12, f'Năm {start.year}'),
        ('quarter', 3, f'Quý {(start.month - 1) // 3 + 1}/{start.year}'),
        ('month', 1, f'Tháng {start.month}/{start.year}'),
    ):
        if (period.kind in (None, kind) and (start.month - 1) % count == 0
                and stop == shift_month(start, count)):
            year_start = shift_month(start, -12)
            return kind, label, dict(current=Period(start, stop),
                prev=Period(shift_month(start, -count), start),
                yoy=Period(year_start, shift_month(year_start, count)))
    raise ValueError('INVALID_REPORT_PERIOD')


def comparable_windows(periods, lower, upper):
    """Use full calendar periods or equal leading day counts for a partial period."""
    current = periods['current']
    current_end = min(current.end, upper + DAY)
    if current.start < lower or current_end <= current.start:
        return {}
    partial = current_end < current.end
    for_key = {}
    for key, period in periods.items():
        if period is None:
            for_key[key] = None
            continue
        stop = period.start + (current_end - current.start) if partial else period.end
        query_end = stop if period.start >= lower and stop <= min(period.end, upper + DAY) else None
        for_key[key] = Window(start_date=period.start.isoformat(), end_date=period.end.isoformat(),
                              query_end_date=query_end.isoformat() if query_end else None)
    return for_key

