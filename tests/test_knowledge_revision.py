"""Regression coverage for incremental seed vectors and the UC02 edit/publish path."""
import json
from types import SimpleNamespace
from unittest.mock import MagicMock
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from psycopg.types.json import Jsonb

from analytics_backend.api.routes import knowledge
from analytics_backend.config import ROOT, Settings
from analytics_backend.main import create_app
from analytics_backend.retrieval import index_worker, semantic_layer


class FakeEmbeddings:
    def __init__(self, **options):
        self.dimension = options['dimensions']
        self.calls = []
        self.fail = False

    def embed_documents(self, texts):
        self.calls.append(texts)
        if self.fail:
            raise RuntimeError('Embedding unavailable')
        return [[1.0] + [0.0] * (self.dimension - 1) for _ in texts]


def metric(ref, content):
    return {'doc_type': 'metric', 'source_ref': f'metric:{ref}', 'citation_ref': ref, 'title': ref,
            'content': content, 'metadata': {'aliases': [ref]}}


@pytest.fixture
def embedding_settings(monkeypatch):
    monkeypatch.setattr(semantic_layer, 'OpenAIEmbeddings', FakeEmbeddings)
    monkeypatch.setattr(index_worker, 'OpenAIEmbeddings', FakeEmbeddings)
    return Settings({'EMBEDDING_API_KEY': 'test-only', 'EMBEDDING_DIMENSIONS': '768', 'UC02_ENABLED': 'true'})


def test_seed_bundle_reuses_only_compatible_embedding_inputs(tmp_path, embedding_settings):
    records = [metric('METRIC_A', 'Old definition'), metric('METRIC_B', 'Unchanged definition')]
    path = tmp_path / 'knowledge.json'
    layer = semantic_layer.SemanticLayer(None, embedding_settings, writer=True)
    assert layer.write_embedding_bundle(records, path) == {'sources': 2, 'vectors': 2}
    assert 'test-only' not in path.read_text(encoding='utf-8')
    cached = layer.read_embedding_bundle(path)
    updated = layer._prepare_sources([metric('METRIC_A', 'New definition'), records[1]])
    layer._vectors((doc for _, _, _, docs in updated.values() for doc in docs), cached)
    assert layer.embeddings.calls == [
        ['METRIC_A\n\nOld definition', 'METRIC_B\n\nUnchanged definition'],
        ['METRIC_A\n\nNew definition'],
    ]

    compatible = semantic_layer.SemanticLayer(None, Settings({'EMBEDDING_DIMENSIONS': '768'}), writer=True)
    assert compatible.read_embedding_bundle(path) == layer.read_embedding_bundle(path)
    assert compatible.embeddings is None
    other = semantic_layer.SemanticLayer(None, Settings({'EMBEDDING_ENDPOINT': 'https://other.invalid', 'EMBEDDING_DIMENSIONS': '768'}),
                                         writer=True)
    assert other.read_embedding_bundle(path) == {}
    invalid = json.loads(path.read_text(encoding='utf-8'))
    invalid['vectors'][next(iter(invalid['vectors']))] = [1.0]
    path.write_text(json.dumps(invalid), encoding='utf-8')
    assert len(layer.read_embedding_bundle(path)) == 1


def test_event_list_uses_canonical_scope_and_current_index(monkeypatch, embedding_settings):
    first = dict(event_id='EV001', event_date='2026-07-01', event_type='promotion', region_id='NAM',
                 event_name='Summer campaign', event_description='Original event')
    second = dict(first, event_id='EV002', event_description='Updated description')
    business = MagicMock()
    business.__enter__.return_value.execute.return_value.fetchall.return_value = [first, second]
    monkeypatch.setattr(knowledge, 'ReadOnlyDatabase', lambda **kwargs: SimpleNamespace(connect=lambda: business))
    monkeypatch.setattr(Settings, 'db_kwargs', lambda *args, **kwargs: {})
    rag = MagicMock()
    indexed = []
    for row in (first, second):
        record = knowledge.event_record(row)
        indexed.append({'source_ref': record['source_ref'], 'source_content': record['content'],
                        'metadata': record['metadata']})
    indexed[1]['source_content'] = 'Old description'
    rag.__enter__.return_value.execute.return_value.fetchall.return_value = indexed
    monkeypatch.setattr(knowledge, '_connection', lambda request: rag)
    request = SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(settings=embedding_settings)))
    user = {'role': 'regional_manager', 'scopes': ['knowledge:write'], 'region_scope': 'NAM'}
    events = knowledge.list_events(request, user)
    assert business.__enter__.return_value.execute.call_args.args[1] == ('NAM', 'NAM')
    assert [(event['citation_ref'], event['indexed']) for event in events] == [
        ('business_events.EV001', True), ('business_events.EV002', False)]
    assert events[1]['content'].endswith('Updated description')


