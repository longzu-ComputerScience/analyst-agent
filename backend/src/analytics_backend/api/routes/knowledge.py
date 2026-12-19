import hashlib
import json
import re
from uuid import UUID

import psycopg
from fastapi import APIRouter, Depends, Query, Request
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from analytics_backend.agents.business_report.events import event_record
from analytics_db_tools.database.connection import ReadOnlyDatabase

from analytics_backend.api.dependencies import get_user
from analytics_backend.schemas.knowledge import KnowledgeActivationInput, KnowledgeDocumentInput, KnowledgeJobOutput
from analytics_backend.services.errors import ApiError, not_found
from analytics_backend.retrieval.chunking import split_record
from analytics_backend.retrieval.lexical import insert_terms, lexical_text

router = APIRouter()
CITATION_RE = re.compile(r'^(?:METRIC_[A-Z0-9_]+|[A-Za-z_][A-Za-z0-9_]*\.[A-Za-z_][A-Za-z0-9_]*|document:[^#]+#(?:page=\d+(?:&part=\d+)?|part=\d+|section=[A-Za-z0-9_-]+|L\d+-L\d+))$')


def _require_writer(user):
    if user['role'] != 'data_admin' and 'knowledge:write' not in user['scopes']:
        raise ApiError(403, 'PERMISSION_DENIED', 'Bạn không có quyền quản trị kho tri thức.')


def _require_editable_document(doc_type, source_ref=''):
    if doc_type in {'table', 'column'} or source_ref.startswith('db-schema:'):
        raise ApiError(403, 'KNOWLEDGE_READ_ONLY',
                       'Tài liệu bảng và cột chỉ dùng để tra cứu. Hãy cập nhật từ nguồn schema.')


def _require_uc02(request):
    if not request.app.state.settings.uc02_enabled:
        raise ApiError(503, 'FEATURE_DISABLED', 'Chức năng kho tri thức (UC-02) hiện đang tạm tắt theo cấu hình hệ thống.')


def _connection(request, *, writer=True):
    _require_uc02(request)
    return psycopg.connect(**request.app.state.settings.rag_db_kwargs(writer=writer), row_factory=dict_row)


def _metadata(body):
    return {'doc_type': body.doc_type, 'title': body.title.strip(), 'citation_ref': body.citation_ref.strip(),
            'metric_name': body.title.strip() if body.doc_type == 'metric' else None,
            'aliases': [alias.strip() for alias in body.aliases if alias.strip()], 'sensitivity': 'internal',
            'source_type': body.doc_type,
            'status': body.status}


def _validate_body(body):
    citation = body.citation_ref.strip()
    if not CITATION_RE.fullmatch(citation):
        raise ApiError(422, 'KNOWLEDGE_VALIDATION_FAILED', 'Citation cần là METRIC_ID, table.column hoặc tham chiếu trang tài liệu.')
    if body.doc_type == 'metric' and not citation.startswith('METRIC_'):
        raise ApiError(422, 'KNOWLEDGE_VALIDATION_FAILED', 'Metric phải có citation dạng METRIC_ID.')
    if len({alias.casefold() for alias in body.aliases}) != len(body.aliases):
        raise ApiError(422, 'KNOWLEDGE_VALIDATION_FAILED', 'Alias bị trùng.')


def _content_hash(content, metadata):
    serialized = json.dumps({'content': content.strip(), 'metadata': metadata}, ensure_ascii=False, sort_keys=True)
    return hashlib.sha256(serialized.encode('utf-8')).hexdigest()


def _enqueue(conn, document_id, version):
    return conn.execute('''INSERT INTO index_jobs(document_id,source_version,state)
        VALUES(%s,%s,'queued') RETURNING id''', (document_id, version)).fetchone()['id']


def _insert_chunks(conn, document_id, version, body, metadata):
    records = split_record({'content': body.content, 'source_ref': str(document_id), 'title': body.title,
        'metadata': metadata, 'doc_type': body.doc_type}, chunk_size=2000, chunk_overlap=200)
    for ordinal, item in enumerate(records):
        chunk_metadata = {**metadata, **item['metadata'], 'document_version': version, 'status': 'active'}
        chunk = conn.execute('''INSERT INTO chunks(document_id,ordinal,content,metadata,version)
            VALUES(%s,%s,%s,%s,%s) RETURNING id''',
            (document_id, ordinal, item['content'], Jsonb(chunk_metadata), version)).fetchone()
        chunk_metadata['chunk_id'] = str(chunk['id'])
        chunk_metadata['doc_id'] = str(document_id)
        conn.execute('UPDATE chunks SET metadata=%s WHERE id=%s', (Jsonb(chunk_metadata), chunk['id']))
        insert_terms(conn, chunk['id'], lexical_text(item['content'], chunk_metadata))


