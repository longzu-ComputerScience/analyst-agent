"""MCP-facing error handling for the db-tools server (UC-09).

docs/design/UC09_MCP_INTERFACE.md §5 requires a closed error list, forbids
leaking connection details, and states that a failed call returns isError with
exactly one code. FastMCP wraps raised exceptions in its own message, so
handlers return a CallToolResult with isError instead of raising.
"""
import json
from functools import wraps

from mcp.types import CallToolResult, TextContent

from .contracts import ToolError
from .mcp_audit import AuditUnavailable
from .mcp_tools import public_error

PUBLISHED_CODES = frozenset({
    'SCOPE_DENIED', 'INVALID_PARAMS', 'NON_READ_ONLY', 'MULTI_STATEMENT',
    'DANGEROUS_FUNCTION', 'UNKNOWN_SCHEMA', 'UNKNOWN_TABLE', 'UNKNOWN_COLUMN',
    'SENSITIVE_COLUMN_BLOCKED', 'ROW_SCOPE_DENIED', 'ROW_LIMIT_REQUIRED',
    'SQL_PARSE_ERROR', 'QUERY_ERROR', 'QUERY_TIMEOUT', 'DB_CONNECTION_ERROR',
    'AUDIT_UNAVAILABLE', 'PERMISSION_DENIED', 'PII_OUTPUT_BLOCKED',
    # Raised by the UC-07 cost gate inside ExecuteSQLTool and ExplainQueryTool.
    'APPROVAL_REQUIRED', 'CARTESIAN_JOIN_BLOCKED', 'EXPLAIN_FAILED',
})


def public_code(code):
    """Map any internal code to the closed list; unknown codes become a generic failure."""
    mapped = public_error(code)
    return mapped if mapped in PUBLISHED_CODES else 'QUERY_ERROR'


def error_result(code):
    """isError result carrying one published code and nothing else."""
    return CallToolResult(
        content=[TextContent(type='text', text=json.dumps({'error_code': code}))],
        isError=True,
    )


def guarded(fn):
    """Run a handler and convert any failure into a single published code.

    Any exception other than ToolError is a bug or a dependency failure; it still
    must not surface connection strings, SQL or stack traces, so it is reported
    as QUERY_ERROR.

    wrapped preserves the signature, which FastMCP reads to build inputSchema.
    """
    @wraps(fn)
    def wrapper(*args, **kwargs):
        try:
            return fn(*args, **kwargs)
        except AuditUnavailable:
            # Fail closed: the call happened but was not recorded, so no data goes out.
            return error_result('AUDIT_UNAVAILABLE')
        except ToolError as exc:
            return error_result(public_code(exc.code))
        except Exception:
            return error_result('QUERY_ERROR')

    return wrapper
