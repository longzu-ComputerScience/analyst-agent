\set ON_ERROR_STOP on

-- Read passwords without embedding them in SQL files or psql command arguments.
\getenv analytics_migrator_password ANALYTICS_MIGRATOR_PASSWORD
\getenv app_migrator_password APP_MIGRATOR_PASSWORD
\getenv rag_migrator_password RAG_MIGRATOR_PASSWORD
\getenv loader_password LOADER_PASSWORD
\getenv mcp_reader_password MCP_READER_PASSWORD
\getenv mcp_app_access_password MCP_APP_ACCESS_PASSWORD
\getenv app_runtime_password APP_RUNTIME_PASSWORD
\getenv rag_reader_password RAG_READER_PASSWORD
\getenv rag_writer_password RAG_WRITER_PASSWORD

CREATE ROLE analytics_migrator LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS PASSWORD :'analytics_migrator_password';
CREATE ROLE app_migrator LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS PASSWORD :'app_migrator_password';
CREATE ROLE rag_migrator LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS PASSWORD :'rag_migrator_password';
CREATE ROLE data_loader LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS PASSWORD :'loader_password';
CREATE ROLE mcp_reader LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS PASSWORD :'mcp_reader_password';
CREATE ROLE mcp_app_access LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS PASSWORD :'mcp_app_access_password';
CREATE ROLE app_runtime LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS PASSWORD :'app_runtime_password';
CREATE ROLE rag_reader LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS PASSWORD :'rag_reader_password';
CREATE ROLE rag_writer LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS PASSWORD :'rag_writer_password';

CREATE DATABASE vietket_analytics OWNER analytics_migrator;
CREATE DATABASE analytics_app OWNER app_migrator;
CREATE DATABASE analytics_rag OWNER rag_migrator;

-- PUBLIC includes every role. Revoke default CONNECT/TEMP before selective grants.
REVOKE ALL ON DATABASE vietket_analytics FROM PUBLIC;
REVOKE ALL ON DATABASE analytics_app FROM PUBLIC;
REVOKE ALL ON DATABASE analytics_rag FROM PUBLIC;
REVOKE CONNECT, TEMPORARY ON DATABASE postgres FROM PUBLIC;
REVOKE CONNECT, TEMPORARY ON DATABASE template1 FROM PUBLIC;
GRANT CONNECT ON DATABASE vietket_analytics TO analytics_migrator, data_loader, mcp_reader;
GRANT CONNECT ON DATABASE analytics_app TO app_migrator, app_runtime, mcp_app_access;
GRANT CONNECT ON DATABASE analytics_rag TO rag_migrator, rag_reader, rag_writer;

ALTER DATABASE vietket_analytics SET timezone = 'Asia/Ho_Chi_Minh';
ALTER DATABASE analytics_app SET timezone = 'Asia/Ho_Chi_Minh';
ALTER DATABASE analytics_rag SET timezone = 'Asia/Ho_Chi_Minh';

ALTER ROLE mcp_reader IN DATABASE vietket_analytics SET default_transaction_read_only = on;
ALTER ROLE mcp_reader IN DATABASE vietket_analytics SET statement_timeout = '30s';
ALTER ROLE mcp_reader IN DATABASE vietket_analytics SET lock_timeout = '5s';
ALTER ROLE mcp_reader IN DATABASE vietket_analytics SET idle_in_transaction_session_timeout = '60s';
ALTER ROLE rag_reader IN DATABASE analytics_rag SET default_transaction_read_only = on;
ALTER ROLE rag_reader IN DATABASE analytics_rag SET statement_timeout = '30s';

\connect vietket_analytics
REVOKE ALL ON SCHEMA public FROM PUBLIC;
GRANT USAGE ON SCHEMA public TO data_loader, mcp_reader;
-- Apply to tables/sequences created later by the dedicated migration account.
ALTER DEFAULT PRIVILEGES FOR ROLE analytics_migrator IN SCHEMA public
    GRANT SELECT ON TABLES TO mcp_reader;
ALTER DEFAULT PRIVILEGES FOR ROLE analytics_migrator IN SCHEMA public
    GRANT SELECT, INSERT, UPDATE, DELETE, TRUNCATE ON TABLES TO data_loader;
ALTER DEFAULT PRIVILEGES FOR ROLE analytics_migrator IN SCHEMA public
    GRANT USAGE, SELECT ON SEQUENCES TO data_loader;
-- Future application functions are not callable by all roles automatically.
ALTER DEFAULT PRIVILEGES FOR ROLE analytics_migrator
    REVOKE EXECUTE ON FUNCTIONS FROM PUBLIC;

\connect analytics_app
REVOKE ALL ON SCHEMA public FROM PUBLIC;
GRANT USAGE ON SCHEMA public TO app_runtime;
GRANT USAGE ON SCHEMA public TO mcp_app_access;
ALTER DEFAULT PRIVILEGES FOR ROLE app_migrator IN SCHEMA public
    GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO app_runtime;
ALTER DEFAULT PRIVILEGES FOR ROLE app_migrator IN SCHEMA public
    GRANT USAGE, SELECT ON SEQUENCES TO app_runtime;
ALTER DEFAULT PRIVILEGES FOR ROLE app_migrator
    REVOKE EXECUTE ON FUNCTIONS FROM PUBLIC;
-- UC-09 MCP server: explicit column grants are applied by the analytics_app
-- migrations (002_mcp_app_access.sql, 003_mcp_app_access_approvals.sql); default
-- privileges deliberately exclude mcp_app_access so new tables stay unreadable
-- until granted on purpose.

\connect analytics_rag
CREATE EXTENSION IF NOT EXISTS vector WITH SCHEMA public;
REVOKE ALL ON SCHEMA public FROM PUBLIC;
GRANT USAGE ON SCHEMA public TO rag_reader, rag_writer;
ALTER DEFAULT PRIVILEGES FOR ROLE rag_migrator IN SCHEMA public
    GRANT SELECT ON TABLES TO rag_reader;
ALTER DEFAULT PRIVILEGES FOR ROLE rag_migrator IN SCHEMA public
    GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO rag_writer;
ALTER DEFAULT PRIVILEGES FOR ROLE rag_migrator IN SCHEMA public
    GRANT USAGE, SELECT ON SEQUENCES TO rag_writer;
ALTER DEFAULT PRIVILEGES FOR ROLE rag_migrator
    REVOKE EXECUTE ON FUNCTIONS FROM PUBLIC;

\connect postgres
CREATE SCHEMA bootstrap;
REVOKE ALL ON SCHEMA bootstrap FROM PUBLIC;
CREATE TABLE bootstrap.status (
    id integer PRIMARY KEY CHECK (id = 1),
    ready boolean NOT NULL,
    initialized_at timestamptz NOT NULL DEFAULT now()
);
INSERT INTO bootstrap.status (id, ready) VALUES (1, true);
