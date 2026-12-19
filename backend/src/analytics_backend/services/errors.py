class ApiError(Exception):
    def __init__(self, status, code, message, retryable=False):
        self.status, self.code, self.message, self.retryable = status, code, message, retryable


def not_found():
    return ApiError(404, 'NOT_FOUND', 'Không tìm thấy tài nguyên hoặc bạn không có quyền xem.')
