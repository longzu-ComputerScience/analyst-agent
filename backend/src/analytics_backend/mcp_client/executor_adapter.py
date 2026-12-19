"""Executor adapter: ExecuteSQLTool's interface, served over MCP (UC-09 Phase 3).

The validated query never crosses the boundary. Only its SQL text does, because
its signature is bound to a per-process key the server cannot verify. The server
validates again and signs its own copy before running, which is what keeps a
client from replaying or forging an execution.

Cost approval does cross, as the run id of a human decision: run_query checks the
approvals table for an approved row covering this exact SQL, so one human
approval is honoured instead of the user being asked again in the server process.
"""
import json
import re

from analytics_db_tools.contracts import ExecutionResult, ToolError, ValidatedQuery
from analytics_db_tools.output_safety import safe_trace

from .session import SyncSession  # noqa: F401  (documented dependency direction)


def _body(result):
    """Decode a tool result into a dict, or None when it is not JSON."""
    text = result.content[0].text if result.content else ''
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        return None


def _error_code(result):
    """Published code for an isError result, or QUERY_ERROR if unreadable."""
    body = _body(result)
    return (body or {}).get('error_code', 'QUERY_ERROR')


class McpExecutorTool:
    """Same run()/explain()/cancel() contract as ExecuteSQLTool, over MCP."""

    def __init__(self, session, run_id=None):
        self.session = session
        self._run_id = run_id
        self._request_id = None

    def explain(self, validated_query, request_id):
        result = self._call('explain_query', {'sql': self._sql(validated_query, request_id)})
        if getattr(result, 'isError', False):
            raise ToolError(_error_code(result))
        body = _body(result) or {}
        plan = re.fullmatch(r'max_scan_rows=(\d+) max_join_rows=(\d+) cartesian_join=(true|false)',
                            body.get('plan_summary') or '')
        if not plan or not body.get('valid') or body.get('total_cost') is None or body.get('estimated_rows') is None:
            raise ToolError('EXPLAIN_FAILED')
        return {'total_cost': body['total_cost'], 'estimated_rows': body['estimated_rows'],
                'max_scan_rows': int(plan[1]), 'max_join_rows': int(plan[2]),
                'has_cartesian_join': plan[3] == 'true'}

    def run_review_probe(self, validated_query, request_id, masked_columns=None):
        return self.run(validated_query, request_id, masked_columns=masked_columns, review_probe=True)

    def run(self, validated_query, request_id, masked_columns=None, authorization=None, *, review_probe=False):
        if not isinstance(validated_query, ValidatedQuery) or not validated_query.verify(request_id):
            return ExecutionResult(error_code='PERMISSION_DENIED')
        self._request_id = request_id
        arguments = {'sql': validated_query.source_sql or validated_query.sql, 'max_rows': validated_query.max_rows}
        if review_probe:
            if authorization is not None or validated_query.max_rows != 1:
                return ExecutionResult(error_code='PERMISSION_DENIED')
            arguments['review_probe'] = True
        elif authorization is not None and self._run_id:
            # The server ignores anything it cannot match to a real approved row.
            arguments['approval'] = {'run_id': str(self._run_id)}
        result = self._call('run_query', arguments, **({'timeout': 4} if review_probe else {}))
        if getattr(result, 'isError', False):
            return ExecutionResult(error_code=_error_code(result))
        body = _body(result)
        if body is None:
            return ExecutionResult(error_code='QUERY_ERROR')
        # Contract 3.4 sends data=null on failure, while ExecutionResult models the
        # field as a list; normalise so a rejected call is not a validation error.
        if body.get('data') is None:
            body['data'] = []
        if body.get('success') and not set(masked_columns or ()).issubset(body.get('masked_columns') or ()):
            return ExecutionResult(error_code='PII_OUTPUT_BLOCKED')
        return ExecutionResult.model_validate(body)

    def cancel(self):
        """Cancellation is not carried over MCP.

        Interface section 12 relies on the server statement_timeout instead of a
        sixth tool. The call is traced so nobody believes a run stopped at once
        when the query will keep running until that timeout.
        """
        safe_trace(stage='cancel_not_supported', error_code='MCP_CANCEL_UNSUPPORTED',
                   request_id=self._request_id)

    def _call(self, name, arguments, **options):
        try:
            return self.session.call(name, arguments, **options)
        except ToolError:
            raise
        except Exception:
            # A dead child process must not surface a transport traceback.
            raise ToolError('DB_CONNECTION_ERROR') from None

    @staticmethod
    def _sql(validated_query, request_id):
        if not isinstance(validated_query, ValidatedQuery) or not validated_query.verify(request_id):
            raise ToolError('PERMISSION_DENIED')
        return validated_query.source_sql or validated_query.sql
