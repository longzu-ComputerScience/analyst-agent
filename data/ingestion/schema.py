from dataclasses import dataclass, field
from pathlib import Path
import hashlib

from pglast import ast, parse_sql
from pglast.stream import RawStream
from psycopg import sql

from .common import ROOT, IngestionError, digest, emit


@dataclass
class Column:
    name: str
    kind: str
    modifiers: tuple
    required: bool


@dataclass
class Table:
    name: str
    columns: list = field(default_factory=list)
    dependencies: set = field(default_factory=set)
    foreign_keys: list = field(default_factory=list)
    constraints: dict = field(default_factory=dict)


@dataclass
class Plan:
    database: str
    path: Path
    sha256: str
    ddl: list
    indexes: list
    tables: dict
    enforced_indexes: list


def parse_plan(database, path=None):
    include_migrations = path is None and database == 'analytics_app'
    path = Path(path or ROOT / 'data/sql' / f'{database}.sql')
    source = path.read_text(encoding='utf-8-sig')
    sha256 = digest(path)
    if include_migrations:
        for migration in sorted((ROOT / 'data/ingestion/migrations').glob('*.sql')):
            # UC-09 privilege grants target an existing DB and are applied separately
            # by app_migrator (or PostgreSQL bootstrap), not by the schema loader.
            if migration.name in {'002_mcp_app_access.sql', '003_mcp_app_access_approvals.sql',
                                  '004_mcp_active_approvals.sql'}:
                continue
            extra = migration.read_text(encoding='utf-8-sig')
            source += '\n' + extra
            sha256 = hashlib.sha256((sha256 + digest(migration)).encode()).hexdigest()
    ddl, indexes, tables, enforced_indexes = [], [], {}, []
    createdb = 0
    for raw in parse_sql(source):
        node = raw.stmt
        if isinstance(node, ast.CreatedbStmt):
            if node.dbname != database or createdb:
                raise IngestionError('Unexpected or repeated CREATE DATABASE statement')
            createdb += 1
            continue
        if isinstance(node, ast.TransactionStmt):
            if node.kind.name not in ('TRANS_STMT_BEGIN', 'TRANS_STMT_COMMIT'):
                raise IngestionError('Unexpected transaction statement in handed-off SQL')
            continue
        if not isinstance(node, (ast.CreateStmt, ast.IndexStmt, ast.CommentStmt, ast.AlterTableStmt)):
            raise IngestionError(f'Unsupported SQL statement: {type(node).__name__}')
        relation = getattr(node, 'relation', None)
        if relation and (relation.schemaname not in (None, 'public') or relation.catalogname):
            raise IngestionError('Only public-schema objects are supported')
        if isinstance(node, ast.IndexStmt):
            # Preserve unique indexes (including partial uniqueness) during COPY.
            if node.unique:
                ddl.append(RawStream()(node))
                enforced_indexes.append((node.idxname, RawStream()(node)))
            else:
                indexes.append((node.idxname, RawStream()(node)))
            continue
        if isinstance(node, ast.CreateStmt):
            table = Table(node.relation.relname)
            if table.name in tables:
                raise IngestionError('Repeated CREATE TABLE')
            for col in node.tableElts or ():
                if not isinstance(col, ast.ColumnDef):
                    continue
                constraints = col.constraints or ()
                required = any(c.contype.name in ('CONSTR_NOTNULL', 'CONSTR_PRIMARY') for c in constraints)
                modifiers = tuple(m.val.ival for m in (col.typeName.typmods or ()))
                table.columns.append(Column(col.colname, col.typeName.names[-1].sval, modifiers, required))
                for c in constraints:
                    if c.contype.name == 'CONSTR_FOREIGN':
                        parent = c.pktable.relname
                        table.dependencies.add(parent)
                        table.foreign_keys.append((col.colname, parent, c.pk_attrs[0].sval))
            tables[table.name] = table
            for element in node.tableElts or ():
                constraints = element.constraints or () if isinstance(element, ast.ColumnDef) else (element,)
                for constraint in constraints:
                    key = {'CONSTR_PRIMARY': 'p', 'CONSTR_UNIQUE': 'u',
                           'CONSTR_FOREIGN': 'f', 'CONSTR_CHECK': 'c'}.get(constraint.contype.name)
                    if key:
                        table.constraints[key] = table.constraints.get(key, 0) + 1
                    if constraint.contype.name == 'CONSTR_PRIMARY' and not isinstance(element, ast.ColumnDef):
                        primary = {k.sval for k in constraint.keys}
                        for column in table.columns:
                            if column.name in primary:
                                column.required = True
                    if constraint.contype.name == 'CONSTR_FOREIGN' and not isinstance(element, ast.ColumnDef):
                        if len(constraint.fk_attrs) != 1 or len(constraint.pk_attrs) != 1:
                            raise IngestionError('Composite foreign keys require an explicit loader update')
                        parent = constraint.pktable.relname
                        table.dependencies.add(parent)
                        table.foreign_keys.append((constraint.fk_attrs[0].sval, parent, constraint.pk_attrs[0].sval))
        elif isinstance(node, ast.AlterTableStmt):
            for command in node.cmds or ():
                if isinstance(command.def_, ast.Constraint):
                    key = {'CONSTR_PRIMARY': 'p', 'CONSTR_UNIQUE': 'u',
                           'CONSTR_FOREIGN': 'f', 'CONSTR_CHECK': 'c'}.get(command.def_.contype.name)
                    if key:
                        table = tables[node.relation.relname]
                        table.constraints[key] = table.constraints.get(key, 0) + 1
        ddl.append(RawStream()(node))
    if not tables:
        raise IngestionError('SQL has no tables')
    return Plan(database, path, sha256, ddl, indexes, tables, enforced_indexes)


