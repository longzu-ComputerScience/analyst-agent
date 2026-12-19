"""Background indexer for versioned UC-02 knowledge documents."""
from uuid import uuid4

import psycopg
from langchain_openai import OpenAIEmbeddings
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
import json

from .chunking import embedding_text


class KnowledgeIndexWorker:
    def __init__(self, settings):
        self.settings = settings
        self.worker_id = 'rag-indexer-' + uuid4().hex
        embedding_options = settings.embedding_kwargs()
        self.model_id = embedding_options['model']
        self.dimension = embedding_options['dimensions']
        self.embeddings = OpenAIEmbeddings(**embedding_options)

    def connect(self):
        return psycopg.connect(**self.settings.rag_db_kwargs(writer=True), row_factory=dict_row)

    def claim(self):
        with self.connect() as conn:
            job = conn.execute('''SELECT j.id,j.document_id,j.source_version FROM index_jobs j
                JOIN documents d ON d.id=j.document_id
                WHERE (j.state='queued' AND j.available_at<=now()
                    OR j.state='claimed' AND j.lease_until<now())
                ORDER BY j.available_at,j.created_at,j.id
                FOR UPDATE OF j SKIP LOCKED LIMIT 1''').fetchone()
            if not job:
                return None
            return conn.execute('''UPDATE index_jobs SET state='claimed',claimed_by=%s,
                attempts=attempts+1,lease_until=now()+interval '5 minutes'
                WHERE id=%s RETURNING id,document_id,source_version,activation''',
                (self.worker_id, job['id'])).fetchone()

    def run_once(self):
        job = self.claim()
        if not job:
            return False
        try:
            with self.connect() as conn:
                doc = conn.execute('SELECT id,source_ref,version,metadata,title FROM documents WHERE id=%s',
                    (job['document_id'],)).fetchone()
                chunks = conn.execute('''SELECT id,ordinal,content,metadata FROM chunks
                    WHERE document_id=%s AND version=%s ORDER BY ordinal''',
                    (job['document_id'], job['source_version'])).fetchall()
                cached = {}
                if job['activation']:
                    cached = {row['chunk_id']: row['embedding'] for row in conn.execute('''
                        SELECT DISTINCT ON (e.chunk_id) e.chunk_id,e.embedding FROM embeddings e
                        JOIN knowledge_releases r ON r.version=e.knowledge_version
                        WHERE e.chunk_id=ANY(%s) AND e.model_id=%s AND e.dimension=%s
                          AND r.published_at IS NOT NULL
                        ORDER BY e.chunk_id,r.published_at DESC''',
                        ([chunk['id'] for chunk in chunks], self.model_id, self.dimension)).fetchall()}
            if not doc or doc['version'] != job['source_version'] or not chunks:
                raise ValueError('INDEX_SOURCE_MISSING')
            missing = [chunk for chunk in chunks if chunk['id'] not in cached]
            generated = self.embeddings.embed_documents([
                embedding_text(chunk['content'], chunk['metadata'] or {}) for chunk in missing]) if missing else []
            if len(generated) != len(missing) or any(len(vector) != self.dimension for vector in generated):
                raise ValueError('EMBEDDING_DIMENSION_MISMATCH')
            cached.update((chunk['id'], vector) for chunk, vector in zip(missing, generated))

            release = 'release_' + uuid4().hex
            with self.connect() as conn:
                # Serialize snapshot publication so concurrent jobs cannot publish releases
                # that each omit the other job's newly indexed document.
                conn.execute('SELECT pg_advisory_xact_lock(82024, 2)')
                claim = conn.execute('''SELECT id FROM index_jobs WHERE id=%s AND state='claimed'
                    AND claimed_by=%s FOR UPDATE''', (job['id'], self.worker_id)).fetchone()
                if not claim:
                    return True
                versions = conn.execute('''SELECT max(version) AS latest,
                    max(version) FILTER (WHERE active) AS active FROM documents WHERE source_ref=%s''',
                    (doc['source_ref'],)).fetchone()
                activation = job['activation']
                stale = (versions['latest'] != activation['latest_version'] or
                         versions['active'] != activation['active_version']) if activation else (
                             versions['active'] is not None and versions['active'] > doc['version'])
                if stale:
                    conn.execute('''UPDATE index_jobs SET state='cancelled', lease_until=NULL,
                        claimed_by=NULL, finished_at=now() WHERE id=%s''', (job['id'],))
                    return True
                previous = conn.execute("SELECT version FROM knowledge_releases WHERE state='published' ORDER BY published_at DESC LIMIT 1").fetchone()
                conn.execute("INSERT INTO knowledge_releases(version,state,source_schema_version,notes) VALUES(%s,'building','semantic-v1',%s)",
                    (release, f'Index document {doc["source_ref"]} v{doc["version"]}'))
                for chunk in chunks:
                    vector = cached[chunk['id']]
                    conn.execute(f'''INSERT INTO embeddings(chunk_id,model_id,dimension,embedding,embedding_vector,knowledge_version)
                        SELECT id,%s,%s,%s,%s::vector({self.dimension}),%s FROM chunks
                        WHERE document_id=%s AND version=%s AND ordinal=%s
                        ON CONFLICT(chunk_id,model_id,knowledge_version) DO UPDATE
                        SET dimension=EXCLUDED.dimension,embedding=EXCLUDED.embedding,embedding_vector=EXCLUDED.embedding_vector''',
                        (self.model_id, len(vector), Jsonb(vector), json.dumps(vector), release, doc['id'], doc['version'], chunk['ordinal']))
                if previous:
                    conn.execute('''INSERT INTO embeddings(chunk_id,model_id,dimension,embedding,embedding_vector,knowledge_version)
                        SELECT e.chunk_id,e.model_id,e.dimension,e.embedding,e.embedding_vector,%s
                        FROM embeddings e JOIN chunks c ON c.id=e.chunk_id
                        JOIN documents d ON d.id=c.document_id
                        WHERE e.knowledge_version=%s AND e.model_id=%s AND d.active AND d.source_ref<>%s
                        ON CONFLICT(chunk_id,model_id,knowledge_version) DO NOTHING''',
                        (release, previous['version'], self.model_id, doc['source_ref']))
                conn.execute('UPDATE documents SET active=false,updated_at=now() WHERE source_ref=%s AND active',
                    (doc['source_ref'],))
                conn.execute('UPDATE documents SET active=true,updated_at=now() WHERE id=%s', (doc['id'],))
                conn.execute("UPDATE knowledge_releases SET state='retired' WHERE state='published'")
                conn.execute("UPDATE knowledge_releases SET state='published',published_at=now() WHERE version=%s", (release,))
                conn.execute('''UPDATE index_jobs SET state='succeeded',lease_until=NULL,claimed_by=NULL,
                    finished_at=now(),error_safe=NULL,
                    activation=CASE WHEN activation IS NULL THEN NULL ELSE activation || jsonb_build_object('release',%s::text) END
                    WHERE id=%s''', (release, job['id']))
            return True
        except Exception:
            # Never persist provider errors, source text, credentials, or stack traces in job state.
            try:
                with self.connect() as conn:
                    conn.execute("UPDATE index_jobs SET state='failed',lease_until=NULL,claimed_by=NULL,finished_at=now(),error_safe=%s WHERE id=%s AND state='claimed' AND claimed_by=%s",
                        (Jsonb({'code': 'INDEX_FAILED', 'message': 'Không thể lập chỉ mục tài liệu.'}), job['id'], self.worker_id))
            except Exception:
                pass
            return True



def main():
    import logging
    import signal
    import time
    from analytics_backend.config import Settings
    if hasattr(signal, 'SIGBREAK'):
        signal.signal(signal.SIGBREAK, signal.default_int_handler)
    settings = Settings.read()
    logging.basicConfig(level=logging.INFO)
    logger = logging.getLogger('analytics.rag_indexer')
    logger.info('Knowledge Index Worker started; polling for index jobs.')
    worker = KnowledgeIndexWorker(settings)
    try:
        while True:
            try:
                if not worker.run_once():
                    time.sleep(2)
            except Exception as e:
                logger.error('Index job error: %s', e)
                time.sleep(5)
    except KeyboardInterrupt:
        logger.info('Knowledge Index Worker stopped.')


if __name__ == '__main__':
    main()
