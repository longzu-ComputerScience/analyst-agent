import unicodedata
from .preferences import Preferences


def normalized(text):
    return ' '.join(unicodedata.normalize('NFC', text).casefold().split())


def preference_write_decision(proposal, user_message):
    """Respect the model's semantic decision; only verify scope and user provenance.

    No keyword or regex decides whether the user wants long-term memory.
    The AI may resolve a value from context when the current user says 'nhớ'.
    """
    codes = {'turn': 'PREFERENCE_TURN_ONLY', 'uncertain': 'PREFERENCE_SCOPE_UNCLEAR',
             'none': 'PREFERENCE_NOT_REQUESTED'}
    if proposal.scope != 'persistent':
        return {'status': 'skipped', 'code': codes[proposal.scope]}
    evidence = normalized(proposal.evidence)
    if not evidence or evidence not in normalized(user_message):
        return {'status': 'rejected', 'code': 'USER_EVIDENCE_MISSING'}
    return None


def save_user_preference(conn, *, actor, run_id, operation, proposal, user_message,
                         confirmation=None, keep=False, reviewed_note=None):
    decision = preference_write_decision(proposal, user_message)
    if decision is not None:
        return decision
    kwargs = {'confirmation': confirmation, 'keep': keep} if confirmation is not None or keep else {}
    if proposal.equivalent_value is not None:
        kwargs['equivalent_value'] = proposal.equivalent_value
    if reviewed_note is not None:
        kwargs['reviewed_note'] = reviewed_note
    return Preferences.save(conn, actor, run_id, operation, proposal.key, proposal.value, **kwargs)


LABELS = {'display_unit': 'đơn vị hiển thị tiền', 'default_region': 'miền phân tích mặc định',
          'calendar_convention': 'quy ước thời gian', 'response_tone': 'giọng văn',
          'response_length': 'độ dài câu trả lời', 'response_language': 'ngôn ngữ trả lời'}
VALUES = {'million_vnd': 'triệu đồng', 'vnd': 'đồng', 'north': 'miền Bắc',
          'central': 'miền Trung', 'south': 'miền Nam', 'calendar_quarter': 'quý dương lịch',
          'friendly': 'thân thiện', 'formal': 'trang trọng', 'neutral': 'trung tính',
          'concise': 'ngắn gọn', 'balanced': 'vừa phải', 'detailed': 'chi tiết', 'vi': 'tiếng Việt', 'en': 'tiếng Anh'}


def confirmation_question(pending):
    lines = []
    for item in pending:
        label = LABELS.get(item['key'], 'sở thích')
        previous = item.get('existing')
        if item.get('changed_while_waiting'):
            lines.append('Bộ nhớ đã thay đổi trong lúc chờ bạn phản hồi.')
        if previous:
            lines.append(f"Bạn đã có {label} là {VALUES.get(previous['value_safe'], previous['value_safe'])}.")
        else:
            lines.append(f'Mục {label} cũ hiện không còn hiệu lực.')
        lines.append(f"Yêu cầu mới là {VALUES.get(item['proposed_value'], item['proposed_value'])}.")
    return ' '.join(lines) + ' Bạn muốn cập nhật hay giữ nguyên bộ nhớ hiện tại?'


def preference_message(proposal, receipt):
    if receipt['status'] == 'saved':
        label = LABELS.get(receipt['key'], 'sở thích')
        return f"Đã ghi nhớ {label} là {VALUES.get(receipt['value_safe'], receipt['value_safe'])}."
    if receipt['status'] == 'unchanged':
        return (f"Bạn đã có {LABELS.get(receipt['key'], 'sở thích')} là "
                f"{VALUES.get(receipt['value_safe'], receipt['value_safe'])}. Mình giữ nguyên, không lưu thêm bản trùng.")
    if receipt['status'] == 'kept':
        return 'Mình giữ nguyên bộ nhớ hiện tại, không áp dụng thay đổi bạn vừa đề xuất.'
    if receipt['status'] == 'confirmation_required':
        return ''  # The complete question is composed once for all pending items.
    if receipt.get('code') == 'PREFERENCE_TURN_ONLY':
        return 'Mình chỉ áp dụng sở thích cho lượt này, không lưu cho các lần sau.'
    if receipt.get('code') == 'PREFERENCE_SCOPE_UNCLEAR':
        return 'Mình chưa lưu vì cần làm rõ sở thích bạn muốn áp dụng về sau.'
    if receipt.get('code') == 'PREFERENCE_NOT_REQUESTED':
        return 'Mình không lưu sở thích này theo ý bạn.'
    if receipt.get('code') in ('USER_EVIDENCE_MISSING', 'EXPLICIT_REQUEST_REQUIRED'):
        return 'Mình chưa xác định được phần bạn muốn ghi nhớ trong tin nhắn hiện tại. Bạn muốn mình lưu sở thích nào?'
    if receipt.get('code') in ('MEMORY_CONTENT_NOT_ALLOWED', 'INVALID_PREFERENCE'):
        return 'Mình chưa lưu: bộ nhớ chỉ nhận sở thích cách trả lời, không nhận thông tin cá nhân, bí mật hoặc kết quả truy vấn.'
    if receipt.get('code') == 'MEMORY_REVIEW_UNAVAILABLE':
        return 'Mình chưa kiểm tra được nội dung nên chưa lưu sở thích này. Bạn thử lại sau nhé.'
    return 'Mình chưa lưu được sở thích do lỗi xử lý. Bạn vui lòng thử lại.'
