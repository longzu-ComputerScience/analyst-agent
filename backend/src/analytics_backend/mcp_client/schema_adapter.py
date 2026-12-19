"""Schema adapter: GetTableSchemaTool's interface, served over MCP (UC-09 Phase 3).

The agent asks for the whole schema once per turn, sometimes twice (memory
context and intent parsing). Over MCP that is one list_tables plus one
describe_table per table, measured at about 1.8s for fifteen tables against 58ms
for a direct call. The assembled SchemaInfo is therefore cached per adapter
instance, which is per run, so a stale schema cannot outlive a run and no two
principals share an entry.

The first read inside each instance still makes every MCP call: the adapter
drives the server for real, it only avoids repeating that for a second read.
"""
import json
import time

from analytics_db_tools.contracts import SchemaInfo, TableInfo, ToolError

from .session import SyncSession  # noqa: F401  (documented dependency direction)

DEFAULT_TTL_SECONDS = 300.0


def _payload(result):
    """MCP returns TextContent; tool errors arrive as isError with a code body."""
    text = result.content[0].text if result.content else ''
    try:
        body = json.loads(text)
    except json.JSONDecodeError:
        raise ToolError('QUERY_ERROR') from None
    if getattr(result, 'isError', False):
        raise ToolError(body.get('error_code', 'QUERY_ERROR'))
    return body


class McpSchemaTool:
    """Same run() contract as GetTableSchemaTool, resolved through MCP."""

    def __init__(self, session, ttl_seconds=DEFAULT_TTL_SECONDS, clock=time.monotonic):
        self.session = session
        self.ttl_seconds = ttl_seconds
        self.clock = clock
        self._cached = None
        self._expires_at = 0.0

    def run(self, table_names=None, schema_name='public'):
        if schema_name != 'public':
            raise ToolError('SCHEMA_NOT_FOUND')
        full = self._schema()
        if table_names is None:
            return full
        wanted = list(dict.fromkeys(table_names))
        by_name = {table.table_name: table for table in full.tables}
        missing = [name for name in wanted if name not in by_name]
        if missing:
            raise ToolError('SCHEMA_NOT_FOUND')
        return SchemaInfo(schema_name=full.schema_name,
                          tables=[by_name[name] for name in wanted])

    def _schema(self):
        now = self.clock()
        if self._cached is not None and now < self._expires_at:
            return self._cached
        assembled = self._read_all()
        self._cached = assembled
        self._expires_at = now + self.ttl_seconds
        return assembled

    def _read_all(self):
        try:
            listing = _payload(self.session.call('list_tables', {}))
            tables = []
            for entry in listing['tables']:
                described = _payload(self.session.call('describe_table',
                                                       {'table_name': entry['table_name']}))
                tables.append(TableInfo.model_validate(described))
        except ToolError:
            raise
        except Exception:
            # A dead child process must not surface a transport traceback.
            raise ToolError('DB_CONNECTION_ERROR') from None
        if not tables:
            raise ToolError('SCHEMA_NOT_FOUND')
        return SchemaInfo(tables=tables)
