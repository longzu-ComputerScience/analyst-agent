import sqlglot
from sqlglot import exp
from sqlglot.optimizer.qualify import qualify
from sqlglot.optimizer.scope import traverse_scope
from .contracts import ValidationResult, ValidationIssue, ValidatedQuery
from .policy import load_policy, check_column, operation, region_filter, masking_expression, PolicyDenied

SAFE_FUNCTIONS = set('COUNT SUM AVG MIN MAX ABS ROUND CEIL CEILING FLOOR COALESCE NULLIF CAST TRY_CAST EXTRACT DATE_TRUNC DATE_PART TO_CHAR LOWER UPPER TRIM LTRIM RTRIM LENGTH CHAR_LENGTH CONCAT CONCAT_WS SUBSTRING REPLACE LEFT RIGHT GREATEST LEAST ROW_NUMBER RANK DENSE_RANK LAG LEAD FIRST_VALUE LAST_VALUE NTH_VALUE NTILE PERCENT_RANK CUME_DIST STDDEV STDDEV_SAMP STDDEV_POP VARIANCE VAR_SAMP VAR_POP PERCENTILE_CONT PERCENTILE_DISC BOOL_AND BOOL_OR ARRAY_AGG STRING_AGG CURRENT_DATE CURRENT_TIMESTAMP NOW DATE_ADD DATE_SUB TS_OR_DS_TO_DATE DATE_DIFF TIMESTAMP_DIFF'.split())


