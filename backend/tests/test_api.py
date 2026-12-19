from fastapi.testclient import TestClient
from analytics_backend.main import create_app
from analytics_backend.config import Settings


def test_health_and_safe_failure_without_database():
    client = TestClient(create_app(Settings({})))
    assert client.get('/api/v1/health/live').json()['status'] == 'ok'
    response = client.get('/api/v1/health/ready')
    assert response.status_code == 503
    assert 'password' not in response.text.lower()
    assert response.json()['error']['code'] == 'SERVICE_UNAVAILABLE'


def test_identity_required_and_validation_envelope():
    client = TestClient(create_app(Settings({})))
    assert client.get('/api/v1/sessions').status_code == 401
    response = client.post('/api/v1/auth/login', json={})
    assert response.status_code == 422
    assert response.json()['error']['code'] == 'VALIDATION_ERROR'
    assert response.headers['x-request-id']
