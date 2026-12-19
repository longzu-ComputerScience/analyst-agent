"""Tokenization shared by the persisted inverted index and BM25 query stage."""
import re
from collections import Counter


def token_frequency(text: str) -> Counter[str]:
    # Unicode-aware and deterministic; retain underscores and punctuation inside IDs.
    return Counter(token for token in re.findall(r'[\w]+', text.casefold(), flags=re.UNICODE)
        if len(token) > 1)


def insert_terms(conn, chunk_id, text: str) -> None:
    terms = token_frequency(text)
    if terms:
        with conn.cursor() as cur:
            cur.executemany('INSERT INTO chunk_terms(chunk_id,term,tf) VALUES(%s,%s,%s)',
                [(chunk_id, term, frequency) for term, frequency in terms.items()])


def lexical_text(content: str, metadata: dict) -> str:
    aliases = metadata.get('aliases') or []
    return ' '.join([content, str(metadata.get('title') or ''),
        str(metadata.get('citation_ref') or ''), *(str(alias) for alias in aliases)])
