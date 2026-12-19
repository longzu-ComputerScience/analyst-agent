"""Load reviewed seed knowledge, local reference documents, and business DB schema."""
from __future__ import annotations

import json
import ast
import re
import subprocess
from pathlib import Path

from analytics_db_tools.policy import load_policy

def jsonl_records(path: Path | None) -> list[dict]:
    if path is None or not path.exists():
        return []
    return [json.loads(line) for line in path.read_text(encoding='utf-8').splitlines() if line.strip()]


def document_records(directories: list[Path]) -> list[dict]:
    """Turn supported local files into source-cited semantic documents."""
    records = []
    supported = {'.pdf', '.txt', '.md', '.markdown', '.py', '.sql', '.js', '.jsx', '.ts', '.tsx', '.json', '.jsonl', '.yaml', '.yml'}
    seen = set()
    for directory in directories:
        if not directory.exists():
            continue
        try:
            revision = subprocess.run(['git', '-C', str(directory), 'rev-parse', 'HEAD'],
                capture_output=True, text=True, timeout=2, check=True).stdout.strip()
            repo = Path(subprocess.run(['git', '-C', str(directory), 'rev-parse', '--show-toplevel'],
                capture_output=True, text=True, timeout=2, check=True).stdout.strip()).name
        except Exception:
            revision, repo = None, None
        for path in sorted(p for p in directory.rglob('*') if p.is_file() and p.suffix.lower() in supported):
            resolved = path.resolve()
            if resolved in seen:
                continue
            seen.add(resolved)
            relative_path = path.relative_to(directory.resolve()).as_posix()
            if path.suffix.lower() == '.jsonl':
                for line_no, line in enumerate(path.read_text(encoding='utf-8').splitlines(), 1):
                    if not line.strip():
                        continue
                    item = json.loads(line)
                    if {'source_ref', 'doc_type', 'content'} <= item.keys():
                        item.setdefault('metadata', {})
                        item['metadata'].setdefault('source_kind', 'issue' if item['source_ref'].startswith('issue:') else 'external_jsonl')
                        records.append(item)
                        continue
                    repository = str(item.get('repository') or 'local')
                    number = str(item.get('number') or item.get('id') or line_no)
                    title = str(item.get('title') or f'Issue {number}')
                    body = str(item.get('body') or item.get('content') or '')
                    if not body.strip():
                        continue
                    records.append({'doc_type': 'other', 'source_ref': f'issue:{repository}#{number}',
                        'citation_ref': f'document:{repository}/issues/{number}#section=issue-{number}',
                        'title': title, 'content': f'{title}\n\n{body}',
                        'metadata': {'doc_type': 'other', 'sensitivity': str(item.get('sensitivity') or 'internal'),
                            'source_kind': 'issue', 'source_type': 'issue', 'repository': repository,
                            'issue_number': number, 'issue_state': item.get('state'),
                            'source_version': item.get('source_version'),
                            'updated_at': item.get('updated_at'), 'path': relative_path,
                            'file_name': path.name, 'file_ext': '.jsonl', 'status': item.get('status', 'active')}})
                continue
            if path.suffix.lower() == '.pdf':
                from pypdf import PdfReader
                pages = [(index + 1, page.extract_text() or '') for index, page in enumerate(PdfReader(str(path)).pages)]
            else:
                pages = [(1, path.read_text(encoding='utf-8', errors='replace'))]
            for page_no, raw in pages:
                text = raw.replace('\r\n', '\n').replace('\r', '\n').replace('\x0c', '\n').strip()
                if not text:
                    continue
                if path.suffix.lower() == '.py' and page_no == 1:
                    records.extend(_python_symbol_records(path.name, relative_path, text,
                        repository=repo, source_version=revision))
                    continue
                citation = f'document:{relative_path}#page={page_no}' if path.suffix.lower() == '.pdf' else f'document:{relative_path}#section=all'
                records.append({'doc_type': 'other', 'source_ref': f'file:{relative_path}:{page_no}',
                    'citation_ref': citation, 'title': path.name + (f' — trang {page_no}' if path.suffix.lower() == '.pdf' else ''),
                    'content': text, 'metadata': {'doc_type': 'other', 'sensitivity': 'internal',
                        'source_kind': 'code' if path.suffix.lower() in {'.py', '.sql', '.js', '.jsx', '.ts', '.tsx'} else 'local_file',
                        'source_type': 'code' if path.suffix.lower() in {'.py', '.sql', '.js', '.jsx', '.ts', '.tsx'} else 'document',
                        'file_name': path.name, 'path': relative_path,
                        'file_ext': path.suffix.lower(), 'page': page_no, 'repository': repo,
                        'source_version': revision if path.suffix.lower() in {'.py', '.sql', '.js', '.jsx', '.ts', '.tsx'} else None,
                        'status': 'active'}})
    return records


