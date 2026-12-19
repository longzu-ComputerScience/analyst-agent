"""Deterministic, structure-aware chunking shared by every UC-02 ingestion path."""
from pathlib import PurePosixPath

from langchain_core.documents import Document
from langchain_text_splitters import Language, MarkdownHeaderTextSplitter, RecursiveCharacterTextSplitter


def clean_text(text: str) -> str:
    """Normalize extraction noise without flattening headings, tables, or fenced code."""
    lines = [line.rstrip() for line in text.replace('\r\n', '\n').replace('\r', '\n').split('\n')]
    cleaned = []
    blank = False
    for line in lines:
        is_blank = not line.strip()
        if is_blank and blank:
            continue
        cleaned.append(line)
        blank = is_blank
    return '\n'.join(cleaned).strip()


def _split_markdown_section(section, metadata, splitter):
    """Split prose normally and repeat Markdown table headers in every table chunk."""
    lines = section.page_content.splitlines()
    pieces, prose = [], []

    def flush_prose():
        if prose:
            pieces.extend(splitter.create_documents(['\n'.join(prose)], metadatas=[metadata]))
            prose.clear()

    index = 0
    while index < len(lines):
        is_table = (index + 1 < len(lines) and '|' in lines[index]
            and '|' in lines[index + 1] and ('---' in lines[index + 1] or ':--' in lines[index + 1]))
        if not is_table:
            prose.append(lines[index])
            index += 1
            continue
        flush_prose()
        header = [lines[index], lines[index + 1]]
        index += 2
        rows = []
        while index < len(lines) and '|' in lines[index]:
            rows.append(lines[index])
            index += 1
        current = []
        for row in rows:
            candidate = '\n'.join([*header, *current, row])
            if current and len(candidate) > splitter._chunk_size:
                pieces.append(Document(page_content='\n'.join([*header, *current]), metadata=dict(metadata)))
                current = [current[-1], row]  # one-row overlap, with the header repeated
            else:
                current.append(row)
        if current:
            pieces.append(Document(page_content='\n'.join([*header, *current]), metadata=dict(metadata)))
    flush_prose()
    return pieces


def split_record(record: dict, *, chunk_size: int = 2000, chunk_overlap: int = 200) -> list[dict]:
    """Split Markdown by heading and Python by syntax; preserve source metadata."""
    content = clean_text(record['content'])
    if not content:
        return []
    metadata = dict(record.get('metadata') or {})
    metadata.setdefault('title', record.get('title', record.get('source_ref', '')))
    suffix = str(metadata.get('file_ext') or PurePosixPath(str(metadata.get('path') or metadata.get('file_name') or '')).suffix).lower()
    code_languages = {'.py': Language.PYTHON, '.js': Language.JS, '.jsx': Language.JS,
        '.ts': Language.TS, '.tsx': Language.TS}
    if suffix in code_languages:
        splitter = RecursiveCharacterTextSplitter.from_language(
            code_languages[suffix], chunk_size=chunk_size, chunk_overlap=chunk_overlap,
            add_start_index=True,
        )
        pieces = splitter.create_documents([content], metadatas=[metadata])
    elif suffix == '.sql':
        splitter = RecursiveCharacterTextSplitter(
            chunk_size=chunk_size, chunk_overlap=chunk_overlap,
            separators=['\nCREATE ', '\nALTER ', '\nWITH ', '\nINSERT ', '\nUPDATE ', '\nDELETE ', '\n\n', '\n', ' ', ''],
            add_start_index=True,
        )
        pieces = splitter.create_documents([content], metadatas=[metadata])
    else:
        markdown = MarkdownHeaderTextSplitter(
            headers_to_split_on=[('#', 'h1'), ('##', 'h2'), ('###', 'h3'), ('####', 'h4')],
            strip_headers=False,
        )
        sections = markdown.split_text(content)
        splitter = RecursiveCharacterTextSplitter(
            chunk_size=chunk_size, chunk_overlap=chunk_overlap,
            separators=['\n\n', '\n', '. ', ' ', ''], add_start_index=True,
        )
        pieces = []
        for section in sections:
            section_meta = {**metadata, **section.metadata}
            pieces.extend(_split_markdown_section(section, section_meta, splitter))
    output = []
    last_start = 0
    for ordinal, piece in enumerate(pieces):
        text = piece.page_content.strip()
        if not text:
            continue
        start = content.find(text, last_start)
        if start < 0:
            start = int(piece.metadata.get('start_index', last_start))
        end = start + len(text)
        last_start = max(start, end - chunk_overlap)
        source_line_offset = int(metadata.get('line_start', 1)) - 1
        start_line = source_line_offset + content.count('\n', 0, start) + 1
        end_line = source_line_offset + content.count('\n', 0, end) + 1
        chunk_meta = {**metadata, **piece.metadata, 'chunk_index': ordinal,
            'char_start': start, 'char_end': end, 'line_start': start_line, 'line_end': end_line}
        heading_path = ' > '.join(str(chunk_meta[key]) for key in ('h1', 'h2', 'h3', 'h4') if chunk_meta.get(key))
        if heading_path:
            chunk_meta['heading_path'] = heading_path
        chunk_meta.pop('start_index', None)
        output.append({'content': text, 'metadata': chunk_meta})
    return output


def embedding_text(content: str, metadata: dict) -> str:
    """Contextual Retrieval: embed a short, deterministic location prefix with the chunk."""
    location = metadata.get('heading_path') or ' > '.join(
        str(metadata[key]) for key in ('h1', 'h2', 'h3', 'h4') if metadata.get(key)
    )
    title = metadata.get('title') or metadata.get('file_name') or metadata.get('path')
    prefix = ' | '.join(str(value).strip() for value in (title, location) if value)
    return f'{prefix}\n\n{content}' if prefix else content
