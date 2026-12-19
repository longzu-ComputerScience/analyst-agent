import asyncio
import json
from datetime import timedelta
from uuid import UUID
from fastapi import APIRouter, Depends, Header, Request, Response
from fastapi.responses import StreamingResponse
from analytics_backend.api.dependencies import get_user
from analytics_backend.schemas.api import SubmitInput
from analytics_backend.services.errors import ApiError
from analytics_db_tools.executor_tool import json_value
from analytics_backend.database.run_state import STATE_EVENT, event_cursor

router = APIRouter()


@router.get('/runs/{rid}')
def run(rid: UUID, request: Request, user=Depends(get_user)):
    return request.app.state.repo.run(str(user['id']), str(rid), request.state.request_id)


@router.post('/runs/{rid}/cancel', status_code=202)
def cancel(rid: UUID, request: Request, user=Depends(get_user)):
    request.app.state.repo.cancel(str(user['id']), str(rid))
    return Response(status_code=202)


@router.post('/runs/{rid}/inputs', status_code=202)
def submit_input(rid: UUID, body: SubmitInput, request: Request, user=Depends(get_user)):
    return request.app.state.repo.submit_input(str(user['id']), str(rid), body, request.state.request_id)


@router.get('/runs/{rid}/events')
def events(rid: UUID, request: Request, last_event_id: str | None = Header(default=None), user=Depends(get_user)):
    actor, run_id = str(user['id']), str(rid)
    repo = request.app.state.repo
    try:
        cursor = int(last_event_id or 0)
        if cursor < 0:
            raise ValueError()
    except ValueError:
        raise ApiError(422, 'INVALID_CURSOR', 'Cursor sự kiện không hợp lệ.') from None
    hours = int(request.app.state.settings.get('EVENT_TTL_HOURS', 24))
    with repo.db.connect() as conn:
        row = repo.owned_run(conn, run_id, actor)
        last = event_cursor(conn, run_id)
        first = conn.execute("SELECT min(event_id) AS id FROM run_events WHERE run_id=%s AND type<>%s AND type NOT LIKE 'uc07.internal.%%' AND created_at>now()-%s", (run_id, STATE_EVENT, timedelta(hours=hours))).fetchone()['id']
        if cursor > last or cursor and (first is None and cursor < last or first is not None and cursor < first-1):
            raise ApiError(409, 'EVENT_CURSOR_EXPIRED', 'Hãy tải lại trạng thái lượt xử lý.')
    def batch(after):
        # Recheck identity and ownership on each poll, including after soft deletion.
        request.app.state.identity.user(actor)
        with repo.db.connect() as conn:
            row = repo.owned_run(conn, run_id, actor)
            rows = conn.execute("SELECT * FROM run_events WHERE run_id=%s AND event_id>%s AND type<>%s AND type NOT LIKE 'uc07.internal.%%' AND created_at>now()-%s ORDER BY event_id LIMIT 100", (run_id, after, STATE_EVENT, timedelta(hours=hours))).fetchall()
            return rows, row['status']
    async def stream():
        after = cursor
        ticks = 0
        while not await request.is_disconnected():
            try:
                rows, status = await asyncio.to_thread(batch, after)
            except Exception:
                return
            for row in rows:
                after = row['event_id']
                body = {'run_id': run_id, 'timestamp': row['created_at'], **row['payload_safe']}
                yield f'id: {after}\nevent: {row["type"]}\ndata: {json.dumps(json_value(body), ensure_ascii=False)}\n\n'
            if status in ('succeeded', 'failed', 'cancelled') and len(rows) < 100:
                return
            ticks += 1
            if ticks % 15 == 0:
                yield ': heartbeat\n\n'
            await asyncio.sleep(1)
    return StreamingResponse(stream(), media_type='text/event-stream', headers={'Cache-Control': 'no-cache', 'X-Accel-Buffering': 'no'})