def table_counts(conn, plan):
    existing = {r[0] for r in conn.execute("SELECT tablename FROM pg_tables WHERE schemaname='public'")}
    return {name: conn.execute(sql.SQL('SELECT count(*) FROM public.{}').format(sql.Identifier(name))).fetchone()[0]
            for name in plan.tables if name in existing}


def check_layout(conn, plan):
    for name, table in plan.tables.items():
        actual = conn.execute('''SELECT a.attname, t.typname, a.attnotnull, a.atttypmod
            FROM pg_attribute a JOIN pg_class c ON c.oid=a.attrelid
            JOIN pg_namespace n ON n.oid=c.relnamespace JOIN pg_type t ON t.oid=a.atttypid
            WHERE n.nspname='public' AND c.relname=%s AND a.attnum>0 AND NOT a.attisdropped
            ORDER BY a.attnum''', (name,)).fetchall()
        if [r[0] for r in actual] != [c.name for c in table.columns]:
            raise IngestionError(f'Column layout differs from SQL: {name}')
        for expected, row in zip(table.columns, actual):
            if expected.kind != row[1] or (expected.required and not row[2]):
                raise IngestionError(f'Column type/nullability differs: {name}.{expected.name}')
            if expected.kind in ('varchar', 'bpchar') and expected.modifiers and row[3] != expected.modifiers[0] + 4:
                raise IngestionError(f'Column length differs: {name}.{expected.name}')
            if expected.kind == 'numeric' and len(expected.modifiers) == 2:
                precision, scale = expected.modifiers
                if row[3] != ((precision << 16) | scale) + 4:
                    raise IngestionError(f'Numeric precision differs: {name}.{expected.name}')
        actual_constraints = dict(conn.execute('''SELECT c.contype,count(*) FROM pg_constraint c
            JOIN pg_class t ON t.oid=c.conrelid JOIN pg_namespace n ON n.oid=t.relnamespace
            WHERE n.nspname='public' AND t.relname=%s AND c.contype IN ('p','f','u','c')
            GROUP BY c.contype''', (name,)).fetchall())
        if actual_constraints != table.constraints:
            raise IngestionError(f'Primary/foreign/unique/check constraint counts differ: {name}')
    for name, statement in plan.enforced_indexes:
        check_existing_index(conn, name, statement, required=True)


