import pytest

from analytics_db_tools.contracts import ColumnInfo, ForeignKeyInfo, PrincipalContext, SchemaInfo, TableInfo, ToolError
from analytics_db_tools.mcp_tools import SchemaTools
from analytics_db_tools.policy import load_policy


class FakeSchemaTool:
    """Stands in for GetTableSchemaTool; records whether the database was touched."""

    def __init__(self, policy, tables=None, error=None):
        self.policy = policy
        self.tables = tables
        self.error = error
        self.calls = 0

    def run(self, table_names=None, schema_name='public'):
        self.calls += 1
        if self.error:
            raise ToolError(self.error)
        tables = self.tables or [_table('orders'), _table('customers')]
        if table_names is not None:
            tables = [table for table in tables if table.table_name in table_names]
        return SchemaInfo(tables=tables)


def _table(name, value_catalog=None, complete=False):
    return TableInfo(
        table_name=name,
        comment=f'{name} table',
        columns=[
            ColumnInfo(name='id', data_type='text', postgres_type='text', nullable=False,
                       ordinal_position=1, comment=None),
            ColumnInfo(name='customer_id', data_type='text', postgres_type='text', nullable=True,
                       ordinal_position=2, comment=None),
        ],
        primary_key=['id'],
        foreign_keys=[ForeignKeyInfo(constraint_name='fk_x', columns=['customer_id'],
                                     references_schema='public', references_table='customers',
                                     references_columns=['id'])],
        value_catalog=value_catalog or [],
        value_catalog_complete=complete,
    )


@pytest.fixture
def policy():
    return load_policy()


def principal(role='marketing_analyst', scopes=('data:read',)):
    return PrincipalContext(actor_id='test', role=role, scopes=list(scopes))


def tools(policy, **kwargs):
    fake = FakeSchemaTool(policy, **kwargs)
    instance = SchemaTools.__new__(SchemaTools)
    instance.policy = policy
    instance.schema_tool = fake
    return instance, fake


def test_list_tables_shape(policy):
    instance, fake = tools(policy)
    result = instance.list_tables(principal())
    assert [item['table_name'] for item in result['tables']] == ['customers', 'orders']
    assert result['tables'][0]['column_count'] == 2
    assert fake.calls == 1


def test_customers_carry_pii_tag(policy):
    instance, _ = tools(policy)
    tables = {item['table_name']: item for item in instance.list_tables(principal())['tables']}
    assert 'pii_direct' in tables['customers']['sensitivity_tags']
    assert 'identifier' in tables['customers']['sensitivity_tags']
    # orders.customer_id is not in policy classification, so orders has no tag.
    assert tables['orders']['sensitivity_tags'] == []


def test_list_tables_denied_before_database(policy):
    instance, fake = tools(policy)
    with pytest.raises(ToolError) as exc:
        instance.list_tables(PrincipalContext(actor_id='x', role='nobody', scopes=[]))
    assert exc.value.code == 'SCOPE_DENIED'
    assert fake.calls == 0


def test_describe_table_payload(policy):
    instance, fake = tools(policy)
    result = instance.describe_table(principal(), 'orders')
    assert result['table_name'] == 'orders'
    assert result['primary_key'] == ['id']
    assert result['foreign_keys'][0]['references_table'] == 'customers'
    assert len(result['columns']) == 2
    assert fake.calls == 1


@pytest.mark.parametrize('name', ['orders', 'customers', 'employees'])
def test_fact_and_sensitive_tables_have_no_value_catalog(policy, name):
    # Only channels and regions carry public dimension labels; everything else is [].
    instance, _ = tools(policy, tables=[_table(name)])
    result = instance.describe_table(principal(), name)
    assert result['value_catalog'] == []
    assert result['value_catalog_complete'] is False


def test_dimension_value_catalog_is_passed_through(policy):
    rows = [{'region_id': 'NAM', 'region_name': 'Miền Nam'}]
    instance, _ = tools(policy, tables=[_table('regions', value_catalog=rows, complete=True)])
    result = instance.describe_table(principal(), 'regions')
    assert result['value_catalog'] == rows
    assert result['value_catalog_complete'] is True


@pytest.mark.parametrize('role', ['data_admin', 'regional_manager'])
def test_value_catalog_visible_across_roles(policy, role):
    # The catalog holds public labels only, so every schema:read caller sees the same list.
    rows = [{'region_id': 'BAC', 'region_name': 'Miền Bắc'}]
    instance, _ = tools(policy, tables=[_table('regions', value_catalog=rows, complete=True)])
    result = instance.describe_table(
        PrincipalContext(actor_id='x', role=role, scopes=['data:read'], assigned_region='BAC'),
        'regions')
    assert result['value_catalog'] == rows


@pytest.mark.parametrize('name,code', [
    ('nope', 'UNKNOWN_TABLE'),
    ('pg_catalog', 'UNKNOWN_TABLE'),
    ('', 'INVALID_PARAMS'),
    (None, 'INVALID_PARAMS'),
    (123, 'INVALID_PARAMS'),
])
def test_describe_table_rejects_bad_names(policy, name, code):
    instance, fake = tools(policy)
    with pytest.raises(ToolError) as exc:
        instance.describe_table(principal(), name)
    assert exc.value.code == code
    assert fake.calls == 0


def test_internal_schema_error_is_translated(policy):
    instance, _ = tools(policy, error='SCHEMA_NOT_FOUND', tables=[])
    with pytest.raises(ToolError) as exc:
        instance.describe_table(principal(), 'orders')
    assert exc.value.code == 'UNKNOWN_TABLE'


def test_describe_table_denied_for_read_only_schema_scope(policy):
    instance, fake = tools(policy)
    with pytest.raises(ToolError) as exc:
        instance.describe_table(PrincipalContext(actor_id='x', role='nobody', scopes=[]), 'orders')
    assert exc.value.code == 'SCOPE_DENIED'
    assert fake.calls == 0
