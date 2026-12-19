import json
from contextvars import ContextVar

trace_sink = ContextVar('analytics_trace_sink', default=None)
import logging
import re

CONTACT = re.compile(r'[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}|(?<![\w])(?:\+84[35789]|0[35789])(?:[ .-]?\d){8}(?![\w])')
UUID_TOKEN = re.compile(r'\b[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}\b')
SAFE_TRACE_FIELDS = {'request_id', 'run_id', 'stage', 'duration_ms', 'attempts', 'error_code',
                     'row_count', 'sql_fingerprint', 'role', 'policy_decision', 'policy_reason_code',
                     'execution_started', 'masked_columns', 'tables', 'output_repairs', 'tokens', 'model',
                     # UC-06 Reviewer: only controlled metadata, never raw SQL/rows.
                     'review_verdict', 'review_round', 'review_findings', 'review_categories', 'skill',
                     # UC-09 MCP server: caller and transport metadata only.
                     'tool', 'client_id', 'scope', 'transport'}


def scan_output(payload, allow_contacts=False):
    serialized = UUID_TOKEN.sub('[uuid]', json.dumps(payload, ensure_ascii=False, default=str))
    if not allow_contacts and CONTACT.search(serialized):
        raise ValueError('PII_OUTPUT_BLOCKED')
    return payload


def safe_trace(**event):
    # A strict event schema prevents raw SQL, results and exception strings entering the sink.
    clean = {k: v for k, v in event.items() if k in SAFE_TRACE_FIELDS}
    scan_output(clean)
    logging.getLogger('analytics.trace').info(json.dumps(clean, ensure_ascii=True, default=str))
    sink = trace_sink.get()
    if sink is not None:
        sink(clean)
    return clean
