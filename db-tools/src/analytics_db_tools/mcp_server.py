"""MCP server entry point for the db-tools database access layer (UC-09).

Published tools and resources are described in docs/design/UC09_MCP_INTERFACE.md.
Every call is audited when an audit sink is configured. stdout is
reserved for JSON-RPC; diagnostics go to stderr.
"""
import sys
from contextlib import contextmanager
from typing import Annotated
from uuid import UUID

from mcp.server.fastmcp import FastMCP
from pydantic import BaseModel, ConfigDict, Field
from jsonschema import Draft202012Validator, FormatChecker

from .contracts import ToolError
from .mcp_auth import Resolver
from .mcp_errors import error_result, guarded, public_code
from .mcp_audit import AuditUnavailable
from .schema_tool import BUSINESS_TABLES
from .mcp_resources import DICTIONARY_URI, JSON_MIME, METRICS_URI, Resources, as_json
from .mcp_tools import QueryTools, SchemaTools

SERVER_NAME = 'db-tools'


class ApprovalReference(BaseModel):
    model_config = ConfigDict(extra='forbid')
    run_id: UUID


@contextmanager
def _audited(audit, tool, principal, sql=None):
    """No-op when audit is not configured, so metadata-only tests stay simple."""
    if audit is None:
        yield {}
        return
    with audit.record(tool, principal=principal, sql=sql) as entry:
        yield entry


def _resource_body(builder, resolve, name, audit):
    try:
        principal = resolve(name)
        with _audited(audit, name, principal):
            return builder(principal)
    except AuditUnavailable:
        return {'error_code': 'AUDIT_UNAVAILABLE'}
    except ToolError as exc:
        return {'error_code': public_code(exc.code)}
    except Exception:
        return {'error_code': 'QUERY_ERROR'}


