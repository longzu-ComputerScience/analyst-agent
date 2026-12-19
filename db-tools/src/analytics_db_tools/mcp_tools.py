"""MCP tool handlers for the db-tools server (UC-09).

Handlers stay thin: check scope, delegate to the existing tool layer, and map
internal error codes onto the closed list in docs/design/UC09_MCP_INTERFACE.md.
No SQL validation logic is duplicated here.
"""
from collections.abc import Mapping
from uuid import uuid4

from .contracts import CostAuthorization, ToolError
from .executor_tool import ExecuteSQLTool
from .explain_tool import ExplainQueryTool
from .mcp_auth import mcp_config, require_scope, scope_for_tool
from .policy import load_policy
from .schema_tool import BUSINESS_TABLES, GetTableSchemaTool
from .validator_tool import ValidateSQLTool

# Internal tool codes that mean something else to an MCP client.
ERROR_MAP = {
    'SCHEMA_NOT_FOUND': 'UNKNOWN_TABLE',
    'NO_VISIBLE_TABLES': 'UNKNOWN_TABLE',
}

# Interface §3.5: the row count is fixed, not a parameter.
SAMPLE_LIMIT = 5


def public_error(code):
    """Translate an internal code to the published contract (closed list)."""
    return ERROR_MAP.get(code, code)


def table_sensitivity_tags(table, policy):
    """Sensitivity labels present on a table, from policy classification."""
    prefix = f'{table.table_name}.'
    return sorted({
        label for label, columns in (policy.get('classification') or {}).items()
        if any(column.startswith(prefix) for column in columns)
    })


class SchemaTools:
    """list_tables and describe_table over the existing GetTableSchemaTool."""
    def __init__(self, database, policy=None):
        self.policy = policy
        self.schema_tool = GetTableSchemaTool(database, policy=self.policy)

    def _config(self):
        return mcp_config(self.schema_tool.policy)

    def _policy(self):
        return self.schema_tool.policy

    def list_tables(self, principal) -> dict:
        scope = scope_for_tool('list_tables', self._policy())
        require_scope(principal, scope, self._policy())
        try:
            schema = self.schema_tool.run()
        except ToolError as exc:
            raise ToolError(public_error(exc.code)) from None
        tables = [
            {
                'table_name': table.table_name,
                'comment': table.comment,
                'column_count': len(table.columns),
                'sensitivity_tags': table_sensitivity_tags(table, self._policy()),
            }
            for table in sorted(schema.tables, key=lambda item: item.table_name)
        ]
        return {'tables': tables}

    def describe_table(self, principal, table_name) -> dict:
        scope = scope_for_tool('describe_table', self._policy())
        require_scope(principal, scope, self._policy())
        if not isinstance(table_name, str) or not table_name:
            raise ToolError('INVALID_PARAMS')
        if table_name not in BUSINESS_TABLES:
            raise ToolError('UNKNOWN_TABLE')
        try:
            schema = self.schema_tool.run(table_names=[table_name])
        except ToolError as exc:
            raise ToolError(public_error(exc.code)) from None
        if not schema.tables:
            raise ToolError('UNKNOWN_TABLE')
        return _table_payload(schema.tables[0])


def _table_payload(table) -> dict:
    def column_payload(column):
        data = column.model_dump()
        return data

    def fk_payload(fk):
        return fk.model_dump() if isinstance(fk, Mapping) is False else dict(fk)

    return {
        'table_name': table.table_name,
        'comment': table.comment,
        'columns': [column_payload(column) for column in table.columns],
        'primary_key': list(table.primary_key or []),
        'foreign_keys': [fk_payload(fk) for fk in table.foreign_keys],
        # Public dimension values only; schema_tool already restricts this to
        # channels and regions with no sensitive column, so passing it through
        # grants nothing a schema:read caller did not already send to the prompt.
        'value_catalog': [dict(entry) for entry in table.value_catalog],
        'value_catalog_complete': table.value_catalog_complete,
    }


