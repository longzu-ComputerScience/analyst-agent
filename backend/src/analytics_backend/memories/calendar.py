"""Calendar facts derived from the committed analysis, without interpreting user text."""
from datetime import date, timedelta


def calendar_reference(analysis_state):
    period = (analysis_state or {}).get('time_range') or {}
    try:
        start = date.fromisoformat(period['start'])
        end = date.fromisoformat(period['end'])
        if end <= start:
            raise ValueError('Empty period')
        last = end - timedelta(days=1)
    except (KeyError, TypeError, ValueError, OverflowError):
        return {'status': 'missing_or_invalid_period'}
    quarter_month = ((start.month - 1) // 3) * 3 + 1
    if (start.year, (start.month - 1) // 3) != (last.year, (last.month - 1) // 3):
        return {'status': 'multiple_quarters'}
    quarter_start = date(start.year, quarter_month, 1)
    if quarter_month == 1 and start.year == 1:
        return {'status': 'previous_quarter_out_of_range'}
    previous_start = (date(start.year, quarter_month - 3, 1) if quarter_month > 1
                      else date(start.year - 1, 10, 1))
    return {'status': 'single_quarter',
            'previous_quarter': {'start': previous_start.isoformat(), 'end': quarter_start.isoformat()}}
