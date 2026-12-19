"""Approval lookup for MCP calls that carry a human decision (UC-09 ↔ UC-07).

UC-07's CostAuthorization is signed with a per-process HMAC key, so a server in
another process cannot verify it. The durable fact is the approvals row UC-07
already writes: a run, the sql hash that was refused, and the approved status.
This module reads that row, which means an approval issued by a human survives
the process boundary while a forged signature cannot appear without a real row.

Fail closed: any doubt (no row, wrong hash, rejected, already consumed) leaves
the caller to run its own cost gate.
"""
import hashlib
import json

import psycopg
from psycopg.types.json import Jsonb

APPROVAL_QUERY = """
    SELECT status FROM public.mcp_active_approvals
    WHERE run_id = %s AND sql_hash = %s AND requested_by = %s
      AND principal = %s AND policy_version = %s
"""


def sql_hash(sql):
    return hashlib.sha256(sql.encode('utf-8')).hexdigest()


class ApprovalLookup:
    """Read only the active decision for the worker session's own run."""

    def __init__(self, app_database, session_run_id, policy):
        self.database = app_database
        self.run_id = session_run_id
        self.policy_version = sql_hash(json.dumps(policy, sort_keys=True))

    def decision(self, run_id, query, principal):
        if not self.run_id or run_id != self.run_id or not principal.actor_id:
            return None
        try:
            with self.database.connect() as conn:
                row = conn.execute(APPROVAL_QUERY, (run_id, query.fingerprint, principal.actor_id,
                    Jsonb(principal.model_dump()), self.policy_version)).fetchone()
        except psycopg.Error:
            return None
        return row['status'] if row and row['status'] in ('approved', 'alternative') else None
