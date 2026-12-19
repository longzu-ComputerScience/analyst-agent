-- Additive application migration; the handed-off analytics_app.sql is unchanged.
CREATE TABLE demo_user_credentials (
    user_id UUID PRIMARY KEY REFERENCES demo_users(id) ON UPDATE RESTRICT ON DELETE RESTRICT,
    username VARCHAR(320) NOT NULL UNIQUE CHECK (username = lower(username)),
    password_hash TEXT NOT NULL CHECK (password_hash LIKE '$argon2id$%'),
    password_updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
COMMENT ON TABLE demo_user_credentials IS 'Local demo login credentials; only Argon2id hashes are stored. Never expose password_hash in APIs.';
