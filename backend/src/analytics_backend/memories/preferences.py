import hashlib
import json
from psycopg.types.json import Jsonb
from analytics_backend.services.errors import ApiError, not_found
from analytics_db_tools.executor_tool import json_value
from .presentation import is_note_key, clean_note, MAX_NOTES
from .safety import review_note, require_review

ALLOWED = {'display_unit': {'vnd', 'million_vnd'},
           'default_region': {'north', 'central', 'south'},
           'calendar_convention': {'calendar_quarter'},
           'response_tone': {'friendly', 'formal', 'neutral'},
           'response_length': {'concise', 'balanced', 'detailed'},
           'response_language': {'vi', 'en'}}
REGIONS = {'north': 'BAC', 'central': 'TRUNG', 'south': 'NAM'}


def validate(key, value):
    if is_note_key(key):
        try:
            return clean_note(value)
        except ValueError:
            raise ApiError(422, 'INVALID_PREFERENCE', 'Chỉ lưu sở thích cách trả lời dài 1–300 ký tự; không lưu thông tin cá nhân, bí mật hoặc kết quả truy vấn.') from None
    if not isinstance(value, str) or key not in ALLOWED or value not in ALLOWED[key]:
        raise ApiError(422, 'INVALID_PREFERENCE', 'Sở thích không thuộc danh mục giá trị được hỗ trợ.')
    return value


def same_value(key, left, right):
    if is_note_key(key) and isinstance(left, str) and isinstance(right, str):
        return left.casefold().strip(' .!?') == right.casefold().strip(' .!?')
    return left == right


def view(row):
    return json_value({'id': str(row['id']), **{key: row[key] for key in
        ('key', 'value_safe', 'version', 'updated_at', 'expires_at')}})


