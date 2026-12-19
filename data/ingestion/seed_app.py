from uuid import NAMESPACE_URL, uuid5

from psycopg.types.json import Jsonb
from argon2 import PasswordHasher

from .common import emit
from .schema import build_indexes, prepare

DEMO_USERS = (
    ('demo-marketing', 'Nguyễn Thu Trang', 'marketing_analyst', None, ['data:read'], 'trang.nguyen@vietket.vn', 'DEMO_MARKETING_PASSWORD'),
    ('demo-north', 'Quản lý miền Bắc', 'regional_manager', 'BAC', ['data:read'], 'quan.ly.bac@vietket.example', 'DEMO_NORTH_PASSWORD'),
    ('demo-central', 'Quản lý miền Trung', 'regional_manager', 'TRUNG', ['data:read'], 'quan.ly.trung@vietket.example', 'DEMO_CENTRAL_PASSWORD'),
    ('demo-south', 'Lê Hoàng Nam', 'regional_manager', 'NAM', ['data:read'], 'nam.le@vietket.vn', 'DEMO_SOUTH_PASSWORD'),
    ('demo-admin', 'Vũ Minh Đức', 'data_admin', None, ['knowledge:write', 'approval:decide'], 'duc.vu@vietket.vn', 'DEMO_ADMIN_PASSWORD'),
    ('demo-hr', 'Trần Mai Lan', 'hr_staff', None, ['data:sensitive', 'hr:contact:read'], 'lan.tran@vietket.vn', 'DEMO_HR_PASSWORD'),
)
HASHER = PasswordHasher()


def seed(conn, plan, config, reset_password=False):
    exists = conn.execute("SELECT to_regclass('public.demo_user_credentials')").fetchone()[0]
    existing_ids = {str(r[0]) for r in conn.execute('SELECT user_id FROM public.demo_user_credentials')} if exists else set()
    hashes = {}
    # Validate all required secrets before changing schema or user records.
    for alias, _, _, _, _, _, password_key in DEMO_USERS:
        user_id = uuid5(NAMESPACE_URL, f'https://vietket.example/demo-users/{alias}')
        if reset_password or str(user_id) not in existing_ids:
            hashes[str(user_id)] = HASHER.hash(config.demo_password(password_key))
    prepare(conn, plan)
    build_indexes(conn, plan)
    mapping = []
    with conn.transaction():
        for alias, name, role, region, scopes, username, _ in DEMO_USERS:
            user_id = uuid5(NAMESPACE_URL, f'https://vietket.example/demo-users/{alias}')
            conn.execute('''INSERT INTO public.demo_users(id,display_name,role,region_scope,scopes,enabled)
                VALUES (%s,%s,%s,%s,%s,true) ON CONFLICT(id) DO UPDATE
                SET display_name=excluded.display_name,role=excluded.role,
                    region_scope=excluded.region_scope,scopes=excluded.scopes,enabled=true''',
                         (user_id, name, role, region, Jsonb(scopes)))
            if str(user_id) in hashes:
                conn.execute('''INSERT INTO public.demo_user_credentials(user_id,username,password_hash)
                    VALUES(%s,%s,%s) ON CONFLICT(user_id) DO UPDATE SET
                    username=excluded.username,password_hash=excluded.password_hash,password_updated_at=now()''',
                             (user_id, username, hashes[str(user_id)]))
            else:
                conn.execute('UPDATE public.demo_user_credentials SET username=%s WHERE user_id=%s', (username, user_id))
            mapping.append({'demo_alias': alias, 'database_id': str(user_id), 'username': username})
    emit('app_seeded', users=len(mapping), passwords_reset=reset_password, mapping=mapping)
    return mapping