@router.get('/knowledge/documents')
def list_documents(request: Request, user=Depends(get_user), q: str | None = Query(default=None, max_length=200),
                   doc_type: str | None = None):
    _require_writer(user)
    if doc_type and doc_type not in {'table', 'column', 'metric', 'join_rule', 'example', 'event', 'other'}:
        raise ApiError(422, 'KNOWLEDGE_VALIDATION_FAILED', 'Loại tài liệu không hợp lệ.')
    with _connection(request) as conn:
        rows = conn.execute('''WITH latest AS (
              SELECT DISTINCT ON (source_ref) * FROM documents ORDER BY source_ref,version DESC
            ), release AS (
              SELECT version FROM knowledge_releases WHERE state='published' ORDER BY published_at DESC LIMIT 1
            )
            SELECT d.id,d.title,d.doc_type,d.source_ref,d.version,d.metadata,d.source_content,d.updated_at,
              (SELECT j.state FROM index_jobs j WHERE j.document_id=d.id AND j.activation IS NULL
                ORDER BY j.created_at DESC,j.id DESC LIMIT 1) AS index_state,
              activation.state AS activation_state,activation.source_version AS activation_version,
              (SELECT active.version::text FROM documents active, release r
                WHERE active.source_ref=d.source_ref AND active.active
                  AND EXISTS(SELECT 1 FROM chunks c WHERE c.document_id=active.id)
                  AND NOT EXISTS(SELECT 1 FROM chunks c WHERE c.document_id=active.id AND NOT EXISTS(
                    SELECT 1 FROM embeddings e WHERE e.chunk_id=c.id AND e.knowledge_version=r.version
                      AND e.model_id=%s AND e.dimension=%s))
                ORDER BY active.version DESC LIMIT 1) AS indexed_version
            FROM latest d
            LEFT JOIN LATERAL (SELECT j.state,j.source_version FROM index_jobs j
                JOIN documents target ON target.id=j.document_id
                WHERE target.source_ref=d.source_ref AND j.activation IS NOT NULL
                  AND (j.activation->>'latest_version')::int=d.version
                ORDER BY j.created_at DESC,j.id DESC LIMIT 1) activation ON true
            WHERE NOT starts_with(d.source_ref, 'business_event:')
              AND (%s::text IS NULL OR d.doc_type=%s)
              AND (%s::text IS NULL OR d.title ILIKE %s OR d.content_hash ILIKE %s
                   OR EXISTS(SELECT 1 FROM chunks c WHERE c.document_id=d.id AND c.content ILIKE %s))
            ORDER BY d.updated_at DESC,d.id''',
            (request.app.state.settings.embedding_model_id, request.app.state.settings.embedding_dimensions, doc_type, doc_type, q, f'%{q}%' if q else None, f'%{q}%' if q else None, f'%{q}%' if q else None)).fetchall()
    return [{'id': str(row['id']), 'title': row['title'] or row['source_ref'], 'doc_type': row['doc_type'],
        'content': row['source_content'] if row['source_content'] is not None else _latest_content(row, request),
        'citation_ref': (row['metadata'] or {}).get('citation_ref') or row['source_ref'],
        'aliases': (row['metadata'] or {}).get('aliases', []), 'status': (row['metadata'] or {}).get('status', 'active'), 'version': str(row['version']),
        'indexed_version': row['indexed_version'], 'index_state': row['index_state'],
        'activation_state': row['activation_state'], 'activation_version': row['activation_version'],
        'updated_at': row['updated_at'].isoformat() if row['updated_at'] else None} for row in rows]


def _latest_content(row, request):
    with _connection(request) as conn:
        content = conn.execute('''SELECT string_agg(content,E'\n\n' ORDER BY ordinal) AS content FROM chunks WHERE document_id=%s''',
            (row['id'],)).fetchone()
    return content['content'] or ''