class QueryTools:
    """run_query and explain_query over ValidateSQLTool, ExecuteSQLTool and UC-07's explain tool."""

    def __init__(self, database, executor=None, validator=None, policy=None, request_id_factory=None,
                 approvals=None):
        self.database = database
        self.policy = policy if policy is not None else load_policy()
        self.schema_tool = GetTableSchemaTool(database, policy=self.policy)
        self.validator = validator if validator is not None else ValidateSQLTool(self.policy)
        self.executor = executor if executor is not None else ExecuteSQLTool(database)
        # ApprovalLookup answers "has a human approved this exact SQL for this run".
        # Without it the cost gate always applies, which is the safe default.
        self.approvals = approvals
        self._request_id = request_id_factory or (lambda: str(uuid4()))

    def _policy(self):
        return self.policy

    def _validate(self, principal, sql, max_rows):
        """Load the schema, then validate. Returns (validation, request_id)."""
        if not isinstance(sql, str) or not sql.strip():
            raise ToolError('INVALID_PARAMS')
        request_id = self._request_id()
        try:
            schema = self.schema_tool.run()
        except ToolError as exc:
            raise ToolError(public_error(exc.code)) from None
        return self.validator.run(sql, schema, principal, request_id, max_rows=max_rows), request_id

    def run_query(self, principal, sql, max_rows=1000, approval=None, *, review_probe=False) -> dict:
        scope = scope_for_tool('run_query', self._policy())
        require_scope(principal, scope, self._policy())
        if isinstance(max_rows, bool) or not isinstance(max_rows, int) or not 1 <= max_rows <= 1000:
            # Reject rather than clamp: a silently lowered cap looks like a short result.
            raise ToolError('INVALID_PARAMS')
        if review_probe and (max_rows != 1 or approval is not None):
            raise ToolError('INVALID_PARAMS')
        validation, request_id = self._validate(principal, sql, max_rows)
        if not validation.is_valid:
            raise ToolError(validation.errors[0].code if validation.errors else 'SQL_PARSE_ERROR')
        if review_probe:
            result = self.executor.run_review_probe(validation.validated_query, request_id,
                                                    masked_columns=validation.masked_columns)
        else:
            authorization = self._authorization(principal, validation.validated_query, approval)
            result = self.executor.run(validation.validated_query, request_id,
                                       masked_columns=validation.masked_columns,
                                       authorization=authorization)
        # The executor returns ExecutionResult for both gate rejections and failures;
        # contract section 3.4 keeps those in the body with data=null rather than raising.
        return {
            'success': result.success,
            'data': result.data if result.success else None,
            'columns': result.columns,
            'row_count': result.row_count,
            'execution_time_ms': result.execution_time_ms,
            'truncated': result.truncated,
            'masked_columns': result.masked_columns,
            'error_code': result.error_code,
            'error_message': result.error_code if result.error_code else None,
        }

    def _authorization(self, principal, query, approval):
        """Cost authorization for this call, or None to let the gate decide.

        An approval only counts when the approvals table holds an approved row for
        this run and this exact SQL, and that row belongs to the caller. Anything
        else falls through to the cost gate, so a missing row and a forged
        argument behave the same: the gate runs.
        """
        if not approval or self.approvals is None:
            return None
        if not isinstance(approval, dict):
            return None
        run_id = approval.get('run_id')
        decision = self.approvals.decision(run_id, query, principal)
        if decision is None:
            return None
        return CostAuthorization.issue(query, preview=decision == 'alternative')

    def sample_rows(self, principal, table_name, columns=None) -> dict:
        """Up to SAMPLE_LIMIT rows from one allowlisted table.

        The statement is built here from identifiers validated against the catalog,
        never by interpolating the client string. It still runs through the
        validator, so a regional_manager gets the row filter on this table too.
        """
        scope = scope_for_tool('sample_rows', self._policy())
        require_scope(principal, scope, self._policy())
        if not isinstance(table_name, str) or table_name not in BUSINESS_TABLES:
            raise ToolError('UNKNOWN_TABLE')
        if columns is not None and (not isinstance(columns, list) or not columns
                                    or len(columns) > 50
                                    or any(not isinstance(name, str) or not name for name in columns)):
            raise ToolError('INVALID_PARAMS')

        try:
            schema = self.schema_tool.run(table_names=[table_name])
        except ToolError as exc:
            raise ToolError(public_error(exc.code)) from None
        if not schema.tables:
            raise ToolError('UNKNOWN_TABLE')
        table = schema.tables[0]
        available = [column.name for column in table.columns]

        if columns is None:
            selected = available
        else:
            unknown = [name for name in columns if name not in available]
            if unknown:
                raise ToolError('UNKNOWN_COLUMN')
            selected = columns

        if not selected:
            raise ToolError('INVALID_PARAMS')
        statement = f'SELECT {", ".join(selected)} FROM public.{table_name} LIMIT {SAMPLE_LIMIT}'
        validation, request_id = self._validate(principal, statement, SAMPLE_LIMIT)
        if not validation.is_valid:
            # A requested column with no field grant rejects the whole request.
            raise ToolError(validation.errors[0].code if validation.errors else 'SQL_PARSE_ERROR')
        result = self.executor.run(validation.validated_query, request_id,
                                   masked_columns=validation.masked_columns)
        return {
            'success': result.success,
            'data': result.data if result.success else None,
            'columns': result.columns,
            'row_count': result.row_count,
            'execution_time_ms': result.execution_time_ms,
            'truncated': False,
            'masked_columns': result.masked_columns,
            'error_code': result.error_code,
            'error_message': result.error_code if result.error_code else None,
        }

    def explain_query(self, principal, sql) -> dict:
        scope = scope_for_tool('explain_query', self._policy())
        require_scope(principal, scope, self._policy())
        validation, request_id = self._validate(principal, sql, 1000)
        if not validation.is_valid:
            raise ToolError(validation.errors[0].code if validation.errors else 'SQL_PARSE_ERROR')
        try:
            estimate = ExplainQueryTool(self.database).run(validation.validated_query, request_id)
        except ToolError as exc:
            raise ToolError(public_error(exc.code)) from None
        return {
            'valid': True,
            'estimated_rows': estimate['estimated_rows'],
            'total_cost': estimate['total_cost'],
            'plan_summary': (f"max_scan_rows={estimate['max_scan_rows']} "
                             f"max_join_rows={estimate['max_join_rows']} "
                             f"cartesian_join={str(estimate['has_cartesian_join']).lower()}"),
        }
