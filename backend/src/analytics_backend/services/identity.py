from uuid import UUID
from argon2 import PasswordHasher
from argon2.exceptions import VerificationError, InvalidHashError
from analytics_db_tools.policy import principal_from_user
from .errors import ApiError

HASHER = PasswordHasher()
_DUMMY = HASHER.hash('not-a-user-password')


def display_user(row):
    region = {'BAC': 'north', 'TRUNG': 'central', 'NAM': 'south'}.get(row['region_scope'], 'hr' if row['role'] == 'hr_staff' else 'all')
    return dict(id=str(row['id']), username=row.get('username'), display_name=row['display_name'],
                role=row['role'], region_scope=region, scopes=row['scopes'], enabled=row['enabled'])


class IdentityService:
    def __init__(self, db):
        self.db = db

    def user(self, user_id):
        try:
            UUID(user_id)
        except (ValueError, TypeError):
            raise ApiError(401, 'INVALID_IDENTITY', 'Vui lòng chọn tài khoản demo hợp lệ.') from None
        with self.db.connect() as conn:
            row = conn.execute('SELECT * FROM demo_users WHERE id=%s AND enabled', (user_id,)).fetchone()
        if not row:
            raise ApiError(401, 'INVALID_IDENTITY', 'Tài khoản demo không hợp lệ.')
        return row

    def users(self):
        with self.db.connect() as conn:
            rows = conn.execute('''SELECT u.*,c.username FROM demo_users u LEFT JOIN demo_user_credentials c ON c.user_id=u.id
                WHERE u.enabled ORDER BY u.display_name''').fetchall()
        return [display_user(row) for row in rows]

    def login(self, username, password):
        with self.db.connect() as conn:
            row = conn.execute('''SELECT u.*,c.username,c.password_hash FROM demo_user_credentials c
                JOIN demo_users u ON u.id=c.user_id WHERE c.username=%s OR u.id::text=%s''', (username.strip().lower(), username.strip())).fetchone()
        try:
            verified = HASHER.verify(row['password_hash'] if row else _DUMMY, password)
        except (VerificationError, InvalidHashError):
            verified = False
        if not verified or not row or not row['enabled']:
            raise ApiError(401, 'INVALID_CREDENTIALS', 'Tài khoản hoặc mật khẩu không chính xác.')
        return display_user(row)
