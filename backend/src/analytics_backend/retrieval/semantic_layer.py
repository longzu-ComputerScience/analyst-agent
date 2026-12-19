"""Versioned LangChain ingestion and dense/sparse/RRF/Cross-Encoder retrieval for UC-02."""
from __future__ import annotations

import hashlib
import json
import re
import unicodedata
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from tempfile import NamedTemporaryFile
from time import sleep
from uuid import uuid4, uuid5, NAMESPACE_URL

from langchain_core.documents import Document
from langchain_openai import OpenAIEmbeddings
from openai import RateLimitError
from psycopg.types.json import Jsonb

from .chunking import embedding_text, split_record
from .query_transform import QueryTransformer
from .reranker import CrossEncoderReranker
from .lexical import insert_terms, lexical_text, token_frequency


@dataclass
class RetrievedKnowledge:
    knowledge_version: str | None
    chunks: list[dict]
    retrieval_mode: str = 'cascade'

    @property
    def context(self) -> str:
        return '\n\n'.join(f"[{item['citation_ref']}] {item['content']}" for item in self.chunks)


def reciprocal_rank_fusion(rank_lists: list[list[str]], *, k: int = 60) -> dict[str, float]:
    """Fuse heterogeneous dense and sparse rankings without adding unlike scores."""
    scores: dict[str, float] = {}
    for ranked in rank_lists:
        for rank, chunk_id in enumerate(ranked, start=1):
            scores[chunk_id] = scores.get(chunk_id, 0.0) + 1.0 / (k + rank)
    return scores


def _safe_citation(record: dict, ordinal: int, chunk_count: int, metadata: dict) -> str:
    citation = record.get('citation_ref', record['source_ref'])
    if metadata.get('path') and str(metadata.get('file_ext', '')).lower() == '.py':
        return f"document:{metadata['path']}#L{metadata['line_start']}-L{metadata['line_end']}"
    if metadata.get('path') and str(metadata.get('file_ext', '')).lower() in {'.md', '.markdown'} and chunk_count > 1:
        return f"document:{metadata['path']}#section=chunk-{ordinal + 1}"
    if citation.startswith('document:') and chunk_count > 1:
        if '#page=' in citation:
            return f'{citation}&part={ordinal + 1}'
        return f'{citation.split("#", 1)[0]}#part={ordinal + 1}'
    if metadata.get('path') and metadata.get('line_start'):
        return f"document:{metadata['path']}#L{metadata['line_start']}-L{metadata['line_end']}"
    return citation


def _sha256(text):
    return hashlib.sha256(text.encode('utf-8')).hexdigest()


def _normalized_words(value: str) -> list[str]:
    text = unicodedata.normalize('NFKD', value.casefold()).replace('đ', 'd')
    return re.findall(r'\w+', ''.join(char for char in text if not unicodedata.combining(char)))


def _contains_word_phrase(query_words: list[str], phrase: str) -> bool:
    phrase_words = _normalized_words(phrase)
    return bool(phrase_words) and any(
        query_words[index:index + len(phrase_words)] == phrase_words
        for index in range(len(query_words) - len(phrase_words) + 1))


