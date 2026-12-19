import json
import pytest
from analytics_backend.memories.catalog import resolve_filters
from analytics_backend.memories.context import prompt_schema
from analytics_backend.schemas.uc01 import IntentSpec
from analytics_db_tools.contracts import SchemaInfo, TableInfo


def catalog(*names):
    return SchemaInfo(tables=[TableInfo(table_name='channels', columns=[], value_catalog_complete=True,
        value_catalog=[{'channel_id': f'ID-{i}', 'channel_name': name} for i, name in enumerate(names)])])


@pytest.mark.parametrize('key', ['channel_name', 'channel'])
def test_short_name_resolves_to_current_database_label_and_preserves_exclusion(key):
    intent = IntentSpec(metric='order_count', dimensions=['channel_name'],
        filters={key: {'exclude': ['Lazada']}, 'order_status': 'delivered'})
    schema = catalog('Lazada Nhãn mới', 'Shopee Nhãn mới')
    result = resolve_filters(intent, schema)
    assert result.filters == {key: {'exclude': ['Lazada Nhãn mới']}, 'order_status': 'delivered'}
    assert intent.filters[key]['exclude'] == ['Lazada']
    assert not result.is_ambiguous
    assert json.loads(prompt_schema(schema))[0]['value_catalog'] == schema.tables[0].value_catalog


def test_missing_or_ambiguous_name_asks_before_sql_and_does_not_match_word_fragment():
    for schema, name in [(catalog('Lazada A', 'Lazada B'), 'Lazada'),
                         (catalog('Lazada Việt Kết'), 'Laza'), (catalog('Shopee'), 'Lazada')]:
        result = resolve_filters(IntentSpec(filters={'channel_name': name}), schema)
        assert result.is_ambiguous and result.clarification_question
    exact = resolve_filters(IntentSpec(filters={'channel_name': 'Lazada A'}), catalog('Lazada A', 'Lazada B'))
    assert not exact.is_ambiguous


def test_existing_exact_id_and_absent_or_partial_catalog_are_not_guessed():
    schema = catalog('Lazada Thực tế')
    intent = IntentSpec(filters={'channel_id': {'include': ['ID-0']}})
    assert resolve_filters(intent, schema).filters == intent.filters
    schema.tables[0].value_catalog_complete = False
    unknown = IntentSpec(filters={'channel_name': 'Lazada'})
    assert resolve_filters(unknown, schema).filters == unknown.filters
