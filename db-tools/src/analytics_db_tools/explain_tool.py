"""Planning only; never accept raw SQL or EXPLAIN ANALYZE from a caller."""
import math
import os
import psycopg
import sqlglot
from sqlglot import exp
from sqlglot.optimizer.simplify import simplify
from .contracts import ValidatedQuery, ToolError


def cost_limits(values=None):
    config = os.environ if values is None else values
    cost = float(config.get('UC07_COST_THRESHOLD') or 50000)
    scans = int(config.get('UC07_SCAN_ROWS_THRESHOLD') or 1000000)
    if not math.isfinite(cost) or cost <= 0 or scans <= 0:
        raise ValueError('INVALID_COST_THRESHOLD')
    return cost, scans


def has_cartesian_join(sql):
    tree = sqlglot.parse_one(sql, read='postgres')
    for join in tree.find_all(exp.Join):
        if join.args.get('using'):
            continue
        condition = join.args.get('on')
        if condition is None:
            return True
        condition = simplify(condition.copy())
        # A condition on only one relation does not connect the two sides.
        tables = {c.table for c in condition.find_all(exp.Column) if c.table}
        if len(tables) < 2:
            return True
    return False


def summarize_plan(document, sql):
    try:
        root = document[0]['Plan']
        nodes = []
        scan_rows = []
        def walk(node, workers=1):
            nodes.append(node)
            workers = max(workers, node.get('Workers Planned', 0) + 1)
            if 'Scan' in node.get('Node Type', ''):
                scan_rows.append(int(node['Plan Rows']) * (workers if node.get('Parallel Aware') else 1))
            for child in node.get('Plans', []):
                walk(child, workers)
        walk(root)
        for node in nodes:
            for field in ('Total Cost', 'Plan Rows'):
                value = node[field]
                if isinstance(value, bool) or not math.isfinite(value) or value < 0:
                    raise ValueError()
        return dict(total_cost=float(root['Total Cost']), estimated_rows=int(root['Plan Rows']),
            max_scan_rows=max(scan_rows, default=0),
            max_join_rows=max((int(n['Plan Rows']) for n in nodes
                if 'Join' in n.get('Node Type', '') or n.get('Node Type') == 'Nested Loop'), default=0),
            has_cartesian_join=has_cartesian_join(sql))
    except (KeyError, IndexError, TypeError, ValueError, OverflowError, sqlglot.errors.ParseError):
        raise ToolError('EXPLAIN_FAILED') from None


def cost_action(estimate, cost_threshold, scan_threshold):
    if estimate['has_cartesian_join']:
        return 'block'
    if estimate['total_cost'] > cost_threshold or estimate['max_scan_rows'] > scan_threshold:
        return 'require_approval'
    return 'allow'


class ExplainQueryTool:
    def __init__(self, database):
        self.database = database

    def run(self, query, request_id, *, statement_timeout=None):
        if not isinstance(query, ValidatedQuery) or not query.verify(request_id):
            raise ToolError('PERMISSION_DENIED')
        try:
            with self.database.connect() as conn:
                if statement_timeout is None:
                    conn.execute("SET LOCAL statement_timeout = '5s'")
                else:
                    conn.execute("SELECT set_config('statement_timeout', %s, true)", (statement_timeout,))
                # query.sql comes exclusively from the AST validator.
                row = conn.execute('EXPLAIN (FORMAT JSON) ' + query.sql).fetchone()
                return summarize_plan(next(iter(row.values())), query.sql)
        except psycopg.Error:
            raise ToolError('EXPLAIN_FAILED') from None
