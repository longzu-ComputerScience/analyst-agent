"""Publish the canonical business_events snapshot in the shared knowledge index."""
import argparse
import csv
from pathlib import Path
import json

import psycopg
from psycopg.rows import dict_row

from analytics_backend.agents.business_report.events import event_record
from analytics_backend.config import ROOT, Settings
from analytics_backend.retrieval.semantic_layer import SemanticLayer
from analytics_db_tools.database.connection import ReadOnlyDatabase


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    bundle_options = parser.add_mutually_exclusive_group()
    bundle_options.add_argument('--embedding-bundle', type=Path)
    bundle_options.add_argument('--write-embedding-bundle', type=Path)
    parser.add_argument('--seed-csv', type=Path, help='Generate a bundle directly from a reviewed event CSV')
    args = parser.parse_args()
    if args.seed_csv and not args.write_embedding_bundle:
        parser.error('--seed-csv requires --write-embedding-bundle')
    settings = Settings.read()
    if args.seed_csv:
        with args.seed_csv.open(encoding='utf-8-sig', newline='') as stream:
            rows = list(csv.DictReader(stream))
    else:
        with ReadOnlyDatabase(**settings.db_kwargs(business=True)).connect() as conn:
            rows = conn.execute('''SELECT event_id,event_date,event_name,event_description,event_type,region_id
                                   FROM business_events ORDER BY event_id''').fetchall()
    if not rows:
        raise SystemExit('business_events is empty')
    semantic = SemanticLayer(lambda: psycopg.connect(**settings.rag_db_kwargs(writer=True), row_factory=dict_row),
                             settings, writer=True)
    records = [event_record(row) for row in rows]
    if args.write_embedding_bundle:
        result = semantic.write_embedding_bundle(records, args.write_embedding_bundle)
    else:
        default_bundle = ROOT / 'data' / 'kb_embedding' / 'events.json'
        bundle = args.embedding_bundle or (default_bundle if default_bundle.is_file() else None)
        result = semantic.ingest(records, replace_source_prefixes=['business_event:'], bundle_path=bundle)
    print(json.dumps(result, ensure_ascii=False))


if __name__ == '__main__':
    main()

