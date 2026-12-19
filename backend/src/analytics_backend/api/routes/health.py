from fastapi import APIRouter, Request
from analytics_backend.services.errors import ApiError

router = APIRouter()


@router.get('/health/live')
def live():
    return {'status': 'ok'}


@router.get('/health/ready')
def ready(request: Request):
    try:
        with request.app.state.db.connect() as conn:
            conn.execute('SELECT id FROM sessions LIMIT 0')
            conn.execute('SELECT id,status FROM runs LIMIT 0')
            conn.execute('SELECT payload_safe FROM run_events LIMIT 0')
            conn.execute('SELECT action,payload_safe FROM audit_events LIMIT 0')
            conn.execute('SELECT username FROM demo_user_credentials LIMIT 0')
    except Exception:
        raise ApiError(503, 'SERVICE_UNAVAILABLE', 'Database hoặc schema gốc chưa sẵn sàng.', True) from None
    return {'status': 'ok'}
