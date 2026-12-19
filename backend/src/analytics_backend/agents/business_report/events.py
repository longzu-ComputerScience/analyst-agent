from analytics_backend.agents.root_cause.sql_builder import lit
from analytics_backend.schemas.uc11 import BusinessEvent
from analytics_db_tools.contracts import ToolError
from analytics_db_tools.output_safety import CONTACT

from .kpis import scope_sql
from .policy import REGIONS


def event_rows_sql(window, scope):
    return ('SELECT e.event_id, e.event_date, e.region_id, e.event_type, e.event_name, e.event_description '
            f'FROM business_events e WHERE e.event_date >= {lit(window.start_date)} '
            f'AND e.event_date < {lit(window.query_end_date)}{scope_sql(scope, "e")} '
            'ORDER BY e.event_date, e.event_id')


def verified_events(rows, window, scope):
    valid = {}
    for row in rows:
        values = dict(row)
        for key in ('event_name', 'event_description'):
            values[key] = CONTACT.sub('[đã ẩn liên hệ]', values.get(key) or '')
        event = BusinessEvent.model_validate(values)
        if not (window.start_date <= event.event_date < window.query_end_date
                and (scope == 'all' or event.region_id == REGIONS[scope])):
            raise ToolError('REPORT_EVENT_SCOPE_MISMATCH')
        valid[event.event_id] = event
    return valid


def retrieve_events(semantic, question, window, scope, canonical):
    if not canonical:
        return []
    release = semantic.retrieve(question, source_type='event', strategy='hybrid',
        event_filter=(window.start_date, window.query_end_date, REGIONS.get(scope)),
        top_k=5)
    if not release.knowledge_version:
        raise ToolError('REPORT_EVENT_INDEX_UNAVAILABLE')
    indexed = semantic.indexed_events(release.knowledge_version,
        window.start_date, window.query_end_date, REGIONS.get(scope))
    if any((event.event_id, event.event_date, event.region_id) not in indexed for event in canonical.values()):
        raise ToolError('REPORT_EVENT_INDEX_INCOMPLETE')
    hits = []
    for chunk in release.chunks:
        metadata = chunk['metadata']
        event = canonical.get(metadata.get('event_id'))
        if (event and metadata.get('event_date') == event.event_date
                and metadata.get('region_id') == event.region_id and event not in hits):
            hits.append(event)
    return hits


def event_record(row):
    event_id = row['event_id']
    # Index safe, searchable content. Reports read presentation values from the canonical row.
    name = CONTACT.sub('[đã ẩn liên hệ]', row['event_name'])
    description = CONTACT.sub('[đã ẩn liên hệ]', row.get('event_description') or '')
    return {
        'doc_type': 'event', 'source_ref': f'business_event:{event_id}',
        'citation_ref': f'business_events.{event_id}', 'title': name,
        'content': f'{name}\n{description}'.strip(),
        'metadata': {'event_id': event_id, 'event_date': str(row['event_date']),
                     'region_id': row.get('region_id') or None, 'event_type': row['event_type'],
                     'sensitivity': 'internal'},
    }