class ValidateSQLTool:
    def __init__(self, policy=None):
        self.policy = policy if policy is not None else load_policy()

    def run(self, sql, schema_info, principal_context, request_id, max_rows=1000):
        result = ValidationResult()
        def deny(code, decision=None):
            result.errors = [ValidationIssue(code=code, message=code)]
            if decision:
                result.policy_decision = decision
                result.policy_reason_code = code
            return result
        try:
            trees = [x for x in sqlglot.parse(sql, read='postgres') if x is not None]
            if len(trees) != 1:
                return deny('MULTI_STATEMENT' if trees else 'SQL_PARSE_ERROR')
            tree = trees[0]
            if not isinstance(tree, (exp.Select, exp.Union, exp.Intersect, exp.Except)):
                return deny('NON_READ_ONLY')
            banned = (exp.DDL, exp.DML, exp.Into, exp.Command, exp.Lock)
            if any(isinstance(n, banned) for n in tree.walk()):
                return deny('NON_READ_ONLY')
            for f in tree.find_all(exp.Func):
                if isinstance(f, (exp.Binary, exp.Unary, exp.Predicate, exp.Case, exp.If)):
                    continue
                name = f.name.upper() if isinstance(f, exp.Anonymous) else f.sql_name().upper()
                canonical_safe = {'TIMESTAMP_TRUNC', 'TIME_TO_STR', 'GROUP_CONCAT', 'EXPLODING_GENERATE_SERIES', 'GENERATE_SERIES'}
                if name not in SAFE_FUNCTIONS | canonical_safe:
                    return deny('DANGEROUS_FUNCTION')
                if isinstance(f.parent, exp.Dot):
                    return deny('DANGEROUS_FUNCTION')
            if any(isinstance(n, (exp.TableSample, exp.Lateral)) for n in tree.walk()):
                return deny('NON_READ_ONLY')
            tables = {t.table_name: {c.name: c.data_type for c in t.columns} for t in schema_info.tables}
            for scope in traverse_scope(tree):
                for _, source in scope.selected_sources.values():
                    if isinstance(source, exp.Table):
                        if source.db and source.db != 'public' or source.catalog:
                            return deny('UNKNOWN_SCHEMA')
                        if source.name not in tables:
                            return deny('UNKNOWN_TABLE')
                        if not principal_context:
                            return deny('SENSITIVE_COLUMN_BLOCKED', 'deny_role')
                        # COUNT(*) still requires a table-level capability.
                        check_column(source.name, '__table_access__', 'select', principal_context, self.policy)
            try:
                tree = qualify(tree, dialect='postgres', schema=tables, validate_qualify_columns=True)
            except sqlglot.errors.OptimizeError:
                return deny('UNKNOWN_COLUMN')
            physical = []
            for scope in traverse_scope(tree):
                for column in scope.columns:
                    source = scope.sources.get(column.table)
                    # Correlated columns may live in a parent scope.
                    outer = scope.parent
                    while source is None and outer is not None:
                        source = outer.sources.get(column.table)
                        outer = outer.parent
                    if not isinstance(source, exp.Table):
                        continue
                    key = f'{source.name}.{column.name}'
                    result.columns.append({'schema': 'public', 'table': source.name, 'column': column.name})
                    try:
                        identifiers = self.policy['classification'].get('identifier', []) + ['orders.customer_id']
                        if key in identifiers and operation(column) == 'aggregate':
                            aggregate = column.find_ancestor(exp.AggFunc)
                            if not isinstance(aggregate, exp.Count):
                                raise PolicyDenied()
                        mask = check_column(source.name, column.name, operation(column), principal_context, self.policy)
                    except PolicyDenied:
                        result.denied_columns.append(key)
                        raise
                    if mask:
                        # Reject use of masked values as sort/group/distinct keys: they
                        # can disclose hidden values through order or cardinality.
                        select = scope.expression
                        if (not isinstance(select, exp.Select)
                                or select.args.get('distinct') is not None
                                or select.args.get('group') is not None
                                or select.args.get('order') is not None):
                            raise PolicyDenied()
                        # Only direct projections may be masked, never expressions,
                        # predicates, aggregates, joins, or indirect SQL inference.
                        parent = column.parent
                        explicit_alias = isinstance(parent, exp.Alias) and parent.this is column
                        plain_projection = (isinstance(parent, exp.Select)
                                            and column in parent.expressions)
                        if not (explicit_alias or plain_projection):
                            raise PolicyDenied()
                        expression = masking_expression(column, mask)
                        # Preserve a predictable output key for an unaliased column.
                        column.replace(exp.alias_(expression, column.name, quoted=True)
                                       if plain_projection else expression)
                        result.masked_columns.append(key)
                for _, source in scope.selected_sources.values():
                    if isinstance(source, exp.Table):
                        physical.append(source)
            result.tables = sorted({t.name for t in physical})
            if principal_context.role == 'regional_manager':
                # Explicit out-of-scope region literals stop before rewriting.
                for comparison in tree.find_all(exp.Predicate):
                    if any(c.name in ('region_id', 'region_name') for c in comparison.find_all(exp.Column)):
                        values = {l.this for l in comparison.find_all(exp.Literal) if l.is_string}
                        assigned = principal_context.assigned_region
                        names = {'BAC': 'Bắc', 'TRUNG': 'Trung', 'NAM': 'Nam'}
                        if values - {assigned, names.get(assigned)}:
                            raise PolicyDenied('ROW_SCOPE_DENIED', 'deny_row_scope')
                for table in physical:
                    predicate = region_filter(table.name, principal_context.assigned_region)
                    replacement = sqlglot.parse_one(f'SELECT * FROM public.{table.name} WHERE {predicate}', read='postgres')
                    table.replace(exp.Subquery(this=replacement, alias=exp.TableAlias(this=exp.to_identifier(table.alias_or_name))))
                result.row_scope_enforced = True
            limit = tree.args.get('limit')
            original = None
            if limit:
                value = limit.expression
                if not isinstance(value, exp.Literal) or not value.is_int or int(value.this) < 0:
                    return deny('ROW_LIMIT_REQUIRED')
                original = int(value.this)
            # One probe row distinguishes a server cap from a complete result.
            fetch_limit = original if original is not None and original <= max_rows else max_rows + 1
            tree = tree.limit(fetch_limit)
            result.normalized_sql = tree.sql(dialect='postgres')
            result.validated_query = ValidatedQuery.issue(result.normalized_sql, request_id, max_rows, fetch_limit, source_sql=sql)
            result.is_valid = True
            result.policy_decision = 'allow_masked' if result.masked_columns else 'allow'
            return result
        except PolicyDenied as exc:
            return deny(exc.code, exc.decision)
        except (sqlglot.errors.ParseError, ValueError, TypeError):
            return deny('SQL_PARSE_ERROR')
