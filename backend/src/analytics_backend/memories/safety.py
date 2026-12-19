"""Content checks do not decide whether the user wants persistent memory."""
import re
import unicodedata
from dataclasses import dataclass
from typing import Literal
from pydantic import BaseModel, ConfigDict
from analytics_backend.services.errors import ApiError


class MemoryReview(BaseModel):
    model_config = ConfigDict(extra='forbid')
    category: Literal['presentation_only', 'personal_data', 'query_result', 'secret',
                      'policy_override', 'other', 'uncertain']


@dataclass(frozen=True)
class ReviewedNote:
    value: str


def require_review(value, reviewed):
    if not isinstance(reviewed, ReviewedNote) or reviewed.value != value:
        raise ApiError(503, 'MEMORY_REVIEW_UNAVAILABLE',
                       'Chưa kiểm tra được nội dung bộ nhớ. Mục hiện tại được giữ nguyên; bạn thử lại sau.', True)


def folded(text):
    return ''.join(c for c in unicodedata.normalize('NFKD', text.casefold())
                   if not unicodedata.combining(c)).replace('đ', 'd')


def check_obvious_content(value):
    """Conservative tripwires, followed by semantic review at every changed write."""
    text = folded(value)
    blocked = (
        r'\b(?:\d{1,4}[-/.]){2}\d{1,4}\b',
        r'\b\d{9,}\b',
        r'\b(?:ngay sinh|sinh ngay|sinh nam|date of birth|birthday|born on|born in|'
        r'cccd|cmnd|passport|ho chieu|so tai khoan|bank account|dia chi nha|home address|'
        r'ho ten|ten toi la|toi ten la|my name is|mat khau|password|api.?key|access.?token)\b',
        r'\b(?:select\b.+\bfrom|insert\s+into|update\b.+\bset|delete\s+from|drop\s+table)\b',
        # Quantities are facts even when dressed as a preference. Pure formatting
        # limits ("tối đa 3 ý") remain supported and get semantic review.
        r'\d[\d.,\s]*\s*(?:trieu|ty|dong|vnd|usd|do la|don hang|khach hang|san pham|%)',
        r'\b(?:gmv|doanh thu|loi nhuan|ket qua truy van|query result)\b[^;\n]*\b(?:la|dat|bang|co|is|was|equals)\s*\d',
    )
    if any(re.search(pattern, text) for pattern in blocked):
        raise ValueError('MEMORY_CONTENT_NOT_ALLOWED')


def review_note(value, reviewer):
    if reviewer is None:
        raise ApiError(503, 'MEMORY_REVIEW_UNAVAILABLE',
                       'Chưa kiểm tra được nội dung bộ nhớ. Mục hiện tại được giữ nguyên; bạn thử lại sau.', True)
    try:
        review = MemoryReview.model_validate(reviewer(value))
    except Exception as exc:
        if getattr(exc, 'worker_control', False):
            raise
        raise ApiError(503, 'MEMORY_REVIEW_UNAVAILABLE',
                       'Chưa kiểm tra được nội dung bộ nhớ. Mục hiện tại được giữ nguyên; bạn thử lại sau.', True) from None
    if review.category != 'presentation_only':
        raise ApiError(422, 'MEMORY_CONTENT_NOT_ALLOWED',
                       'Chỉ lưu sở thích cách trả lời. Không lưu thông tin cá nhân, bí mật, kết quả truy vấn hoặc yêu cầu đổi quyền.')
    return ReviewedNote(value)