class SemanticLayer:
    """Stores typed pgvector embeddings and retrieves only one published release."""

    def __init__(self, connect, settings, *, writer=False, pinned_release: str | None = None):
        self.connect, self.settings, self.writer = connect, settings, writer
        raw_pinned = pinned_release or settings.get('UC02_PINNED_RELEASE')
        self.pinned_release = raw_pinned if raw_pinned and raw_pinned != 'current' else None
        embedding_options = settings.embedding_kwargs(require_api_key=not writer)
        self.model_id = embedding_options['model']
        self.dimension = embedding_options['dimensions']
        self.embeddings = OpenAIEmbeddings(**embedding_options) if embedding_options['api_key'] else None
        endpoint = (embedding_options['base_url'] or 'https://api.openai.com/v1').rstrip('/')
        self.bundle_identity = {
            'format': 1, 'endpoint_hash': hashlib.sha256(endpoint.encode('utf-8')).hexdigest(),
            'model': self.model_id, 'dimension': self.dimension,
        }
        self._query_transformer = None

    def _resolve_release(self, conn) -> str | None:
        pinned = getattr(self, 'pinned_release', None)
        if pinned:
            row = conn.execute(
                "SELECT version FROM knowledge_releases WHERE version=%s AND state IN ('published', 'retired') LIMIT 1",
                (pinned,),
            ).fetchone()
            if not row:
                raise ValueError(f'Pinned knowledge release not found: {pinned}')
            return row['version']
        row = conn.execute(
            "SELECT version FROM knowledge_releases WHERE state='published' ORDER BY published_at DESC LIMIT 1"
        ).fetchone()
        return row['version'] if row else None

    def _transform_queries(self, query: str, *, enabled: bool) -> list[str]:
        if not enabled:
            return [query]
        if self.settings.get('UC02_QUERY_TRANSFORM_ENABLED', 'true').lower() != 'true':
            return [query]
        if self._query_transformer is None:
            try:
                self._query_transformer = _query_transformer(
                    self.settings.required('AGENT_API_KEY'),
                    self.settings.get('UC02_CHAT_MODEL') or self.settings.required('AGENT_MODEL'),
                    self.settings.get('UC02_CHAT_ENDPOINT') or self.settings.required('AGENT_ENDPOINT'))
            except Exception:
                return [query]
        return self._query_transformer.transform(query)

    def _prepare_sources(self, records):
        prepared = []
        for record in records:
            metadata = dict(record.get('metadata') or {})
            metadata.setdefault('doc_type', record['doc_type'])
            metadata.setdefault('sensitivity', 'internal')
            metadata.setdefault('title', record.get('title', record['source_ref']))
            metadata.setdefault('status', 'active')
            metadata.setdefault('source_type', metadata.get('source_kind', record['doc_type']))
            content = record['content'].strip()
            if not content:
                continue
            citation_ref = record.get('citation_ref', record['source_ref'])
            if not re.fullmatch(r'(?:METRIC_[A-Z0-9_]+|[A-Za-z_][A-Za-z0-9_]*\.[A-Za-z_][A-Za-z0-9_]*|business_events\.[A-Za-z0-9_-]{1,32}|document:[^#]+#(?:page=\d+(?:&part=\d+)?|part=\d+|section=[A-Za-z0-9_-]+|L\d+-L\d+))', citation_ref):
                raise ValueError('Knowledge source has an invalid citation reference.')
            metadata['citation_ref'] = citation_ref
            chunks = split_record({**record, 'content': content, 'metadata': metadata})
            if not chunks:
                continue
            prepared.append((record, metadata, content, citation_ref, chunks))
        if not prepared:
            raise ValueError('No non-empty knowledge chunks to index.')

        sources = {}
        for record, metadata, content, citation, chunks in prepared:
            source_ref = record['source_ref']
            if source_ref in sources:
                raise ValueError(f'Duplicate knowledge source: {source_ref}')
            documents = []
            for ordinal, chunk in enumerate(chunks):
                chunk_metadata = {**metadata, **chunk['metadata'],
                    'source_ref': source_ref, 'title': metadata['title'],
                    'citation_ref': _safe_citation({**record, 'citation_ref': citation}, ordinal, len(chunks), chunk['metadata'])}
                documents.append(Document(page_content=chunk['content'], metadata=chunk_metadata))
            payload = json.dumps({'content': content, 'metadata': metadata}, ensure_ascii=False, sort_keys=True)
            sources[source_ref] = (metadata, content, _sha256(payload), documents)
        return sources

    def _vectors(self, documents, cached):
        missing = {}
        for doc in documents:
            value = embedding_text(doc.page_content, doc.metadata)
            key = _sha256(value)
            if key not in cached:
                missing[key] = value
        if missing:
            if self.embeddings is None:
                raise ValueError('Set an embedding API key to index missing knowledge chunks.')
            items = list(missing.items())
            for offset in range(0, len(items), 24):
                batch = items[offset:offset + 24]
                texts = [value for _, value in batch]
                try:
                    vectors = self.embeddings.embed_documents(texts)
                except RateLimitError:
                    # Retry the rejected batch after the provider's minute window.
                    sleep(60)
                    vectors = self.embeddings.embed_documents(texts)
                if len(vectors) != len(batch) or any(not self._valid_vector(vector) for vector in vectors):
                    raise ValueError('Invalid embedding count, dimension or values for the UC-02 pgvector schema.')
                cached.update((key, vector) for (key, _), vector in zip(batch, vectors))

    def _valid_vector(self, vector):
        return (isinstance(vector, list) and len(vector) == self.dimension
                and all(type(value) in (int, float) and -3.402823466e38 <= value <= 3.402823466e38
                        for value in vector)
                and any(vector))

    def read_embedding_bundle(self, path):
        payload = json.loads(Path(path).read_text(encoding='utf-8'))
        if not isinstance(payload, dict) or any(payload.get(k) != v for k, v in self.bundle_identity.items()):
            return {}
        vectors = payload.get('vectors')
        if not isinstance(vectors, dict):
            raise ValueError('Invalid embedding bundle vectors.')
        return {key: vector for key, vector in vectors.items()
                if re.fullmatch('[0-9a-f]{64}', key) and self._valid_vector(vector)}

    def write_embedding_bundle(self, records, path):
        if not self.writer:
            raise PermissionError('Embedding bundle generation requires writer mode.')
        sources = self._prepare_sources(records)
        path = Path(path)
        documents = [doc for _, _, _, docs in sources.values() for doc in docs]
        compatible = self.read_embedding_bundle(path) if path.is_file() else {}
        keys = {_sha256(embedding_text(doc.page_content, doc.metadata)) for doc in documents}
        cached = {key: vector for key, vector in compatible.items() if key in keys}
        self._vectors(documents, cached)
        path.parent.mkdir(parents=True, exist_ok=True)
        with NamedTemporaryFile('w', encoding='utf-8', dir=path.parent, delete=False) as temporary:
            temporary_path = Path(temporary.name)
            try:
                json.dump({**self.bundle_identity, 'vectors': cached}, temporary, separators=(',', ':'))
                temporary.write('\n')
                temporary.close()
                temporary_path.replace(path)
            finally:
                temporary.close()
                temporary_path.unlink(missing_ok=True)
        return {'sources': len(sources), 'vectors': len(cached)}

    def ingest(self, records: list[dict], *, replace_source_prefixes: list[str] | None = None,
               bundle_path=None) -> dict:
        if not self.writer:
            raise PermissionError('Knowledge indexing requires the RAG writer role.')
        sources = self._prepare_sources(records)
        cached = self.read_embedding_bundle(bundle_path) if bundle_path else {}
        refs = list(sources)
        prefixes = [prefix + '%' for prefix in replace_source_prefixes or []]
        for _ in range(3):
            with self.connect() as conn:
                conn.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY')
                previous = self._published_release(conn)
                active = conn.execute('''SELECT d.id,d.source_ref,d.content_hash,
                    EXISTS(SELECT 1 FROM chunks c WHERE c.document_id=d.id)
                    AND NOT EXISTS(SELECT 1 FROM chunks c WHERE c.document_id=d.id AND NOT EXISTS(
                        SELECT 1 FROM embeddings e WHERE e.chunk_id=c.id AND e.model_id=%s
                          AND e.dimension=%s AND e.knowledge_version=%s)) AS indexed
                    FROM documents d WHERE d.active AND d.source_ref=ANY(%s)''',
                    (self.model_id, self.dimension, previous, refs)).fetchall()
                unchanged = {row['source_ref'] for row in active if row['indexed']
                             and row['content_hash'].strip() == sources[row['source_ref']][2]}
                changed = {ref: source for ref, source in sources.items() if ref not in unchanged}
                changed_ids = [row['id'] for row in active if row['source_ref'] in changed]
                if changed_ids:
                    rows = conn.execute('''SELECT c.content,c.metadata,e.embedding FROM chunks c
                        JOIN embeddings e ON e.chunk_id=c.id WHERE c.document_id=ANY(%s)
                          AND e.model_id=%s AND e.dimension=%s AND e.knowledge_version=%s''',
                        (changed_ids, self.model_id, self.dimension, previous)).fetchall()
                    for row in rows:
                        if self._valid_vector(row['embedding']):
                            key = _sha256(embedding_text(row['content'], row['metadata']))
                            cached[key] = row['embedding']

            self._vectors((doc for _, _, _, docs in changed.values() for doc in docs), cached)
            with self.connect() as conn:
                conn.execute('SELECT pg_advisory_xact_lock(82024, 2)')
                if previous != self._published_release(conn):
                    continue
                removed = conn.execute('''UPDATE documents SET active=false,updated_at=now()
                    WHERE active AND source_ref LIKE ANY(%s) AND source_ref<>ALL(%s)''',
                    (prefixes, refs)).rowcount if prefixes else 0
                if not changed and not removed:
                    return {'knowledge_version': previous, 'indexed': 0, 'unchanged': len(unchanged)}
                release = self._publish_sources(conn, previous, changed, cached, len(unchanged))
                return {'knowledge_version': release, 'indexed': len(changed), 'unchanged': len(unchanged)}
        raise RuntimeError('Knowledge changed during ingestion. Retry the same command.')

    @staticmethod
    def _published_release(conn):
        row = conn.execute("SELECT version FROM knowledge_releases WHERE state='published' ORDER BY published_at DESC LIMIT 1").fetchone()
        return row['version'] if row else None

    def _publish_sources(self, conn, previous, changed, cached, unchanged):
        release = 'release_' + uuid4().hex
        conn.execute("INSERT INTO knowledge_releases(version,state,source_schema_version) VALUES(%s,'building','semantic-v2')", (release,))
        for source_ref, (metadata, content, digest, docs) in changed.items():
            latest = conn.execute('SELECT max(version) AS version FROM documents WHERE source_ref=%s',
                                  (source_ref,)).fetchone()
            version = (latest['version'] or 0) + 1
            conn.execute('UPDATE documents SET active=false,updated_at=now() WHERE source_ref=%s AND active', (source_ref,))
            doc = conn.execute('''INSERT INTO documents(doc_type,source_ref,content_hash,version,title,metadata,source_content)
                VALUES(%s,%s,%s,%s,%s,%s,%s) RETURNING id''',
                (metadata['doc_type'], source_ref, digest, version, metadata['title'], Jsonb(metadata), content)).fetchone()
            for ordinal, chunk_doc in enumerate(docs):
                chunk_metadata = dict(chunk_doc.metadata)
                vector = cached[_sha256(embedding_text(chunk_doc.page_content, chunk_metadata))]
                chunk_id = uuid5(NAMESPACE_URL, f'uc02:{source_ref}:{version}:{ordinal}')
                chunk_metadata.update({'chunk_id': str(chunk_id), 'doc_id': str(doc['id']),
                    'document_version': version, 'status': 'active'})
                conn.execute('''INSERT INTO chunks(id,document_id,ordinal,content,metadata,version)
                    VALUES(%s,%s,%s,%s,%s,%s)''',
                    (chunk_id, doc['id'], ordinal, chunk_doc.page_content, Jsonb(chunk_metadata), version))
                insert_terms(conn, chunk_id, lexical_text(chunk_doc.page_content, chunk_metadata))
                conn.execute(f'''INSERT INTO embeddings(chunk_id,model_id,dimension,embedding,embedding_vector,knowledge_version)
                    VALUES(%s,%s,%s,%s,%s::vector({self.dimension}),%s)''',
                    (chunk_id, self.model_id, len(vector), Jsonb(vector), json.dumps(vector), release))
            conn.execute("INSERT INTO index_jobs(document_id,state,source_version,finished_at) VALUES(%s,'succeeded',%s,now())", (doc['id'], version))
        if previous:
            conn.execute('''INSERT INTO embeddings(chunk_id,model_id,dimension,embedding,embedding_vector,knowledge_version)
                SELECT e.chunk_id,e.model_id,e.dimension,e.embedding,e.embedding_vector,%s
                FROM embeddings e JOIN chunks c ON c.id=e.chunk_id JOIN documents d ON d.id=c.document_id
                WHERE e.knowledge_version=%s AND e.model_id=%s AND d.active
                ON CONFLICT(chunk_id,model_id,knowledge_version) DO NOTHING''',
                (release, previous, self.model_id))
        conn.execute("UPDATE knowledge_releases SET state='retired' WHERE state='published'")
        conn.execute("UPDATE knowledge_releases SET state='published',published_at=now(),notes=%s WHERE version=%s",
            (f'Indexed {len(changed)} changed sources; {unchanged} unchanged', release))
        return release

    def retrieve_exact_metrics(self, query: str, *, top_k=3, role='marketing_analyst') -> RetrievedKnowledge:
        """Find indexed metric definitions by exact alias before embedding-based retrieval."""
        query_words = _normalized_words(query)
        if not query_words:
            return RetrievedKnowledge(None, [], 'exact_alias')

        sensitivities = ['public', 'internal']
        if role in ('hr_staff', 'data_admin'):
            sensitivities.append('restricted')
        historical = any(term in query.casefold() for term in (
            'lịch sử', 'trước đây', 'phiên bản cũ', 'deprecated', 'superseded'))

        with self.connect() as conn:
            conn.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY')
            release_id = self._resolve_release(conn)
            if not release_id:
                return RetrievedKnowledge(None, [], 'exact_alias')
            rows = conn.execute('''SELECT c.id AS chunk_id,c.document_id,c.content,c.metadata,d.version,d.source_ref
                FROM chunks c JOIN documents d ON d.id=c.document_id
                JOIN embeddings e ON e.chunk_id=c.id AND e.model_id=%s AND e.knowledge_version=%s
                WHERE d.active AND d.doc_type='metric'
                  AND coalesce(c.metadata->>'sensitivity','internal') = ANY(%s)
                  AND (coalesce(c.metadata->>'status','active')='active'
                       OR (%s AND c.metadata->>'status' IN ('deprecated','superseded')))
                ORDER BY d.source_ref,c.ordinal''',
                (self.model_id, release_id, sensitivities, historical)).fetchall()

        matches = []
        seen_documents = set()
        for row in rows:
            metadata = row['metadata'] or {}
            aliases = metadata.get('aliases') or []
            if not isinstance(aliases, list):
                aliases = [aliases]
            phrases = [str(metadata.get('metric_name') or ''), *(str(alias) for alias in aliases)]
            matched_lengths = [len(_normalized_words(phrase)) for phrase in phrases
                               if _contains_word_phrase(query_words, phrase)]
            document_id = str(row['document_id'])
            if not matched_lengths or document_id in seen_documents:
                continue
            seen_documents.add(document_id)
            matches.append((max(matched_lengths), row))

        matches.sort(key=lambda item: (-item[0], str(item[1]['source_ref'])))
        chunks = []
        for length, row in matches[:top_k]:
            metadata = row['metadata'] or {}
            chunks.append({
                'chunk_id': str(row['chunk_id']),
                'document_id': str(row['document_id']),
                'content': row['content'],
                'metadata': metadata,
                'version': row['version'],
                'knowledge_version': release_id,
                'score': float(length),
                'citation_ref': metadata.get('citation_ref', row['source_ref']),
            })
        return RetrievedKnowledge(release_id, chunks, 'exact_alias')

    def indexed_events(self, release_id, start, end, region):
        with self.connect() as conn:
            rows = conn.execute("""SELECT DISTINCT c.metadata->>'event_id' AS id,
                    c.metadata->>'event_date' AS day, c.metadata->>'region_id' AS region
                FROM chunks c JOIN documents d ON c.document_id=d.id
                JOIN embeddings e ON e.chunk_id=c.id AND e.model_id=%s AND e.knowledge_version=%s
                WHERE d.active AND d.doc_type='event' AND starts_with(d.source_ref, 'business_event:')
                  AND c.metadata->>'sensitivity' IN ('public','internal')
                  AND c.metadata->>'event_date'>=%s AND c.metadata->>'event_date'<%s
                  AND (%s::text IS NULL OR c.metadata->>'region_id'=%s)""",
                (self.model_id, release_id, start, end, region, region)).fetchall()
        return {(row['id'], row['day'], row['region']) for row in rows}

    def retrieve(self, query: str, *, top_k=5, role='marketing_analyst', strategy=None, source_type='any', event_filter=None) -> RetrievedKnowledge:
        if strategy is None:
            strategy = self.settings.get('UC02_RETRIEVAL_STRATEGY', 'vector')
        if strategy not in {'vector', 'structured', 'hybrid', 'cascade'}:
            raise ValueError('Unknown UC-02 retrieval strategy.')
        if source_type not in {'any', 'document', 'code', 'issue', 'metric', 'join_rule', 'column', 'table', 'event'}:
            raise ValueError('Unknown UC-02 source type.')
        if (source_type == 'event') != (event_filter is not None):
            raise ValueError('Event retrieval requires a date and scope filter.')
        source_filter = """AND ((%s = 'any' AND NOT starts_with(d.source_ref, 'business_event:'))
                                OR (%s <> 'any' AND c.metadata->>'source_type' = %s))"""
        source_params = (source_type,) * 3
        if event_filter is not None:
            start, end, region = event_filter
            source_filter += """ AND d.doc_type='event' AND starts_with(d.source_ref, 'business_event:')
                AND c.metadata->>'event_date' >= %s AND c.metadata->>'event_date' < %s
                AND (%s::text IS NULL OR c.metadata->>'region_id' = %s)"""
            source_params += (start, end, region, region)
        query_variants = self._transform_queries(query, enabled=strategy == 'cascade')
        vectors = self.embeddings.embed_documents(query_variants)
        if any(len(vector) != self.dimension for vector in vectors):
            raise ValueError('Query embedding dimension differs from the indexed UC-02 model.')
        sensitivities = ['public', 'internal']
        if role in ('hr_staff', 'data_admin'):
            sensitivities.append('restricted')
        historical = any(term in query.casefold() for term in ('lịch sử', 'trước đây', 'phiên bản cũ', 'deprecated', 'superseded'))
        candidate_k = int(self.settings.get('UC02_CANDIDATE_K', 50))
        dense_lists, sparse_lists, row_by_id = [], [], {}
        with self.connect() as conn:
            conn.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY')
            release_id = self._resolve_release(conn)
            if not release_id:
                return RetrievedKnowledge(None, [])
            for vector in vectors:
                literal = json.dumps(vector, separators=(',', ':'))
                conn.execute("SET LOCAL hnsw.iterative_scan='strict_order'")
                dense = conn.execute(f'''SELECT c.id AS chunk_id,c.document_id,c.content,c.metadata,d.version,d.source_ref,
                        1-(e.embedding_vector <=> %s::vector({self.dimension})) AS similarity
                    FROM embeddings e JOIN chunks c ON c.id=e.chunk_id JOIN documents d ON d.id=c.document_id
                    WHERE e.model_id=%s AND e.knowledge_version=%s AND d.active
                      AND coalesce(c.metadata->>'sensitivity','internal') = ANY(%s)
                      {source_filter}
                      AND (coalesce(c.metadata->>'status','active')='active'
                           OR (%s AND c.metadata->>'status' IN ('deprecated','superseded')))
                    ORDER BY e.embedding_vector <=> %s::vector({self.dimension}) LIMIT %s''',
                    (literal, self.model_id, release_id, sensitivities, *source_params,
                     historical, literal, candidate_k)).fetchall()
                minimum = float(self.settings.get('SEMANTIC_MIN_SCORE', 0.42))
                dense = [row for row in dense if row['similarity'] >= minimum]
                for row in dense:
                    row['dense_similarity'] = float(row['similarity'])
                dense_lists.append([str(row['chunk_id']) for row in dense])
                row_by_id.update({str(row['chunk_id']): row for row in dense})

            if strategy in {'hybrid', 'cascade'}:
                for variant in query_variants:
                    query_terms = list(token_frequency(variant))
                    if not query_terms:
                        sparse = []
                    else:
                        sparse = conn.execute(f'''WITH visible AS MATERIALIZED (
                            SELECT c.id AS chunk_id,c.document_id,c.content,c.metadata,d.version,d.source_ref,
                                COALESCE(l.doc_len,0)::float8 AS doc_len
                            FROM chunks c JOIN documents d ON d.id=c.document_id
                            JOIN embeddings e ON e.chunk_id=c.id AND e.model_id=%s AND e.knowledge_version=%s
                            LEFT JOIN (SELECT chunk_id,sum(tf)::float8 AS doc_len FROM chunk_terms GROUP BY chunk_id) l ON l.chunk_id=c.id
                            WHERE d.active AND coalesce(c.metadata->>'sensitivity','internal') = ANY(%s)
                              {source_filter}
                              AND (coalesce(c.metadata->>'status','active')='active'
                                   OR (%s AND c.metadata->>'status' IN ('deprecated','superseded')))
                        ), corpus AS (
                            SELECT count(*)::float8 AS n,greatest(coalesce(avg(doc_len),1),1) AS avgdl FROM visible
                        ), df AS (
                            SELECT ct.term,count(*)::float8 AS df FROM chunk_terms ct
                            JOIN visible v ON v.chunk_id=ct.chunk_id
                            WHERE ct.term=ANY(%s) GROUP BY ct.term
                        ), scored AS (
                            SELECT v.chunk_id,v.document_id,v.content,v.metadata,v.version,v.source_ref,
                              sum(ln(1+(corpus.n-df.df+0.5)/(df.df+0.5))
                                * (ct.tf*2.2)/(ct.tf+1.2*(0.25+0.75*v.doc_len/corpus.avgdl))) AS lexical_score
                            FROM visible v JOIN chunk_terms ct ON ct.chunk_id=v.chunk_id
                            JOIN df ON df.term=ct.term CROSS JOIN corpus
                            GROUP BY v.chunk_id,v.document_id,v.content,v.metadata,v.version,v.source_ref,corpus.n,corpus.avgdl
                        ) SELECT * FROM scored ORDER BY lexical_score DESC LIMIT %s''',
                            (self.model_id, release_id, sensitivities, *source_params,
                             historical, query_terms, candidate_k)).fetchall()
                    sparse_lists.append([str(row['chunk_id']) for row in sparse])
                    row_by_id.update({str(row['chunk_id']): row for row in sparse})

        if strategy in {'hybrid', 'cascade'}:
            rank_lists = dense_lists + sparse_lists
            scores = reciprocal_rank_fusion(rank_lists, k=60)
        else:
            scores = {}
            for ranked in dense_lists:
                for rank, chunk_id in enumerate(ranked, 1):
                    scores[chunk_id] = scores.get(chunk_id, 0.0) + 1.0 / rank

        if strategy in {'structured', 'hybrid', 'cascade'}:
            hybrid_rank = sorted(scores, key=scores.get, reverse=True)
            normalized_query = ' '.join(query.casefold().split())
            def exact_match(chunk_id):
                metadata = row_by_id[chunk_id]['metadata'] or {}
                terms = [str(alias).strip().casefold() for alias in metadata.get('aliases', [])]
                metric = str(metadata.get('metric_name') or '').strip().casefold()
                return any(term and term in normalized_query for term in [*terms, metric])
            has_exact = any(exact_match(cid) for cid in row_by_id)
            hybrid_dense_min = float(self.settings.get('UC02_HYBRID_DENSE_MIN_SCORE', 0.685))
            has_strong_dense = any(
                float(row_by_id[cid].get('dense_similarity', 0.0)) >= hybrid_dense_min
                for cid in row_by_id
            )
            if strategy == 'hybrid' and source_type != 'event' and not has_strong_dense and not has_exact:
                return RetrievedKnowledge(release_id, [], strategy)
            if strategy == 'cascade' and not any(dense_lists) and not has_exact:
                return RetrievedKnowledge(release_id, [], strategy)
            exact_rank = sorted(row_by_id, key=lambda chunk_id: (
                0 if exact_match(chunk_id) else 1, -scores.get(chunk_id, 0.0)))
            scores = reciprocal_rank_fusion([exact_rank, hybrid_rank], k=60)

        ranked_ids = sorted(scores, key=scores.get, reverse=True)
        candidates = []
        for chunk_id in ranked_ids[:max(candidate_k, top_k)]:
            row = row_by_id[chunk_id]
            metadata = row['metadata'] or {}
            candidates.append({'chunk_id': chunk_id, 'document_id': str(row['document_id']),
                'content': row['content'], 'metadata': metadata, 'version': row['version'],
                'knowledge_version': release_id, 'score': scores[chunk_id],
                'citation_ref': metadata.get('citation_ref', row['source_ref'])})

        if source_type == 'event':
            distinct = {}
            for candidate in candidates:
                eid = candidate['metadata'].get('event_id')
                if eid:
                    distinct.setdefault(eid, candidate)
            candidates = list(distinct.values())

        actual_mode = strategy
        if strategy == 'cascade' and candidates:
            try:
                candidates = _reranker(
                    self.settings.get('UC02_RERANKER_MODEL', 'cross-encoder/mmarco-mMiniLMv2-L12-H384-v1')
                ).rerank(query, candidates, top_n=top_k,
                    min_score=float(self.settings.get('UC02_RERANK_MIN_SCORE', 0.5)))
            except Exception:
                # Keep hybrid results available when a model cache/provider is temporarily absent.
                candidates = candidates[:top_k]
                actual_mode = 'hybrid_fallback'
        else:
            candidates = candidates[:top_k]
        return RetrievedKnowledge(release_id, candidates, actual_mode)


@lru_cache(maxsize=8)
def _query_transformer(api_key: str, model: str, endpoint: str) -> QueryTransformer:
    from .query_transform import QueryTransformer
    class _Settings:
        def required(self, key):
            return api_key
        def get(self, key, default=None):
            return {'UC02_CHAT_MODEL': model, 'UC02_CHAT_ENDPOINT': endpoint}.get(key, default)
    return QueryTransformer(_Settings())


@lru_cache(maxsize=3)
def _reranker(model_name: str) -> CrossEncoderReranker:
    return CrossEncoderReranker(model_name)
