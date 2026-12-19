from collections import defaultdict, deque
from threading import Lock
from time import monotonic
from fastapi import APIRouter, Request
from analytics_backend.schemas.api import Login
from analytics_backend.services.errors import ApiError

router = APIRouter()
_attempts = defaultdict(deque)
_lock = Lock()


@router.get('/demo-users')
def users(request: Request):
    return {'items': request.app.state.identity.users()}


@router.post('/auth/login')
def login(body: Login, request: Request):
    host = request.client.host if request.client else 'local'
    now = monotonic()
    with _lock:
        queue = _attempts[host]
        while queue and queue[0] < now - 60:
            queue.popleft()
        if len(queue) >= 10:
            raise ApiError(429, 'RATE_LIMITED', 'Hãy chờ một phút rồi thử lại.')
        queue.append(now)
    return {'request_id': request.state.request_id, 'user': request.app.state.identity.login(body.username, body.password)}