def prepare(conn, plan):
    existing = {r[0] for r in conn.execute("SELECT tablename FROM pg_tables WHERE schemaname='public'")}
    if existing:
        if plan.database == 'analytics_app' and existing in (
            set(plan.tables) - {'session_memory'},
            set(plan.tables) - {'session_memory', 'demo_user_credentials'},
        ):
            # Upgrade known prior layouts only; never silently accept an unknown DB.
            base = parse_plan(plan.database, plan.path)
            check_layout(conn, base)
            with conn.transaction():
                for filename, table in (('001_demo_credentials.sql', 'demo_user_credentials'),
                                        ('002_uc04_session_memory.sql', 'session_memory')):
                    if table not in existing:
                        for raw in parse_sql((ROOT / 'data/ingestion/migrations' / filename).read_text(encoding='utf-8')):
                            conn.execute(RawStream()(raw.stmt))
            check_layout(conn, plan)
            return True
        # Upgrade an app DB that was created from the original twelve-table handoff.
        if plan.database == 'analytics_app' and existing == set(plan.tables) - {'demo_user_credentials'}:
            base = parse_plan(plan.database, plan.path)
            check_layout(conn, base)
            with conn.transaction():
                conn.execute('SET LOCAL search_path TO public, pg_catalog')
                migration = ROOT / 'data/ingestion/migrations/001_demo_credentials.sql'
                for raw in parse_sql(migration.read_text(encoding='utf-8')):
                    conn.execute(RawStream()(raw.stmt))
            check_layout(conn, plan)
            return True
        if existing != set(plan.tables):
            raise IngestionError('Existing public tables do not match the handed-off schema; no tables were dropped')
        check_layout(conn, plan)
        return False
    with conn.transaction():
        conn.execute('SET LOCAL search_path TO public, pg_catalog')
        for statement in plan.ddl:
            conn.execute(statement)
    check_layout(conn, plan)
    return True


def build_indexes(conn, plan):
    # Serialized builds avoid multiplying maintenance_work_mem and disk traffic.
    for name, statement in plan.indexes:
        exists = check_existing_index(conn, name, statement)
        if not exists:
            with conn.transaction():
                conn.execute('SET LOCAL search_path TO public, pg_catalog')
                conn.execute(statement)
        emit('index_ready', index=name, already_present=exists)


def check_existing_index(conn, name, statement, required=False):
    existing = conn.execute('''SELECT pg_get_indexdef(i.indexrelid), i.indisvalid
        FROM pg_index i JOIN pg_class c ON c.oid=i.indexrelid
        JOIN pg_namespace n ON n.oid=c.relnamespace
        WHERE n.nspname='public' AND c.relname=%s''', (name,)).fetchone()
    if existing:
        expected = parse_sql(statement)[0].stmt
        observed = parse_sql(existing[0])[0].stmt
        expected.relation.schemaname = 'public'
        observed.relation.schemaname = 'public'
        expected.accessMethod = expected.accessMethod or 'btree'
        observed.accessMethod = observed.accessMethod or 'btree'
        if not existing[1] or canonical_index(expected) != canonical_index(observed):
            raise IngestionError(f'Existing index differs or is invalid: {name}')
    elif required:
        raise IngestionError(f'Required unique index missing: {name}')
    return existing is not None


def canonical_index(node):
    """pg_get_indexdef makes implicit text coercions explicit in predicates."""
    def walk(value):
        if isinstance(value, dict):
            if value.get('@') == 'A_Expr' and value.get('kind', {}).get('name') in ('AEXPR_IN', 'AEXPR_OP_ANY'):
                names = value.get('name', ())
                right = value.get('rexpr')
                while isinstance(right, dict) and right.get('@') == 'TypeCast':
                    right = right['arg']
                if isinstance(right, dict) and right.get('@') == 'A_ArrayExpr':
                    right = right.get('elements', ())
                if names and names[-1].get('sval') == '=' and isinstance(right, (list, tuple)):
                    return {'@': 'InValues', 'left': walk(value['lexpr']), 'values': walk(right)}
            if value.get('@') == 'TypeCast':
                typename = value.get('typeName', {})
                names = typename.get('names', ())
                if names and names[-1].get('sval') in ('text', 'varchar') and not typename.get('typmods') and not typename.get('arrayBounds'):
                    return walk(value['arg'])
            return {key: walk(item) for key, item in value.items() if 'location' not in key}
        if isinstance(value, (list, tuple)):
            return tuple(walk(item) for item in value)
        return value
    return walk(node(skip_none=True))
