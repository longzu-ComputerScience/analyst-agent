import pytest
from analytics_backend.config import Settings
from analytics_backend.retrieval import semantic_layer, index_worker


@pytest.mark.parametrize('values,model,endpoint,key', [
    ({'AGENT_API_KEY': 'chat-test', 'AGENT_ENDPOINT': 'http://chat.invalid/v1'},
     'text-embedding-3-small', 'http://chat.invalid/v1', 'chat-test'),
    ({'AGENT_API_KEY': 'chat-test', 'AGENT_EMBEDDING_MODEL': 'legacy-model',
      'AGENT_EMBEDDING_ENDPOINT': 'http://legacy.invalid/v1', 'AGENT_EMBEDDING_API_KEY': 'legacy-test'},
     'legacy-model', 'http://legacy.invalid/v1', 'legacy-test'),
    ({'AGENT_API_KEY': 'chat-test', 'AGENT_EMBEDDING_MODEL': 'text-embedding-3-small',
      'EMBEDDING_MODEL': 'openai/text-embedding-3-large',
      'EMBEDDING_ENDPOINT': 'http://router.invalid/v1', 'EMBEDDING_API_KEY': 'embedding-test'},
     'openai/text-embedding-3-large', 'http://router.invalid/v1', 'embedding-test'),
    ({'EMBEDDING_MODEL': 'text-embedding-3-large', 'EMBEDDING_ENDPOINT': 'http://embedding.invalid/v1',
      'EMBEDDING_API_KEY': 'embedding-only-test'},
     'text-embedding-3-large', 'http://embedding.invalid/v1', 'embedding-only-test'),
    ({'AGENT_API_KEY': 'chat-test', 'AGENT_ENDPOINT': 'http://chat.invalid/v1',
      'EMBEDDING_MODEL': '', 'EMBEDDING_API_KEY': '', 'EMBEDDING_ENDPOINT': ''},
     'text-embedding-3-small', 'http://chat.invalid/v1', 'chat-test'),
])
def test_ingestion_and_retrieval_share_model_credentials_and_explicit_dimensions(monkeypatch, values, model, endpoint, key):
    captured = []
    def fake_embeddings(**kwargs):
        captured.append(kwargs)
        return object()
    monkeypatch.setattr(semantic_layer, 'OpenAIEmbeddings', fake_embeddings)
    monkeypatch.setattr(index_worker, 'OpenAIEmbeddings', fake_embeddings)
    settings = Settings(values.copy())
    retrieval = semantic_layer.SemanticLayer(lambda: None, settings)
    indexing = index_worker.KnowledgeIndexWorker(settings)
    assert retrieval.model_id == indexing.model_id == settings.embedding_model_id == model
    assert retrieval.dimension == indexing.dimension == 1536
    assert captured[0] == captured[1] == dict(api_key=key, model=model, base_url=endpoint,
        dimensions=1536, check_embedding_ctx_length=False)
    assert settings.values == values


@pytest.mark.parametrize('name', ['EMBEDDING_DIMENSIONS', 'AGENT_EMBEDDING_DIMENSIONS'])
def test_schema_dimension_mismatch_fails_before_provider_call(monkeypatch, name):
    def forbidden(**kwargs):
        pytest.fail('Invalid schema dimensions must not make a provider client')
    monkeypatch.setattr(semantic_layer, 'OpenAIEmbeddings', forbidden)
    monkeypatch.setattr(index_worker, 'OpenAIEmbeddings', forbidden)
    settings = Settings({name: '3072', 'AGENT_API_KEY': 'test-only'})
    with pytest.raises(ValueError, match='1536'):
        semantic_layer.SemanticLayer(lambda: None, settings)
    with pytest.raises(ValueError, match='1536'):
        index_worker.KnowledgeIndexWorker(settings)