@pytest.mark.postgres
def test_metric_edit_retry_and_incremental_publication(isolated_pg_database, monkeypatch, tmp_path, embedding_settings):
    db = isolated_pg_database
    with db.connect() as conn:
        conn.execute('CREATE EXTENSION IF NOT EXISTS vector')
        source = (ROOT / 'data/sql/analytics_rag.sql').read_text(encoding='utf-8')
        conn.execute(source.split('BEGIN;', 1)[1].rsplit('COMMIT;', 1)[0])
        for migration in sorted((ROOT / 'data/sql/migrations/analytics_rag').glob('*.sql')):
            conn.execute(migration.read_text(encoding='utf-8'))
        admin = str(uuid4())
        conn.execute('''INSERT INTO demo_users(id,display_name,role,scopes)
            VALUES(%s,'Knowledge admin','data_admin',%s)''', (admin, Jsonb(['knowledge:write'])))

    monkeypatch.setattr(knowledge, '_connection', lambda *args, **kwargs: db.connect())
    client = TestClient(create_app(embedding_settings, db), headers={'X-Demo-User-Id': admin})
    layer = semantic_layer.SemanticLayer(db.connect, embedding_settings, writer=True)
    worker = index_worker.KnowledgeIndexWorker(embedding_settings)
    monkeypatch.setattr(worker, 'connect', db.connect)

    records = [metric('METRIC_A', 'Old definition'), metric('METRIC_B', 'Unchanged definition')]
    bundle = tmp_path / 'knowledge.json'
    layer.write_embedding_bundle(records, bundle)
    layer.embeddings.calls.clear()
    first = layer.ingest(records, bundle_path=bundle)
    assert first['indexed'] == 2
    assert layer.ingest(records) == {'knowledge_version': first['knowledge_version'], 'indexed': 0, 'unchanged': 2}
    assert layer.embeddings.calls == []

    base = '/api/v1/knowledge/documents'

    def documents():
        response = client.get(base)
        assert response.status_code == 200, response.text
        return {item['citation_ref']: item for item in response.json()}

    def definition():
        hit = layer.retrieve_exact_metrics('METRIC_A', role='data_admin').chunks[0]
        return hit['citation_ref'], hit['content']

    original = documents()
    doc = original['METRIC_A']
    body = {key: doc[key] for key in ('version', 'title', 'aliases', 'status', 'doc_type', 'citation_ref')}
    untouched = client.patch(f"{base}/{doc['id']}", json={**body, 'content': doc['content']})
    assert untouched.json()['status'] == 'unchanged'
    body['content'] = 'New definition'
    response = client.patch(f"{base}/{doc['id']}", json=body)
    assert response.status_code == 200, response.text
    revised_id = response.json()['document_id']
    job_id = response.json()['index_job_id']
    assert documents()['METRIC_A']['indexed_version'] == '1'
    assert definition() == ('METRIC_A', 'Old definition')
    assert client.patch(f"{base}/{doc['id']}", json=body).status_code == 409

    worker.embeddings.fail = True
    assert worker.run_once()
    assert documents()['METRIC_A']['index_state'] == 'failed'
    assert definition() == ('METRIC_A', 'Old definition')
    worker.embeddings.fail = False
    for _ in range(2):
        retried = client.post(f'{base}/{revised_id}/retry')
        assert retried.status_code == 200
        assert retried.json()['index_job_id'] == job_id
    worker.embeddings.calls.clear()
    assert worker.run_once()
    assert definition() == ('METRIC_A', 'New definition')
    latest = documents()
    assert latest['METRIC_A']['indexed_version'] == '2'
    assert latest['METRIC_B'] == original['METRIC_B']
    assert worker.embeddings.calls == [['METRIC_A\n\nNew definition']]

    worker.embeddings.calls.clear()
    activate_path = f"{base}/{doc['id']}/activate"
    activation = {'latest_version': 2, 'active_version': 2, 'reason': 'Use reviewed definition'}
    queued = client.post(activate_path, json=activation)
    assert queued.status_code == 202, queued.text
    assert client.post(activate_path, json=activation).json() == queued.json()
    assert client.patch(f'{base}/{revised_id}', json={**body, 'version': '2', 'content': 'Other edit'}).status_code == 409
    assert documents()['METRIC_A']['indexed_version'] == '2'
    assert worker.run_once()
    assert worker.embeddings.calls == []
    item = documents()['METRIC_A']
    assert (item['version'], item['indexed_version'], item['activation_state']) == ('2', '1', 'succeeded')
    assert documents()['METRIC_B'] == original['METRIC_B']
    assert definition() == ('METRIC_A', 'Old definition')
    assert client.post(activate_path, json=activation).status_code == 409
    history = client.get(f'{base}/{revised_id}/history').json()
    assert [(v['version'], v['active']) for v in history['versions']] == [('2', False), ('1', True)]
    assert history['activations'][0]['target_version'] == 1
    assert history['activations'][0]['release']

    resume = client.post(f'{base}/{revised_id}/activate', json={**activation, 'active_version': 1})
    assert resume.status_code == 202 and worker.run_once()
    assert definition() == ('METRIC_A', 'New definition')
    assert client.post(activate_path, json=activation).status_code == 202 and worker.run_once()

    edit = client.patch(f'{base}/{revised_id}', json={**body, 'version': '2', 'content': 'Edited from v1',
                                                      'base_document_id': doc['id']})
    assert edit.status_code == 200 and edit.json()['version'] == 3 and worker.run_once()
    assert definition() == ('METRIC_A', 'Edited from v1')
    assert client.get(f'{base}/{revised_id}/history').json()['versions'][0]['based_on_version'] == 1

    schema_records = [
        dict(doc_type='table', source_ref='db-schema:orders', citation_ref='document:schema#section=orders',
             title='Orders', content='One row per order.'),
        dict(doc_type='column', source_ref='db-schema:orders.status', citation_ref='orders.status',
             title='Order status', content='Status of the order.'),
    ]
    layer.ingest(schema_records)
    layer.ingest([dict(record, content=record['content'] + ' Updated at source.') for record in schema_records])
    schema_docs = documents()
    for record in schema_records:
        doc = schema_docs[record['citation_ref']]
        path = f"{base}/{doc['id']}"
        history_response = client.get(f'{path}/history')
        assert history_response.status_code == 200, history_response.text
        versions = history_response.json()['versions']
        assert [(version['version'], version['active']) for version in versions] == [('2', True), ('1', False)]
        edited = {key: doc[key] for key in ('title', 'doc_type', 'citation_ref', 'version')}
        edited['content'] = 'Manual change'
        for rejected in (
            client.post(base, json=edited),
            client.patch(path, json=edited),
            client.patch(path, json={**edited, 'doc_type': 'other'}),
            client.post(f"{base}/{versions[1]['id']}/activate", json=activation),
        ):
            assert rejected.status_code == 403, rejected.text
            assert rejected.json()['error']['code'] == 'KNOWLEDGE_READ_ONLY'
    assert documents() == schema_docs

    archived_id = original['METRIC_A']['id']
    with db.connect() as conn:
        conn.execute("UPDATE documents SET metadata=metadata || %s WHERE id=%s",
                     (Jsonb({'status': 'wontfix'}), archived_id))
    blocked = client.post(f'{base}/{archived_id}/activate', json={
        'latest_version': 3, 'active_version': 3, 'reason': 'Try to use an archived version',
    })
    assert blocked.status_code == 422, blocked.text
    assert documents()['METRIC_A']['indexed_version'] == '3'