class Preferences:
    def __init__(self, db, note_reviewer=None):
        self.db = db
        self.note_reviewer = note_reviewer

    def list(self, actor):
        with self.db.connect() as conn:
            return [view(r) for r in conn.execute('''SELECT * FROM user_memories WHERE user_id=%s
                AND (expires_at IS NULL OR expires_at>now()) ORDER BY key''', (actor,)).fetchall()]

    def update(self, actor, mid, value, version):
        # Check ownership/version before any external call, then recheck under
        # lock. A slow review must not hold a DB lock or overwrite newer edits.
        with self.db.connect() as conn:
            before = conn.execute('''SELECT * FROM user_memories WHERE id=%s AND user_id=%s
                AND (expires_at IS NULL OR expires_at>now())''', (mid, actor)).fetchone()
        if not before:
            raise not_found()
        value = validate(before['key'], value)
        if before['version'] != version:
            raise ApiError(409, 'MEMORY_VERSION_CONFLICT', 'Sở thích đã thay đổi. Hãy tải lại danh sách.')
        if is_note_key(before['key']) and not same_value(before['key'], before['value_safe'], value):
            review_note(value, self.note_reviewer)
        with self.db.connect() as conn:
            row = conn.execute('''SELECT * FROM user_memories WHERE id=%s AND user_id=%s
                AND (expires_at IS NULL OR expires_at>now()) FOR UPDATE''', (mid, actor)).fetchone()
            if not row:
                raise not_found()
            value = validate(row['key'], value)
            if row['version'] != version:
                raise ApiError(409, 'MEMORY_VERSION_CONFLICT', 'Sở thích đã thay đổi. Hãy tải lại danh sách.')
            if same_value(row['key'], row['value_safe'], value):
                return view(row)
            return view(conn.execute('''UPDATE user_memories SET value_safe=%s,version=version+1,
                updated_at=now(),expires_at=now()+interval '90 days' WHERE id=%s RETURNING *''', (Jsonb(value), mid)).fetchone())

    def delete(self, actor, mid):
        with self.db.connect() as conn:
            if not conn.execute('DELETE FROM user_memories WHERE id=%s AND user_id=%s RETURNING id', (mid, actor)).fetchone():
                raise not_found()

    @staticmethod
    def save(conn, actor, run_id, operation, key, value, *, confirmation=None, keep=False, equivalent_value=None,
             reviewed_note=None):
        value = validate(key, value)
        # Serializing on the actor also protects concurrent saves from separate sessions.
        if not conn.execute('SELECT id FROM demo_users WHERE id=%s AND enabled FOR UPDATE', (actor,)).fetchone():
            raise not_found()
        route, token = '/internal/uc04/preferences', f'{run_id}:{operation}'
        record = conn.execute('SELECT * FROM idempotency_records WHERE actor_id=%s AND route=%s AND key=%s', (actor, route, token)).fetchone()
        if record:
            if is_note_key(key) and record['response_ref'].get('value_safe') is not None:
                validate(key, record['response_ref']['value_safe'])
            return record['response_ref']
        current = conn.execute('''SELECT * FROM user_memories WHERE user_id=%s AND key=%s
            AND (expires_at IS NULL OR expires_at>now()) FOR UPDATE''', (actor, key)).fetchone()
        def remember(response):
            digest = hashlib.sha256(json.dumps([key, value]).encode()).hexdigest()
            conn.execute('''INSERT INTO idempotency_records(actor_id,route,key,payload_hash,response_ref,expires_at)
                VALUES(%s,%s,%s,%s,%s,now()+interval '90 days')''', (actor, route, token, digest, Jsonb(response)))
            return response
        current_valid = True
        if current and is_note_key(key):
            try:
                validate(key, current['value_safe'])
            except ApiError:
                current_valid = False
        if keep:
            return remember({'status': 'kept', 'key': key,
                             'value_safe': current['value_safe'] if current and current_valid else None})
        equivalent = (current and current_valid and is_note_key(key) and equivalent_value is not None
                      and same_value(key, current['value_safe'], equivalent_value))
        if current and current_valid and (same_value(key, current['value_safe'], value) or equivalent):
            # A repeated preference is a no-op: preserve version, timestamp and TTL.
            return remember({'status': 'unchanged', **view(current)})
        if is_note_key(key):
            require_review(value, reviewed_note)
        expected = {'id': str(current['id']), 'version': current['version']} if current else {'id': None, 'version': None}
        if (current and confirmation is None) or (confirmation is not None and confirmation != expected):
            previous = view(current) if current else None
            if previous and not current_valid:
                previous['value_safe'] = '[Nội dung cũ không hợp lệ; cần cập nhật hoặc xóa]'
            return {'status': 'confirmation_required', 'key': key, 'proposed_value': value,
                    'existing': previous, 'expected': expected,
                    'changed_while_waiting': confirmation is not None}
        if is_note_key(key) and current is None:
            count = conn.execute('''SELECT count(*) AS n FROM user_memories WHERE user_id=%s
                AND key LIKE 'presentation.%%' AND (expires_at IS NULL OR expires_at>now())''', (actor,)).fetchone()['n']
            if count >= MAX_NOTES:
                raise ApiError(422, 'MEMORY_LIMIT_REACHED', 'Bộ nhớ trình bày đã đủ 12 mục; hãy sửa hoặc xóa một mục hiện có.')
        row = conn.execute('''INSERT INTO user_memories(user_id,key,value_safe,expires_at)
            VALUES(%s,%s,%s,now()+interval '90 days') ON CONFLICT(user_id,key) DO UPDATE
            SET value_safe=EXCLUDED.value_safe,version=user_memories.version+1,updated_at=now(),expires_at=EXCLUDED.expires_at
            RETURNING *''', (actor, key, Jsonb(value))).fetchone()
        return remember({'status': 'saved', **view(row)})


def defaults(items, principal):
    values = {}
    for item in items:
        try:
            values[item['key']] = validate(item['key'], item['value_safe'])
        except ApiError:
            continue
    region = REGIONS.get(values.get('default_region'))
    if principal.role == 'regional_manager' and region != principal.assigned_region:
        values.pop('default_region', None)
    return values
