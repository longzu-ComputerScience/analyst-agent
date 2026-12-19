"""Automatic bounded JSONL projection of the authoritative PostgreSQL run trace."""
from datetime import datetime, timezone
import json
import logging
from pathlib import Path
from tempfile import NamedTemporaryFile

from .config import ROOT
from .observability import ACTIONS, EVENTS, ROLES, STATUSES, audit_span, clean_span, detail, known_stage, opaque_id
from analytics_db_tools.output_safety import scan_output


def export_event(event):
    stage = event.get('stage')
    source = event.get('source')
    if source == 'run_event' and stage in EVENTS:
        safe = {'stage': stage}
        if event.get('node'):
            safe['node'] = known_stage(event['node'])
        if event.get('status') in STATUSES:
            safe['status'] = event['status']
    elif source == 'audit' and stage in ACTIONS:
        safe = audit_span({'action': stage, 'actor_id': event.get('actor_id'),
                           'payload_safe': {**event, 'runtime_ms': event.get('duration_ms'),
                                            'sql_hash': event.get('sql_fingerprint'),
                                            'estimate': {'total_cost': event.get('total_cost'),
                                                         'estimated_rows': event.get('estimated_rows')}}})
    elif source == 'audit':
        safe = clean_span(event)
    else:
        return None
    return {'source': source, 'timestamp': event.get('timestamp'), **safe}


def write_trace_jsonl(view, root, role=None):
    """Atomically replace one run snapshot; never export session titles or actor names."""
    rid = opaque_id(view['id'])
    if rid is None:
        raise ValueError('Invalid run ID')
    root = Path(root)
    root.mkdir(parents=True, exist_ok=True)
    target = root / f'{rid}.jsonl'
    header = {key: view.get(key) for key in (
        'mode', 'status', 'created_at', 'started_at', 'finished_at', 'latency_ms',
        'calls', 'observed_calls', 'tokens', 'estimated_cost_vnd', 'truncated',
    )}
    header.update(type='run', run_id=rid, actor_id=opaque_id(view.get('actor_id')),
                  role=role if role in ROLES else None,
                  exported_at=datetime.now(timezone.utc), trace_format_version=1)
    temporary = None
    try:
        with NamedTemporaryFile(mode='w', encoding='utf-8', newline='\n', dir=root,
                                prefix=f'.{rid}-', suffix='.tmp', delete=False) as stream:
            temporary = Path(stream.name)
            events = (export_event(event) for event in view['timeline'])
            for record in (header, *({'type': 'event', 'run_id': rid, **event}
                                      for event in events if event is not None)):
                scan_output(record)
                stream.write(json.dumps(record, ensure_ascii=True, default=str, allow_nan=False) + '\n')
        temporary.replace(target)
        return target
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def export_run_trace(db, settings, run_id, role=None):
    """Refresh after each worker job (also after pauses/resume); DB remains authoritative."""
    if not settings.is_enabled('OBS_TRACE_JSONL_ENABLED', True):
        return None
    rid = opaque_id(run_id)
    if rid is None:
        return None
    try:
        with db.connect() as conn:
            view = detail(conn, settings, rid)
        if view is not None:
            root = ROOT / Path(settings.get('OBS_TRACE_JSONL_DIR', '_local/artifacts/traces'))
            return write_trace_jsonl(view, root, role)
    except Exception:
        # A local disk or observability failure cannot change the business outcome.
        logging.getLogger('analytics.observability').warning('TRACE_EXPORT_FAILED')
    return None