def _version_rows(conn, document_id, *, lock=False):
    if lock:
        conn.execute('SELECT pg_advisory_xact_lock(82024, 2)')
    rows = conn.execute('''SELECT d.*,
        EXISTS(SELECT 1 FROM chunks c JOIN embeddings e ON e.chunk_id=c.id
          JOIN knowledge_releases r ON r.version=e.knowledge_version
          WHERE c.document_id=d.id AND r.published_at IS NOT NULL) AS was_published
        FROM documents d WHERE d.source_ref=(SELECT source_ref FROM documents WHERE id=%s)
          AND NOT starts_with(d.source_ref,'business_event:') ORDER BY d.version DESC''',
        (document_id,)).fetchall()
    if not rows:
        raise not_found()
    return rows


@router.get('/knowledge/documents/{document_id}/history')
def document_history(document_id: UUID, request: Request, user=Depends(get_user)):
    _require_writer(user)
    with _connection(request, writer=False) as conn:
        conn.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY')
        rows = _version_rows(conn, document_id)
        activity = conn.execute('''SELECT j.state,j.created_at,j.finished_at,j.activation,j.source_version
            FROM index_jobs j JOIN documents d ON d.id=j.document_id
            WHERE d.source_ref=%s AND j.activation IS NOT NULL ORDER BY j.created_at DESC,j.id DESC''',
            (rows[0]['source_ref'],)).fetchall()
        versions = []
        for row in rows:
            content = row['source_content']
            if content is None:
                content = conn.execute('''SELECT string_agg(content,E'\n\n' ORDER BY ordinal) AS content
                    FROM chunks WHERE document_id=%s''', (row['id'],)).fetchone()['content'] or ''
            meta = row['metadata'] or {}
            versions.append(dict(id=row['id'], version=str(row['version']), doc_type=row['doc_type'],
                title=row['title'] or row['source_ref'], content=content, aliases=meta.get('aliases', []),
                citation_ref=meta.get('citation_ref') or row['source_ref'], status=meta.get('status', 'active'),
                active=row['active'], was_published=row['was_published'], created_at=row['created_at'],
                based_on_version=row['based_on_version']))
    return {'versions': versions, 'activations': [
        {**row['activation'], 'state': row['state'], 'target_version': row['source_version'],
         'created_at': row['created_at'], 'finished_at': row['finished_at']} for row in activity]}


@router.post('/knowledge/documents/{document_id}/activate', status_code=202)
def activate_document(document_id: UUID, body: KnowledgeActivationInput, request: Request,
                      user=Depends(get_user)):
    _require_writer(user)
    reason = body.reason.strip()
    if not reason:
        raise ApiError(422, 'KNOWLEDGE_VALIDATION_FAILED', 'Vui lòng nhập lý do chuyển phiên bản.')
    with _connection(request) as conn:
        rows = _version_rows(conn, document_id, lock=True)
        latest = rows[0]
        target = next(row for row in rows if row['id'] == document_id)
        _require_editable_document(latest['doc_type'], latest['source_ref'])
        _require_editable_document(target['doc_type'], target['source_ref'])
        active = next((row['version'] for row in rows if row['active']), None)
        if latest['version'] != body.latest_version or active != body.active_version:
            raise ApiError(409, 'VERSION_CONFLICT', 'Phiên bản đã thay đổi. Hãy tải lại lịch sử.')
        if target['active']:
            return KnowledgeJobOutput(index_job_id='', state='succeeded')
        if not target['was_published'] or target['metadata'].get('status') == 'wontfix':
            raise ApiError(422, 'KNOWLEDGE_VALIDATION_FAILED', 'Phiên bản này không đủ điều kiện dùng lại.')
        pending = _pending_document_job(conn, latest['source_ref'])
        if pending:
            if pending['document_id'] == document_id and pending['activation'] is not None:
                return KnowledgeJobOutput(index_job_id=str(pending['id']), state=pending['state'])
            raise ApiError(409, 'INDEX_IN_PROGRESS', 'Tài liệu đang được lập chỉ mục hoặc chuyển phiên bản.')
        job = conn.execute('''INSERT INTO index_jobs(document_id,source_version,state,activation)
            VALUES(%s,%s,'queued',%s) RETURNING id''', (document_id, target['version'], Jsonb({
                'latest_version': body.latest_version, 'active_version': body.active_version,
                'actor_id': str(user['id']), 'actor_name': user.get('display_name'), 'reason': reason}))).fetchone()
    return KnowledgeJobOutput(index_job_id=str(job['id']), state='queued')


