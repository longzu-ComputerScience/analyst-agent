"""Index knowledge sources: python -m analytics_backend.retrieval.knowledge_index [SEED.jsonl] [options]."""
import argparse
import json
from pathlib import Path

import psycopg
from psycopg.rows import dict_row

from ..config import ROOT, Settings
from .knowledge_sources import database_schema_records, document_records, jsonl_records
from .semantic_layer import SemanticLayer


def main():
    parser = argparse.ArgumentParser(description='Index reviewed JSONL, local reference files, and optional DB schema.')
    parser.add_argument('seed', nargs='?', type=Path, help='JSONL seed file')
    parser.add_argument('--documents-dir', action='append', type=Path, default=[], help='Directory of PDF, TXT, or Markdown documents; repeatable')
    parser.add_argument('--include-db-schema', action='store_true', help='Read business database schema with the read-only MCP reader')
    parser.add_argument('--seed-only', action='store_true', help='Only read the explicit seed file')
    bundle_options = parser.add_mutually_exclusive_group()
    bundle_options.add_argument('--embedding-bundle', type=Path, help='Read reusable vectors from this file')
    bundle_options.add_argument('--write-embedding-bundle', type=Path, help='Generate vectors without writing to the RAG DB')
    args = parser.parse_args()
    if args.seed_only and (not args.seed or args.documents_dir or args.include_db_schema):
        parser.error('--seed-only requires a seed file and excludes other sources')
    settings = Settings.read()
    records = jsonl_records(args.seed)
    replace_prefixes = []
    if args.documents_dir:
        directories = args.documents_dir
    else:
        semantic_root = ROOT / 'data' / 'semantic'
        directories = [semantic_root / 'documents', semantic_root / 'document']
    if not args.seed_only:
        records.extend(document_records(directories))
        replace_prefixes.extend(['file:', 'issue:'])
    if args.include_db_schema:
        business_kwargs = settings.db_kwargs(business=True)
        records.extend(database_schema_records(lambda: psycopg.connect(**business_kwargs, row_factory=dict_row),
                                               ROOT / 'docs/design/SCHEMA_dataset.md'))
        replace_prefixes.append('db-schema:')
    if not records:
        raise SystemExit('No knowledge sources found. Provide a JSONL seed, a documents directory, or --include-db-schema.')
    layer = SemanticLayer(lambda: psycopg.connect(**settings.rag_db_kwargs(writer=True), row_factory=dict_row),
                          settings, writer=True)
    if args.write_embedding_bundle:
        result = layer.write_embedding_bundle(records, args.write_embedding_bundle)
    else:
        default_bundle = ROOT / 'data' / 'kb_embedding' / 'knowledge.json'
        bundle = args.embedding_bundle or (default_bundle if default_bundle.is_file() else None)
        result = layer.ingest(records, replace_source_prefixes=replace_prefixes, bundle_path=bundle)
    print(json.dumps(result, ensure_ascii=False))


if __name__ == '__main__':
    main()
