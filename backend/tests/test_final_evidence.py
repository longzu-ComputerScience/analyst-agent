from datetime import datetime, timezone
import hashlib
import json
from uuid import uuid4
from unittest.mock import MagicMock

import pytest

from analytics_backend.config import Settings
from analytics_backend.observability import audit_span, clean_span
from analytics_backend.trace_export import export_run_trace, write_trace_jsonl
from evals.dashboard import _estimate_cost_vnd
from evals.uc08.reporting import DIFFICULTY, execution_breakdown, from_report


def test_jsonl_refresh_is_run_bound_and_allowlisted(tmp_path):
    rid, actor, approval = str(uuid4()), str(uuid4()), str(uuid4())
    stamp = datetime.now(timezone.utc)
    digest = hashlib.sha256(b"query").hexdigest()
    canary = "never-export-this"
    view = {
        'id': rid, 'actor_id': actor, 'actor_name': canary, 'session_title': canary,
        'mode': 'chat', 'status': 'waiting_approval', 'truncated': False,
        'timeline': [
            {'source': 'audit', 'timestamp': stamp, 'stage': 'generate_sql',
             'sql_fingerprint': digest, 'sql': canary, 'rows': [canary]},
            {'source': 'audit', 'timestamp': stamp, 'stage': 'query.estimated',
             'sql_fingerprint': digest, 'total_cost': 50000, 'estimated_rows': 200,
             'query_ref': str(uuid4()), 'params': [canary]},
            {'source': 'run_event', 'timestamp': stamp, 'stage': 'run.status',
             'status': 'waiting_approval', 'message_safe': canary},
        ],
    }
    path = write_trace_jsonl(view, tmp_path, 'marketing_analyst')
    assert path.name == rid + '.jsonl'
    assert canary not in path.read_text()
    lines = [json.loads(x) for x in path.read_text().splitlines()]
    assert lines[0]['type'] == 'run' and lines[0]['role'] == 'marketing_analyst'
    assert lines[0]['actor_id'] == actor
    assert {x['run_id'] for x in lines} == {rid}
    assert lines[1]['sql_fingerprint'] == digest
    assert lines[2]['total_cost'] == 50000 and lines[2]['estimated_rows'] == 200
    view['status'] = 'succeeded'
    view['timeline'].append({'source': 'audit', 'timestamp': stamp, 'stage': 'approval.decided',
                             'approval_id': approval, 'decision': 'approve', 'actor_id': actor})
    assert write_trace_jsonl(view, tmp_path, 'marketing_analyst') == path
    lines = [json.loads(x) for x in path.read_text().splitlines()]
    assert len(lines) == 5 and lines[0]['status'] == 'succeeded'
    assert lines[-1]['approval_id'] == approval and lines[-1]['decision'] == 'approve'
    assert list(tmp_path.glob('*.tmp')) == []
    with pytest.raises(ValueError):
        write_trace_jsonl({**view, 'id': '../escape'}, tmp_path)


def test_worker_export_is_best_effort_and_writes_when_enabled(tmp_path, monkeypatch):
    rid = str(uuid4())
    db = MagicMock()
    settings = Settings({'OBS_TRACE_JSONL_DIR': str(tmp_path)})
    monkeypatch.setattr('analytics_backend.trace_export.detail',
                        lambda *args: {'id': rid, 'status': 'succeeded', 'timeline': []})
    assert export_run_trace(db, settings, rid, 'data_admin').exists()
    assert export_run_trace(db, Settings({'OBS_TRACE_JSONL_ENABLED': 'false'}), rid) is None
    def fail(*args):
        raise RuntimeError('private provider text')
    monkeypatch.setattr('analytics_backend.trace_export.detail', fail)
    assert export_run_trace(db, settings, rid) is None


def test_audit_metadata_and_safe_fingerprint():
    digest = 'a' * 64
    span = audit_span({'action': 'query.estimated', 'payload_safe': {
        'sql_hash': digest, 'estimate': {'total_cost': 42, 'estimated_rows': 11, 'plan': 'private'},
        'sql': 'private SQL', 'query_ref': 'private ID'}})
    assert span == {'stage': 'query.estimated', 'sql_fingerprint': digest,
                    'total_cost': 42, 'estimated_rows': 11}
    assert clean_span({'stage': 'generate_sql', 'sql_fingerprint': 'secret'}) == {'stage': 'generate_sql'}
    assert clean_span({'stage': 'mcp.tool_call', 'tool': 'sample_rows'})['tool'] == 'sample_rows'


def test_cost_rejects_truncated_unmeasured_inconsistent_and_invalid_tariffs():
    settings = Settings({'OBS_INPUT_VND_PER_MILLION': '1000000', 'OBS_OUTPUT_VND_PER_MILLION': '2000000'})
    call = {'stage': 'llm.call', 'tokens': {'input_tokens': 10, 'output_tokens': 2, 'total_tokens': 12}}
    raw = {'trace': [call], 'tokens': 12}
    assert _estimate_cost_vnd(raw, settings) == 14
    assert _estimate_cost_vnd({**raw, 'trace_truncated': True}, settings) is None
    assert _estimate_cost_vnd({**raw, 'trace': [call, {'stage': 'llm.call'}]}, settings) is None
    assert _estimate_cost_vnd({**raw, 'tokens': 14}, settings) is None
    assert _estimate_cost_vnd(raw, Settings({'OBS_INPUT_VND_PER_MILLION': 'NaN', 'OBS_OUTPUT_VND_PER_MILLION': '2'})) is None
    assert _estimate_cost_vnd({'trace': [{'stage': 'llm.call', 'tokens': {
        'input_tokens': 10, 'output_tokens': 2, 'total_tokens': 99}}]}, settings) is None


def test_uc08_difficulty_preserves_unknown_ex_and_policy_cases(tmp_path):
    records = [{'id': key, 'expected': 'allow', 'ex_passed': True} for key in DIFFICULTY]
    records.append({'id': 'D01', 'expected': 'deny', 'ex_passed': None})
    assert execution_breakdown(records) == {
        'easy': {'expected': 3, 'verified': 3, 'passed': 3, 'ex': 1.0},
        'medium': {'expected': 3, 'verified': 3, 'passed': 3, 'ex': 1.0},
        'hard': {'expected': 2, 'verified': 2, 'passed': 2, 'ex': 1.0}}
    for r in records:
        r['ex_passed'] = None
    assert all(v['ex'] is None and v['verified'] == 0 for v in execution_breakdown(records).values())
    with pytest.raises(ValueError):
        execution_breakdown(records + [records[0]])
    path = tmp_path / 'report.json'
    path.write_text(json.dumps({'cases': records, 'mode': 'offline'}))
    derived = from_report(path)
    assert derived['source_sha256'] == hashlib.sha256(path.read_bytes()).hexdigest()
    assert len(derived['cases']) == 8
