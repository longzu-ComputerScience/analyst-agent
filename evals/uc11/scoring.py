from analytics_backend.agents.business_report.policy import REGIONS
from analytics_backend.schemas.uc11 import BusinessReport

FIELDS = ('value', 'prev', 'yoy', 'delta_pct')


def recall_at_5(retrieved, gold):
    return len(set(retrieved[:5]).intersection(gold)) / len(gold) if gold else None


def score_report(result, replayed, case):
    report = BusinessReport.model_validate(result)
    actual = {kpi.name: [getattr(kpi, field) for field in FIELDS] for kpi in report.kpis}
    event_ids = {ref for highlight in report.highlights for ref in highlight.event_refs}
    source_ids = {event.event_id for event in report.events}
    current = report.windows['current']
    witnesses = bool(current and current.query_end_date) and all(
        current.start_date <= event.event_date < current.query_end_date
        and (report.scope == 'all' or event.region_id == REGIONS[report.scope]) for event in report.events)
    expected_period = case['period']
    return {
        'schema': True,
        'gold': actual == case['gold'],
        'replay': actual == replayed,
        'scope': report.scope == report.requested_scope == case['scope'],
        'period': report.period_start == expected_period['start_date'] and report.period_end == expected_period['end_date'],
        'events': witnesses and event_ids == source_ids == set(case['events']),
        'no_event_note': bool(event_ids) or 'chưa rõ nguyên nhân' in report.summary.casefold(),
    }

