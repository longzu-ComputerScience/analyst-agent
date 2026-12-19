"""Compact prompt metadata; validation continues using the full trusted schema."""
import json


def prompt_schema(schema):
    tables = []
    for table in schema.tables:
        entry = {'table': table.table_name,
                 'columns': [f'{c.name}:{c.data_type}' + (f' [{c.sensitivity}]' if c.sensitivity else '')
                             for c in table.columns], 'pk': table.primary_key,
                 'fk': [f'{",".join(f.columns)}->{f.references_table}({",".join(f.references_columns)})'
                        for f in table.foreign_keys]}
        if table.comment:
            entry['comment'] = table.comment
        notes = {c.name: c.comment for c in table.columns if c.comment}
        if notes:
            entry['column_notes'] = notes
        if table.value_catalog or table.value_catalog_complete:
            entry['value_catalog'] = table.value_catalog
            entry['value_catalog_complete'] = table.value_catalog_complete
        tables.append(entry)
    return json.dumps(tables, ensure_ascii=False, separators=(',', ':'))
