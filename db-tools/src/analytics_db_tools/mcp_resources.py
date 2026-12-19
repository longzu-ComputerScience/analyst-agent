"""MCP resources for the db-tools server (UC-09).

Two read-only resources, both gated by schema:read:

  dictionary://tables    data dictionary built from the PostgreSQL catalog
  metrics://definitions  metric definitions; empty until UC-02 supplies a source

Interface §4 fixes both URIs and shapes. The dictionary never reads business rows
to invent sample values, and metric definitions are never fabricated here.
"""
import json

from .contracts import ToolError
from .mcp_auth import require_scope
from .mcp_tools import table_sensitivity_tags
from .policy import load_policy
from .schema_tool import GetTableSchemaTool

DICTIONARY_URI = 'dictionary://tables'
METRICS_URI = 'metrics://definitions'
JSON_MIME = 'application/json'


def column_sensitivity(table, column, policy):
    """Sensitivity label for one column, using the same classification as describe_table."""
    key = f'{table}.{column}'
    for label, columns in (policy.get('classification') or {}).items():
        if key in columns:
            return label
    return None


class Resources:
    """Builds resource payloads. Nothing here opens a connection to business data."""

    def __init__(self, database, policy=None):
        self.policy = policy if policy is not None else load_policy()
        self.schema_tool = GetTableSchemaTool(database, policy=self.policy)

    def _schema(self):
        try:
            return self.schema_tool.run()
        except ToolError as exc:
            # Catalogue unavailable is a server fault, not a client one.
            raise ToolError('DB_CONNECTION_ERROR') from None

    def dictionary(self, principal):
        require_scope(principal, 'schema:read', self.policy)
        schema = self._schema()
        tables = []
        for table in sorted(schema.tables, key=lambda item: item.table_name):
            tables.append({
                'table_name': table.table_name,
                'comment': table.comment,
                'columns': [
                    {
                        'column_name': column.name,
                        'data_type': column.data_type,
                        'meaning': column.comment,
                        # The catalog build never samples rows; semantic values come later.
                        'sample_values': [],
                        'sensitivity': column_sensitivity(table.table_name, column.name, self.policy),
                    }
                    for column in table.columns
                ],
            })
        return {'source': 'catalog', 'tables': tables}

    def metrics(self, principal):
        require_scope(principal, 'schema:read', self.policy)
        # Empty until UC-02 provides the semantic layer. Returning [] is honest;
        # inventing KPI definitions would be worse than an empty list.
        return {'source': 'semantic_layer', 'metrics': []}


def as_json(payload):
    return json.dumps(payload, ensure_ascii=False)