def _pending_document_job(conn, source_ref):
    return conn.execute('''SELECT j.id,j.document_id,j.state,j.activation FROM index_jobs j
        JOIN documents d ON d.id=j.document_id WHERE d.source_ref=%s AND j.state IN ('queued','claimed')
        ORDER BY j.created_at DESC,j.id DESC LIMIT 1''', (source_ref,)).fetchone()


@router.post('/knowledge/documents', status_code=201)
def create_document(body: KnowledgeDocumentInput, request: Request, user=Depends(get_user)):
    _require_writer(user)
    _require_editable_document(body.doc_type)
    _validate_body(body)
    metadata = _metadata(body)
    source_ref = 'manual:' + body.citation_ref.strip()
    digest = _content_hash(body.content, metadata)
    with _connection(request) as conn:
        current = conn.execute('SELECT id,version,content_hash FROM documents WHERE source_ref=%s ORDER BY version DESC LIMIT 1', (source_ref,)).fetchone()
        if current:
            if current['content_hash'].strip() == digest:
                job = conn.execute('SELECT id FROM index_jobs WHERE document_id=%s ORDER BY created_at DESC LIMIT 1', (current['id'],)).fetchone()
                return {'document_id': str(current['id']), 'version': current['version'],
                    'index_job_id': str(job['id']) if job else '', 'status': 'unchanged'}
            raise ApiError(409, 'VERSION_CONFLICT', 'Citation đã tồn tại; hãy mở tài liệu hiện có để cập nhật.')
        doc = conn.execute('''INSERT INTO documents(doc_type,source_ref,content_hash,version,active,title,metadata,source_content)
            VALUES(%s,%s,%s,1,false,%s,%s,%s) RETURNING id''',
            (body.doc_type, source_ref, digest, body.title.strip(), Jsonb(metadata), body.content.strip())).fetchone()
        _insert_chunks(conn, doc['id'], 1, body, metadata)
        job_id = _enqueue(conn, doc['id'], 1)
    return {'document_id': str(doc['id']), 'version': 1, 'index_job_id': str(job_id), 'status': 'queued'}


@router.get('/knowledge/events')
def list_events(request: Request, user=Depends(get_user)):
    _require_writer(user)
    _require_uc02(request)
    settings = request.app.state.settings
    region = user.get('region_scope')
    with ReadOnlyDatabase(**settings.db_kwargs(business=True)).connect() as conn:
        rows = conn.execute('''SELECT event_id,event_date,event_name,event_description,event_type,region_id
            FROM business_events WHERE (%s::text IS NULL OR region_id=%s)
            ORDER BY event_date DESC,event_id''', (region, region)).fetchall()
    if not rows:
        return []
    with _connection(request) as conn:
        indexed = {row['source_ref']: row for row in conn.execute('''SELECT d.source_ref,d.source_content,d.metadata
            FROM documents d JOIN knowledge_releases r ON r.state='published'
            WHERE d.active AND d.source_ref=ANY(%s)
              AND EXISTS(SELECT 1 FROM chunks c WHERE c.document_id=d.id)
              AND NOT EXISTS(SELECT 1 FROM chunks c WHERE c.document_id=d.id AND NOT EXISTS(
                SELECT 1 FROM embeddings e WHERE e.chunk_id=c.id AND e.model_id=%s
                  AND e.dimension=%s AND e.knowledge_version=r.version))''',
            ([f"business_event:{row['event_id']}" for row in rows], settings.embedding_model_id, settings.embedding_dimensions)).fetchall()}
    result = []
    for row in rows:
        record = event_record(row)
        current = indexed.get(record['source_ref'])
        up_to_date = (current is not None and current['source_content'] == record['content']
                      and all(current['metadata'].get(k) == v for k, v in record['metadata'].items()))
        result.append({**record['metadata'], 'title': record['title'], 'content': record['content'],
                       'citation_ref': record['citation_ref'], 'indexed': up_to_date})
    return result


