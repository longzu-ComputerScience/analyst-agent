import json

import pytest

from analytics_db_tools.contracts import (
    ColumnInfo, PrincipalContext, SchemaInfo, TableInfo, ToolError,
)
from analytics_db_tools.mcp_resources import (
    DICTIONARY_URI, METRICS_URI, Resources, as_json, column_sensitivity,
)
from analytics_db_tools.policy import load_policy


class FakeSchemaTool:
    def __init__(self, policy, error=None):
        self.policy = policy
        self.error = error
        self.calls = 0

    def run(self, table_names=None, schema_name='public'):
        self.calls += 1
        if self.error:
            raise ToolError(self.error)
        return SchemaInfo(tables=[
            TableInfo(table_name='customers', comment='Khách hàng', columns=[
                ColumnInfo(name='customer_phone', data_type='text', postgres_type='text',
                           nullable=True, ordinal_position=1, comment='Số điện thoại'),
            ], primary_key=[], foreign_keys=[]),
            TableInfo(table_name='orders', comment='Đơn hàng', columns=[
                ColumnInfo(name='order_status', data_type='text', postgres_type='text',
                           nullable=False, ordinal_position=1, comment=None),
            ], primary_key=[], foreign_keys=[]),
        ])


@pytest.fixture
def policy():
    return load_policy()


def make(policy, error=None):
    resources = Resources.__new__(Resources)
    resources.policy = policy
    resources.schema_tool = FakeSchemaTool(policy, error)
    return resources


def principal(role='marketing_analyst', scopes=('data:read',)):
    return PrincipalContext(actor_id='t', role=role, scopes=list(scopes))


def test_dictionary_shape(policy):
    body = make(policy).dictionary(principal())
    assert body['source'] == 'catalog'
    assert [table['table_name'] for table in body['tables']] == ['customers', 'orders']
    column = body['tables'][0]['columns'][0]
    assert set(column) == {'column_name', 'data_type', 'meaning', 'sample_values', 'sensitivity'}


def test_dictionary_never_samples_rows(policy):
    # Building sample values from real rows would bypass the validator.
    body = make(policy).dictionary(principal())
    for table in body['tables']:
        for column in table['columns']:
            assert column['sample_values'] == []


def test_dictionary_carries_sensitivity(policy):
    body = make(policy).dictionary(principal())
    columns = {c['column_name']: c for t in body['tables'] for c in t['columns']}
    assert columns['customer_phone']['sensitivity'] == 'pii_direct'
    assert columns['order_status']['sensitivity'] is None


def test_dictionary_requires_schema_read(policy):
    resources = make(policy)
    with pytest.raises(ToolError) as exc:
        resources.dictionary(PrincipalContext(actor_id='t', role='nobody', scopes=[]))
    assert exc.value.code == 'SCOPE_DENIED'
    assert resources.schema_tool.calls == 0


def test_metrics_returns_empty_until_uc02(policy):
    body = make(policy).metrics(principal())
    assert body == {'source': 'semantic_layer', 'metrics': []}


def test_metrics_requires_schema_read(policy):
    with pytest.raises(ToolError) as exc:
        make(policy).metrics(PrincipalContext(actor_id='t', role='nobody', scopes=[]))
    assert exc.value.code == 'SCOPE_DENIED'


def test_dictionary_failure_is_not_leaked(policy):
    with pytest.raises(ToolError) as exc:
        make(policy, error='SCHEMA_NOT_FOUND').dictionary(principal())
    assert exc.value.code == 'DB_CONNECTION_ERROR'
    assert 'schema' not in str(exc.value).lower()


def test_uris_are_the_published_ones():
    assert DICTIONARY_URI == 'dictionary://tables'
    assert METRICS_URI == 'metrics://definitions'


def test_column_sensitivity_uses_policy_classification(policy):
    assert column_sensitivity('customers', 'customer_phone', policy) == 'pii_direct'
    assert column_sensitivity('orders', 'customer_id', policy) is None
    assert column_sensitivity('nope', 'nope', policy) is None


def test_json_is_readable(policy):
    text = as_json(make(policy).metrics(principal()))
    assert json.loads(text)['metrics'] == []
