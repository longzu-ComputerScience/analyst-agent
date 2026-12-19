import json
import psycopg
from psycopg import sql
from .contracts import SchemaInfo, TableInfo, ColumnInfo, ForeignKeyInfo, ToolError
from .policy import load_policy

BUSINESS_TABLES = set('regions provinces channels categories customers sellers products orders order_items payments reviews promotions order_promotions employees business_events'.split())


class GetTableSchemaTool:
    def __init__(self, database, policy=None):
        self.database = database
        self.policy = policy if policy is not None else load_policy()

    def run(self, table_names=None, schema_name='public'):
        if schema_name != 'public':
            raise ToolError('SCHEMA_NOT_FOUND')
        try:
            with self.database.connect() as conn:
                rows = conn.execute('''SELECT c.relname AS table_name, a.attname AS name,
                    format_type(a.atttypid,a.atttypmod) AS data_type, t.typname AS postgres_type,
                    NOT a.attnotnull AS nullable, a.attnum AS ordinal_position,
                    pg_get_expr(d.adbin,d.adrelid) AS "default",
                    col_description(c.oid,a.attnum) AS comment, obj_description(c.oid,'pg_class') AS table_comment
                    FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace
                    JOIN pg_attribute a ON a.attrelid=c.oid JOIN pg_type t ON t.oid=a.atttypid
                    LEFT JOIN pg_attrdef d ON d.adrelid=c.oid AND d.adnum=a.attnum
                    WHERE n.nspname=%s AND c.relkind='r' AND a.attnum>0 AND NOT a.attisdropped
                    ORDER BY c.relname,a.attnum''', (schema_name,)).fetchall()
                tables = {}
                classes = {column: label for label, columns in self.policy['classification'].items() for column in columns}
                for row in rows:
                    name = row['table_name']
                    if name not in BUSINESS_TABLES or table_names is not None and name not in table_names:
                        continue
                    if name not in tables:
                        tables[name] = TableInfo(table_name=name, comment=row['table_comment'], columns=[])
                    tables[name].columns.append(ColumnInfo(**{k: v for k, v in row.items() if k not in ('table_name', 'table_comment')},
                                                          sensitivity=classes.get(f'{name}.{row["name"]}')))
                if table_names and set(table_names) - tables.keys():
                    raise ToolError('SCHEMA_NOT_FOUND')
                if not tables:
                    raise ToolError('NO_VISIBLE_TABLES')
                constraints = conn.execute('''SELECT c.conname, c.contype, t.relname AS table_name,
                    rn.nspname AS ref_schema, rt.relname AS ref_table,
                    array_agg(a.attname ORDER BY k.ord) AS columns,
                    array_agg(ra.attname ORDER BY k.ord) AS ref_columns
                    FROM pg_constraint c JOIN pg_class t ON t.oid=c.conrelid
                    JOIN pg_namespace n ON n.oid=t.relnamespace
                    CROSS JOIN LATERAL unnest(c.conkey) WITH ORDINALITY k(attnum,ord)
                    JOIN pg_attribute a ON a.attrelid=t.oid AND a.attnum=k.attnum
                    LEFT JOIN pg_class rt ON rt.oid=c.confrelid
                    LEFT JOIN pg_namespace rn ON rn.oid=rt.relnamespace
                    LEFT JOIN pg_attribute ra ON ra.attrelid=rt.oid AND ra.attnum=c.confkey[k.ord]
                    WHERE n.nspname=%s AND c.contype IN ('p','f')
                    GROUP BY c.conname,c.contype,t.relname,rn.nspname,rt.relname''', (schema_name,)).fetchall()
                for row in constraints:
                    table = tables.get(row['table_name'])
                    if table is None:
                        continue
                    if row['contype'] == 'p':
                        table.primary_key = row['columns']
                    else:
                        table.foreign_keys.append(ForeignKeyInfo(constraint_name=row['conname'], columns=row['columns'],
                            references_schema=row['ref_schema'], references_table=row['ref_table'], references_columns=row['ref_columns']))
                # Only public, non-personal dimension labels: never sample fact/PII tables.
                for name, fields in {'channels': ('channel_id', 'channel_name'),
                                     'regions': ('region_id', 'region_name')}.items():
                    table = tables.get(name)
                    if table is None or not set(fields) <= {c.name for c in table.columns}:
                        continue
                    if any(c.sensitivity for c in table.columns if c.name in fields):
                        continue
                    values = conn.execute(sql.SQL('SELECT {} FROM {} ORDER BY {} LIMIT 101').format(
                        sql.SQL(',').join(map(sql.Identifier, fields)), sql.Identifier(name),
                        sql.Identifier(fields[0]))).fetchall()
                    table.value_catalog_complete = len(values) <= 100
                    table.value_catalog = [{k: str(v) for k, v in row.items() if v is not None}
                                           for row in values[:100]]
                return SchemaInfo(tables=list(tables.values()))
        except psycopg.Error:
            raise ToolError('DB_CONNECTION_ERROR') from None


def format_schema_for_prompt(schema):
    return json.dumps(schema.model_dump(by_alias=True), ensure_ascii=False)
