"""Resolve short categorical labels against observed, complete DB catalogs."""
import re
import unicodedata
from copy import deepcopy


def words(value):
    text = unicodedata.normalize('NFKD', value.casefold()).replace('đ', 'd')
    return re.findall(r'\w+', ''.join(c for c in text if not unicodedata.combining(c)))


def resolve_filters(intent, schema):
    result = intent.model_copy(deep=True)
    if schema is None:
        return result
    for table in schema.tables:
        if not table.value_catalog_complete:
            continue
        for field in {key for row in table.value_catalog for key in row}:
            aliases = {'channels': {'channel_name': ('channel',)},
                       'regions': {'region_name': ('region',)}}
            for key in (field, table.table_name + '.' + field,
                        *aliases.get(table.table_name, {}).get(field, ())):
                if key not in result.filters:
                    continue
                values = sorted({row[field] for row in table.value_catalog if field in row})

                def resolve(value):
                    if isinstance(value, str):
                        exact = [v for v in values if v.casefold() == value.casefold()]
                        needle = words(value)
                        candidates = exact or [v for v in values if needle and any(
                            words(v)[i:i+len(needle)] == needle for i in range(len(words(v))))]
                        if len(candidates) != 1:
                            raise ValueError('CATALOG_VALUE_UNRESOLVED')
                        return candidates[0]
                    if isinstance(value, list):
                        return [resolve(v) for v in value]
                    if isinstance(value, dict) and set(value) <= {'include', 'exclude'}:
                        return {op: resolve(v) for op, v in value.items()}
                    raise ValueError('CATALOG_VALUE_UNRESOLVED')

                try:
                    result.filters[key] = resolve(deepcopy(result.filters[key]))
                except ValueError:
                    result.is_ambiguous = True
                    result.clarification_question = 'Tên hoặc mã trong bộ lọc chưa khớp duy nhất với danh mục hiện tại. Bạn muốn chọn giá trị nào?'
    return result