def _latest_editable(conn, document_id):
    conn.execute('SELECT pg_advisory_xact_lock(82024, 2)')
    current = conn.execute('SELECT * FROM documents WHERE id=%s', (document_id,)).fetchone()
    if not current or current['source_ref'].startswith('business_event:'):
        raise not_found()
    latest = conn.execute('SELECT max(version) AS version FROM documents WHERE source_ref=%s',
                          (current['source_ref'],)).fetchone()
    if latest['version'] != current['version']:
        raise ApiError(409, 'VERSION_CONFLICT', 'Tài liệu đã được cập nhật. Hãy tải lại trước khi sửa.')
    job = conn.execute('''SELECT id,state FROM index_jobs WHERE document_id=%s
        AND activation IS NULL ORDER BY created_at DESC,id DESC LIMIT 1 FOR UPDATE''', (document_id,)).fetchone()
    return current, job


@router.patch('/knowledge/documents/{document_id}')
def update_document(document_id: UUID, body: KnowledgeDocumentInput, request: Request, user=Depends(get_user)):
    _require_writer(user)
    _require_editable_document(body.doc_type)
    _validate_body(body)
    with _connection(request) as conn:
        current, job = _latest_editable(conn, document_id)
        _require_editable_document(current['doc_type'], current['source_ref'])
        if body.version is not None and str(current['version']) != body.version:
            raise ApiError(409, 'VERSION_CONFLICT', 'Tài liệu đã được cập nhật. Hãy tải lại trước khi sửa.')
        base = current
        if body.base_document_id and body.base_document_id != document_id:
            base = conn.execute('''SELECT * FROM documents WHERE id=%s AND source_ref=%s AND active''',
                (body.base_document_id, current['source_ref'])).fetchone()
            if not base:
                raise ApiError(409, 'VERSION_CONFLICT', 'Bản đang dùng đã thay đổi. Hãy tải lại trước khi sửa.')
            _require_editable_document(base['doc_type'], base['source_ref'])
        old = base['metadata']
        if old.get('citation_ref', current['source_ref']) != body.citation_ref.strip():
            raise ApiError(422, 'KNOWLEDGE_VALIDATION_FAILED', 'Không thể đổi mã trích dẫn khi sửa tài liệu.')
        changes = _metadata(body)
        for key in ('sensitivity', 'source_type', 'metric_name'):
            if key in old:
                changes[key] = old[key]
        metadata = {**old, **changes}
        digest = _content_hash(body.content, metadata)
        same_input = (base['source_content'] == body.content.strip()
                      and base['title'] == changes['title'] and base['doc_type'] == body.doc_type
                      and old.get('aliases', []) == changes['aliases']
                      and old.get('status', 'active') == body.status)
        if same_input or base['content_hash'].strip() == digest:
            return {'document_id': str(document_id), 'version': current['version'],
                'index_job_id': str(job['id']) if job else '', 'status': 'unchanged'}
        if _pending_document_job(conn, current['source_ref']):
            raise ApiError(409, 'INDEX_IN_PROGRESS', 'Phiên bản này đang được lập chỉ mục.')
        new_version = current['version'] + 1
        new_doc = conn.execute('''INSERT INTO documents(doc_type,source_ref,content_hash,version,active,title,metadata,source_content,based_on_version)
            VALUES(%s,%s,%s,%s,false,%s,%s,%s,%s) RETURNING id''',
            (body.doc_type, current['source_ref'], digest, new_version, body.title.strip(), Jsonb(metadata), body.content.strip(), base['version'])).fetchone()
        _insert_chunks(conn, new_doc['id'], new_version, body, metadata)
        job_id = _enqueue(conn, new_doc['id'], new_version)
    return {'document_id': str(new_doc['id']), 'version': new_version, 'index_job_id': str(job_id), 'status': 'queued'}


@router.post('/knowledge/documents/{document_id}/retry')
def retry_document(document_id: UUID, request: Request, user=Depends(get_user)):
    _require_writer(user)
    with _connection(request) as conn:
        current, job = _latest_editable(conn, document_id)
        if not job:
            raise ApiError(409, 'INDEX_RETRY_UNAVAILABLE', 'Tài liệu chưa có lần lập chỉ mục để thử lại.')
        if job['state'] != 'failed':
            return KnowledgeJobOutput(index_job_id=str(job['id']), state=job['state']).model_dump()
        if _pending_document_job(conn, current['source_ref']):
            raise ApiError(409, 'INDEX_IN_PROGRESS', 'Tài liệu đang được lập chỉ mục hoặc chuyển phiên bản.')
        conn.execute('''UPDATE index_jobs SET state='queued', available_at=now(), finished_at=NULL,
            error_safe=NULL WHERE id=%s''', (job['id'],))
    return KnowledgeJobOutput(index_job_id=str(job['id']), state='queued').model_dump()


