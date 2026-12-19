from contextlib import asynccontextmanager
from uuid import uuid4
import psycopg
from sqlalchemy.exc import SQLAlchemyError
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException
from .config import Settings
from .database.connection import AppDatabase
from .database.repositories import Repository
from .services.identity import IdentityService
from .services.errors import ApiError
from .api.routes import auth, sessions, runs, results, health, memories, approvals, knowledge, reports, observability, evaluations


def create_app(settings=None, database=None, note_reviewer=None):
    settings = settings or Settings.read()
    db = database or AppDatabase(settings)
    @asynccontextmanager
    async def lifespan(app):
        yield
        db.close()
    app = FastAPI(title='Việt Kết Analytics Backend', version='0.1.0', lifespan=lifespan)
    app.state.settings, app.state.db = settings, db
    app.state.identity, app.state.repo = IdentityService(db), Repository(db)
    def default_note_review(value):
        from .memories.model import MemoryModel
        return MemoryModel(settings).review_memory(value)
    app.state.note_reviewer = note_reviewer or default_note_review
    app.add_middleware(CORSMiddleware, allow_origins=settings.cors_origins,
        allow_methods=['GET', 'POST', 'PATCH', 'DELETE'],
        allow_headers=['Content-Type', 'X-Demo-User-Id', 'Idempotency-Key', 'Last-Event-ID'],
        expose_headers=['X-Request-Id', 'Content-Security-Policy'])

    @app.middleware('http')
    async def request_id(request, call_next):
        request.state.request_id = 'req_' + uuid4().hex
        response = await call_next(request)
        response.headers['X-Request-Id'] = request.state.request_id
        return response

    def failure(request, status, code, message, retryable=False):
        return JSONResponse(status_code=status, content={'request_id': request.state.request_id,
            'error': {'code': code, 'message': message, 'retryable': retryable}})

    @app.exception_handler(ApiError)
    async def api_error(request: Request, exc: ApiError):
        return failure(request, exc.status, exc.code, exc.message, exc.retryable)

    @app.exception_handler(RequestValidationError)
    async def validation_error(request, exc):
        return failure(request, 422, 'VALIDATION_ERROR', 'Dữ liệu không hợp lệ.')

    @app.exception_handler(HTTPException)
    async def http_error(request, exc):
        return failure(request, exc.status_code, 'NOT_FOUND' if exc.status_code == 404 else 'HTTP_ERROR', 'Không tìm thấy API hoặc phương thức không được hỗ trợ.')

    async def unavailable(request, exc):
        return failure(request, 503, 'SERVICE_UNAVAILABLE', 'Dịch vụ dữ liệu chưa sẵn sàng.', True)
    for error in (psycopg.Error, SQLAlchemyError, ValueError):
        app.add_exception_handler(error, unavailable)
    @app.exception_handler(Exception)
    async def unexpected(request, exc):
        return failure(request, 500, 'INTERNAL_ERROR', 'Không thể xử lý yêu cầu.')
    for module in (auth, sessions, runs, results, health, memories, approvals, knowledge, reports, observability, evaluations):
        app.include_router(module.router, prefix='/api/v1')
    return app


app = create_app()