def create_server(schema_tools: SchemaTools, principal_resolver: Resolver,
                  query_tools: QueryTools | None = None, audit=None,
                  resources: Resources | None = None) -> FastMCP:
    """Build the server without choosing a transport.

    Dependencies are injected rather than created here so tests can drive the
    server with a fake tool layer and a fixed principal, no database and no
    transport. principal_resolver takes no arguments, so a client can never
    supply the identity it is checked against.

    query_tools is optional so metadata-only tests need no SQL executor; when it
    is omitted, run_query and explain_query are not registered at all.
    audit is optional for the same reason; production wiring always passes one.
    """
    def resolve(tool):
        try:
            return principal_resolver()
        except Exception as exc:
            with _audited(audit, tool, None):
                raise ToolError(public_code(getattr(exc, 'code', 'SCOPE_DENIED'))) from None

    class DatabaseServer(FastMCP):
        async def list_tools(self):
            tools = await super().list_tools()
            for tool in tools:
                tool.inputSchema['additionalProperties'] = False
            return tools

        async def call_tool(self, name, arguments):
            schemas = {tool.name: tool.inputSchema for tool in await self.list_tools()}
            schema = schemas.get(name)
            if schema and Draft202012Validator(schema, format_checker=FormatChecker()).is_valid(arguments):
                return await super().call_tool(name, arguments)
            label = name if schema else 'unknown_tool'
            try:
                principal = resolve(label)
                with _audited(audit, label, principal):
                    raise ToolError('INVALID_PARAMS')
            except ToolError as exc:
                return error_result(public_code(exc.code))
            except AuditUnavailable:
                return error_result('AUDIT_UNAVAILABLE')

    server = DatabaseServer(SERVER_NAME)

    @server.tool()
    @guarded
    def list_tables():
        """List the business tables this caller may see."""
        principal = resolve('list_tables')
        with _audited(audit, 'list_tables', principal) as entry:
            body = schema_tools.list_tables(principal)
            entry['row_count'] = len(body['tables'])
            return body

    @server.tool()
    @guarded
    def describe_table(table_name: str):
        """Describe one business table: columns, keys, sensitivity tags."""
        principal = resolve('describe_table')
        with _audited(audit, 'describe_table', principal) as entry:
            if table_name in BUSINESS_TABLES:
                entry['table_name'] = table_name
            body = schema_tools.describe_table(principal, table_name)
            entry['row_count'] = len(body.get('value_catalog', []))
            return body

    if query_tools is not None:
        @server.tool()
        @guarded
        def run_query(sql: Annotated[str, Field(min_length=1, max_length=20000)],
                      max_rows: Annotated[int, Field(ge=1, le=1000)] = 1000,
                      approval: Annotated[ApprovalReference | None, Field(
                          description='Human decision from a previous APPROVAL_REQUIRED: '
                                      '{"run_id": uuid}. Verified against the approvals table.')] = None,
                      review_probe: Annotated[bool, Field(
                          description='Use the stricter budget for a review check with max_rows=1 and no approval.')] = False):
            """Validate and run one read-only SQL statement. Returns rows or a published error code."""
            principal = resolve('run_query')
            with _audited(audit, 'run_query', principal, sql=sql) as entry:
                entry['max_rows'] = max_rows
                options = {'review_probe': True} if review_probe else {}
                body = query_tools.run_query(principal, sql, max_rows,
                    approval=approval.model_dump(mode='json') if approval else None, **options)
                entry['row_count'] = body['row_count']
                entry['truncated'] = body['truncated']
                entry['masked_columns'] = body['masked_columns']
                entry['error_code'] = body['error_code']
                return body

        @server.tool()
        @guarded
        def explain_query(sql: Annotated[str, Field(min_length=1, max_length=20000)]):
            """Estimate cost for one read-only statement without running it."""
            principal = resolve('explain_query')
            with _audited(audit, 'explain_query', principal, sql=sql) as entry:
                body = query_tools.explain_query(principal, sql)
                entry['row_count'] = body['estimated_rows']
                return body

        @server.tool()
        @guarded
        def sample_rows(table_name: Annotated[str, Field(min_length=1, max_length=63)],
                        columns: Annotated[list[str] | None, Field(max_length=50)] = None):
            """Return up to five sample rows from one table. The count is fixed by the contract."""
            principal = resolve('sample_rows')
            with _audited(audit, 'sample_rows', principal) as entry:
                if table_name in BUSINESS_TABLES:
                    entry['table_name'] = table_name
                body = query_tools.sample_rows(principal, table_name, columns)
                entry['row_count'] = body['row_count']
                entry['masked_columns'] = body['masked_columns']
                entry['error_code'] = body['error_code']
                return body

    if resources is not None:
        @server.resource(DICTIONARY_URI, name='data_dictionary', mime_type=JSON_MIME,
                         description='Business table and column dictionary from the catalog.')
        def dictionary() -> str:
            return as_json(_resource_body(resources.dictionary, resolve, DICTIONARY_URI, audit))

        @server.resource(METRICS_URI, name='metric_definitions', mime_type=JSON_MIME,
                         description='Metric definitions. Empty until UC-02 supplies a semantic source.')
        def metrics() -> str:
            return as_json(_resource_body(resources.metrics, resolve, METRICS_URI, audit))

    return server


def build_default_server():
    """Production wiring: two DB roles and two connection kinds.

    analytics_app is read with a read-only connection for identity lookup and
    written with a non-read-only one for audit; ReadOnlyDatabase would make every
    audit INSERT fail. See database/write.py.
    """
    from .database.connection import ReadOnlyDatabase
    from .database.write import WriteDatabase
    from .executor_tool import ExecuteSQLTool
    from .mcp_approval import ApprovalLookup
    from .mcp_audit import McpAudit
    from .mcp_auth import make_resolver
    from .mcp_config import McpSettings
    from .policy import load_policy

    settings = McpSettings.read()
    policy = load_policy()
    app_read = ReadOnlyDatabase(**settings.app_kwargs())
    app_write = WriteDatabase(**settings.app_kwargs())
    business = ReadOnlyDatabase(**settings.business_kwargs())
    executor = ExecuteSQLTool(business, cost_settings=settings.values)
    approvals = ApprovalLookup(app_read, settings.get('MCP_RUN_ID'), policy)
    return create_server(
        SchemaTools(business, policy=policy),
        make_resolver(app_read, settings.demo_user_id),
        QueryTools(business, executor=executor, policy=policy, approvals=approvals),
        McpAudit(app_write, settings.demo_user_id),
        Resources(business, policy=policy),
    )


def main() -> None:
    print(f'{SERVER_NAME}: starting MCP server', file=sys.stderr)
    build_default_server().run()


if __name__ == '__main__':
    main()