@router.post('/knowledge/reindex')
def reindex(request: Request, user=Depends(get_user)):
    _require_writer(user)
    model_id = request.app.state.settings.embedding_model_id
    with _connection(request) as conn:
        conn.execute('SELECT pg_advisory_xact_lock(82024, 2)')
        release = conn.execute("SELECT version FROM knowledge_releases WHERE state='published' ORDER BY published_at DESC LIMIT 1").fetchone()
        active = conn.execute('''SELECT d.* FROM documents d WHERE d.active
            AND NOT EXISTS(SELECT 1 FROM documents candidate JOIN index_jobs j ON j.document_id=candidate.id
              WHERE candidate.source_ref=d.source_ref
                AND j.state IN ('queued','claimed'))
            ORDER BY d.source_ref''').fetchall()
        jobs = []
        for doc in active:
            indexed = conn.execute('''SELECT 1 FROM chunks c JOIN embeddings e ON e.chunk_id=c.id
                WHERE c.document_id=%s AND e.model_id=%s AND e.knowledge_version=%s LIMIT 1''',
                (doc['id'], model_id, release['version'] if release else '')).fetchone()
            if indexed:
                continue
            next_version = conn.execute('SELECT max(version) AS version FROM documents WHERE source_ref=%s', (doc['source_ref'],)).fetchone()['version'] + 1
            clone = conn.execute('''INSERT INTO documents(doc_type,source_ref,content_hash,version,active,title,metadata,source_content)
                VALUES(%s,%s,%s,%s,false,%s,%s,%s) RETURNING id''',
                (doc['doc_type'], doc['source_ref'], doc['content_hash'], next_version, doc['title'], Jsonb(doc['metadata']), doc.get('source_content'))).fetchone()
            conn.execute('''INSERT INTO chunks(document_id,ordinal,content,metadata,version)
                SELECT %s,ordinal,content,metadata,%s FROM chunks
                WHERE document_id=%s AND version=%s ORDER BY ordinal''',
                (clone['id'], next_version, doc['id'], doc['version']))
            conn.execute('''UPDATE chunks SET metadata=metadata || jsonb_build_object(
                'chunk_id',id::text,'doc_id',document_id::text,'document_version',version)
                WHERE document_id=%s AND version=%s''', (clone['id'], next_version))
            conn.execute('''INSERT INTO chunk_terms(chunk_id,term,tf)
                SELECT new_chunk.id,terms.term,terms.tf FROM chunks new_chunk
                JOIN chunks old_chunk ON old_chunk.ordinal=new_chunk.ordinal
                  AND old_chunk.document_id=%s AND old_chunk.version=%s
                JOIN chunk_terms terms ON terms.chunk_id=old_chunk.id
                WHERE new_chunk.document_id=%s AND new_chunk.version=%s''',
                (doc['id'], doc['version'], clone['id'], next_version))
            jobs.append(_enqueue(conn, clone['id'], next_version))
    if not jobs:
        return KnowledgeJobOutput(index_job_id='', state='succeeded', error_safe='Không có tài liệu nào cần index lại.').model_dump()
    return KnowledgeJobOutput(index_job_id=str(jobs[-1]), state='queued').model_dump()


@router.get('/knowledge/jobs/{job_id}')
def index_job(job_id: UUID, request: Request, user=Depends(get_user)):
    _require_writer(user)
    with _connection(request) as conn:
        row = conn.execute('SELECT state,error_safe FROM index_jobs WHERE id=%s', (job_id,)).fetchone()
    if not row:
        raise not_found()
    error = row['error_safe'] or {}
    return KnowledgeJobOutput(index_job_id=str(job_id), state=row['state'],
        error_safe=error.get('message') if isinstance(error, dict) else None).model_dump()



@router.get('/knowledge/status')
def knowledge_status(request: Request):
    return {
        'enabled': request.app.state.settings.uc02_enabled,
        'sql_context_enabled': request.app.state.settings.uc02_sql_context_enabled,
        'indexer_enabled': request.app.state.settings.uc02_indexer_enabled,
        'model': request.app.state.settings.embedding_model_id if request.app.state.settings.uc02_enabled else None,
    }