def _python_symbol_records(file_name: str, relative_path: str, source: str, *, repository=None, source_version=None) -> list[dict]:
    """Extract module preamble and top-level Python class/function units via AST."""
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return [{'doc_type': 'other', 'source_ref': f'file:{relative_path}:module',
            'citation_ref': f'document:{relative_path}#L1-L{len(source.splitlines())}',
            'title': f'{relative_path} :: module', 'content': source,
            'metadata': {'doc_type': 'other', 'sensitivity': 'internal', 'source_kind': 'code',
                'source_type': 'code', 'file_name': file_name, 'path': relative_path,
                'file_ext': '.py', 'symbol': 'module', 'line_start': 1,
                'repository': repository, 'source_version': source_version, 'status': 'active'}}]
    lines = source.splitlines()
    nodes = [node for node in tree.body if isinstance(node, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef))]
    records, cursor = [], 1
    units = []
    for node in nodes:
        start, end = node.lineno, getattr(node, 'end_lineno', node.lineno)
        if start > cursor:
            units.append(('module', cursor, start - 1))
        units.append((node.name, start, end))
        cursor = end + 1
    if cursor <= len(lines):
        units.append(('module', cursor, len(lines)))
    if not units:
        units = [('module', 1, len(lines))]
    symbol_counts = {}
    for symbol, start, end in units:
        content = '\n'.join(lines[start - 1:end]).strip()
        if not content:
            continue
        symbol_counts[symbol] = symbol_counts.get(symbol, 0) + 1
        symbol_ref = f'{symbol}-{symbol_counts[symbol]}' if symbol != 'module' else f'module-{start}'
        records.append({'doc_type': 'other', 'source_ref': f'file:{relative_path}:{symbol_ref}',
            'citation_ref': f'document:{relative_path}#L{start}-L{end}',
            'title': f'{relative_path} :: {symbol}', 'content': content,
            'metadata': {'doc_type': 'other', 'sensitivity': 'internal', 'source_kind': 'code',
                'source_type': 'code', 'file_name': file_name, 'path': relative_path,
                'file_ext': '.py', 'symbol': symbol, 'line_start': start, 'line_end': end,
                'repository': repository, 'source_version': source_version, 'status': 'active'}})
    return records


def _dictionary_notes(path):
    tables, columns = {}, {}
    table = None
    for line in path.read_text(encoding='utf-8').splitlines():
        heading = re.match(r'^## \d+\. (\w+) — (.+)$', line)
        if heading:
            table, title = heading.groups()
            tables[table] = title
        if table and line.startswith('| `'):
            name, _, key, meaning = (cell.strip() for cell in line.strip('|').split('|', 3))
            columns[table, name.strip('`')] = (key.replace('`', ''), meaning.replace('`', ''))
    return tables, columns


def database_schema_records(connect, dictionary_path: Path | None = None) -> list[dict]:
    """Read visible business schema comments and column metadata using a read-only role."""
    sql = '''SELECT c.table_name,c.column_name,c.data_type,c.is_nullable,c.column_default,
        col_description(format('%I.%I',c.table_schema,c.table_name)::regclass,c.ordinal_position) AS column_comment,
        obj_description(format('%I.%I',c.table_schema,c.table_name)::regclass) AS table_comment
      FROM information_schema.columns c
      WHERE c.table_schema='public' AND c.table_catalog=current_database()
      ORDER BY c.table_name,c.ordinal_position'''
    records = []
    titles, notes = _dictionary_notes(dictionary_path) if dictionary_path else ({}, {})
    protected = {name for group in load_policy()['classification'].values() for name in group}
    with connect() as conn:
        columns = conn.execute(sql).fetchall()
    table_keys = {}
    for col in columns:
        table, column = col['table_name'], col['column_name']
        sensitivity = 'restricted' if f'{table}.{column}' in protected else 'internal'
        key, reviewed = notes.get((table, column), ('—', ''))
        description = reviewed or col['column_comment'] or 'Chưa có mô tả nghiệp vụ.'
        table_description = col['table_comment'] or titles.get(table) or 'Chưa có mô tả bảng.'
        table_info = table_keys.setdefault(table, (table_description, []))
        if key != '—':
            table_info[1].append(f'{column} ({key})')
        content = (f'Bảng {table}: {table_description}\nCột {column}: {description}\n'
            f'Kiểu dữ liệu: {col["data_type"]}; khóa: {key}; nullable: {col["is_nullable"]}. '
            f'Phân loại: {"hạn chế" if sensitivity == "restricted" else "nội bộ"}.')
        records.append({'doc_type': 'column', 'source_ref': f'db-schema:{table}.{column}',
            'citation_ref': f'{table}.{column}', 'title': f'{table}.{column}', 'content': content,
            'metadata': {'doc_type': 'column', 'table': table, 'sensitivity': sensitivity,
                'source_kind': 'database_schema', 'source_type': 'column', 'column': column}})
    for table, (description, keys) in table_keys.items():
        title = titles.get(table, table)
        records.append({'doc_type': 'table', 'source_ref': f'db-schema:{table}',
            'citation_ref': f'document:schema#section={table}', 'title': f'{table} — {title}',
            'content': f'Bảng {table} ({title}). {description}\nKhóa và quan hệ: {", ".join(keys) or "chưa mô tả"}.',
            'metadata': {'doc_type': 'table', 'table': table,
                'sensitivity': 'restricted' if table == 'employees' else 'internal',
                'source_kind': 'database_schema', 'source_type': 'table', 'aliases': [title]}})
    return records

