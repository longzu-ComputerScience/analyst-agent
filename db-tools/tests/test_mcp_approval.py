import psycopg
import pytest

from analytics_db_tools.contracts import PrincipalContext, ValidatedQuery
from analytics_db_tools.mcp_approval import ApprovalLookup, sql_hash
from analytics_db_tools.mcp_tools import QueryTools

RUN_ID = '11111111-1111-1111-1111-111111111111'
SQL = 'SELECT COUNT(*) FROM orders'


class FakeAppDatabase:
    """Returns one approvals row, or raises, or returns nothing."""

    def __init__(self, status=None, error=None):
        self.status = status
        self.error = error
        self.queries = []

    def connect(self):
        db = self

        class Session:
            def __enter__(self):
                if db.error:
                    raise db.error
                return self

            def __exit__(self, *args):
                return False

            def execute(self, sql, params):
                db.queries.append((sql, params))
                return self

            def fetchone(self):
                return {'status': db.status} if db.status and db.queries[-1][1][2] == 'user-1' else None

        return Session()


def test_hash_matches_the_approvals_column():
    assert len(sql_hash(SQL)) == 64
    assert sql_hash(SQL) == sql_hash(SQL)
    assert sql_hash(SQL) != sql_hash(SQL + ' ')


def lookup(db):
    return ApprovalLookup(db, RUN_ID, {})


@pytest.mark.parametrize('status, expected', [('approved', 'approved'), ('alternative', 'alternative'),
                                              ('pending', None), ('rejected', None), (None, None)])
def test_lookup_matches_active_run_and_requester(status, expected):
    db = FakeAppDatabase(status)
    query = ValidatedQuery.issue(SQL, 'req-1')
    assert lookup(db).decision(RUN_ID, query, principal()) == expected
    assert db.queries[0][1][:3] == (RUN_ID, sql_hash(SQL), 'user-1')
    assert lookup(db).decision('another-run', query, principal()) is None
    assert len(db.queries) == 1


def test_database_failure_denies_rather_than_grants():
    db = FakeAppDatabase(error=psycopg.OperationalError())
    assert lookup(db).decision(RUN_ID, ValidatedQuery.issue(SQL, 'req-1'), principal()) is None


class FakeExecutor:
    def __init__(self):
        self.authorization = 'unset'

    def run(self, validated_query, request_id, masked_columns=None, authorization=None):
        self.authorization = authorization
        return type('R', (), {'success': True, 'data': [{'n': 1}], 'columns': [], 'row_count': 1,
                              'execution_time_ms': 1.0, 'truncated': False,
                              'masked_columns': [], 'error_code': None})()


def make_tools(approvals, executor=None):
    from analytics_db_tools.policy import load_policy
    tools = QueryTools.__new__(QueryTools)
    tools.database = object()
    tools.policy = load_policy()
    tools.executor = executor or FakeExecutor()
    tools.approvals = approvals

    class Schema:
        def run(self, table_names=None, schema_name='public'):
            from analytics_db_tools.contracts import SchemaInfo, TableInfo, ColumnInfo
            return SchemaInfo(tables=[TableInfo(
                table_name='orders', comment='', columns=[ColumnInfo(
                    name='order_id', data_type='text', postgres_type='text',
                    nullable=False, ordinal_position=1, comment=None)],
                primary_key=[], foreign_keys=[])])

    class Validator:
        def run(self, sql, schema, principal, request_id, max_rows=1000):
            return type('V', (), {
                'is_valid': True, 'masked_columns': [],
                'validated_query': ValidatedQuery.issue(sql, request_id, max_rows)})()

    tools.schema_tool = Schema()
    tools.validator = Validator()
    tools._request_id = lambda: 'req-1'
    return tools


def principal(actor='user-1'):
    return PrincipalContext(actor_id=actor, role='marketing_analyst', scopes=['data:read'])


def test_approval_is_ignored_without_a_lookup():
    executor = FakeExecutor()
    tools = make_tools(None, executor)
    tools.run_query(principal(), SQL, approval={'run_id': RUN_ID})
    assert executor.authorization is None


def test_approved_run_grants_authorization():
    executor = FakeExecutor()
    tools = make_tools(lookup(FakeAppDatabase('approved')), executor)
    tools.run_query(principal(), SQL, approval={'run_id': RUN_ID})
    # A CostAuthorization is issued and handed to the executor, which is what makes
    # the executor skip its own cost gate.
    assert executor.authorization is not None
    assert executor.authorization.verify(ValidatedQuery.issue(SQL, 'req-1'))


def test_unapproved_run_still_gates():
    executor = FakeExecutor()
    tools = make_tools(lookup(FakeAppDatabase('pending')), executor)
    tools.run_query(principal(), SQL, approval={'run_id': RUN_ID})
    assert executor.authorization is None


def test_approval_for_another_user_is_ignored():
    executor = FakeExecutor()
    tools = make_tools(lookup(FakeAppDatabase('approved')), executor)
    tools.run_query(principal(actor='someone-else'), SQL,
                    approval={'run_id': RUN_ID})
    assert executor.authorization is None


@pytest.mark.parametrize('approval', ['not-a-dict', {}, {'run_id': ''}, 123])
def test_malformed_approval_falls_back_to_the_gate(approval):
    executor = FakeExecutor()
    tools = make_tools(lookup(FakeAppDatabase('approved')), executor)
    tools.run_query(principal(), SQL, approval=approval)
    assert executor.authorization is None
