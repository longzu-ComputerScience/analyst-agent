from fastapi import Header, Request
from analytics_backend.services.errors import ApiError


def get_user(request: Request, x_demo_user_id: str | None = Header(default=None)):
    if not x_demo_user_id:
        raise ApiError(401, 'IDENTITY_REQUIRED', 'Vui lòng chọn tài khoản demo.')
    return request.app.state.identity.user(x_demo_user_id)
