from datetime import date, timedelta

from analytics_backend.agents.business_report.policy import REGIONS
from analytics_backend.schemas.uc11 import BusinessEvent, ReportOptions


def options(case):
    return ReportOptions.model_validate({'period': case['period'], 'requested_scope': case['scope']})


def fixture_query(case, periods):
    scope = case['scope']
    event_map = {
        'EV002': ('2026-07-01', 'NAM', 'promotion', 'Chiến dịch khuyến mãi tháng 7'),
        'EV003': ('2026-08-01', 'BAC', 'logistics', 'Sự cố giao vận mùa mưa'),
    }
    events = [BusinessEvent(event_id=key, event_date=day, region_id=region, event_type=kind,
                            event_name=name, event_description='Nội dung <b>"trích dẫn"</b>')
              for key, (day, region, kind, name) in event_map.items()]

    def query(step, sql):
        if step == 'coverage':
            cutoff = periods['current'].start + timedelta(days=case.get('days', 7))
            return [{'first_date': '2024-01-01', 'last_date': cutoff.isoformat()}]
        label = step.removeprefix('kpi.')
        if label not in periods:
            raise AssertionError(step)
        if scope != 'all' and {'north': 'BAC', 'south': 'NAM'}[scope] not in sql:
            raise AssertionError('Missing fixture scope')
        start = periods[label].start
        amount = {'current': 100, 'prev': 50, 'yoy': 40}[label]
        return [{'bucket': (start + timedelta(days=i)).isoformat(),
                 'gmv': amount, 'net_gmv': amount * 0.9, 'orders': 2, 'cancelled': 1}
                for i in range(case.get('days', 7))]

    def retrieve(question, window, requested):
        assert requested == scope
        return [event for event in events if window.start_date <= event.event_date < window.query_end_date
                and (scope == 'all' or event.region_id == REGIONS[scope])]

    return query, retrieve

