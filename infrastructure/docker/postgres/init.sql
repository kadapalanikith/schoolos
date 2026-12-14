-- Local development only. Runs once when the postgres volume is first created.
-- The app connects as `schoolos_app`, which does NOT own tables, so Row-Level
-- Security is always enforced for application queries. Production roles and
-- secrets are provisioned by infrastructure (see docs/ARCHITECTURE.md), never here.
CREATE ROLE schoolos_app LOGIN PASSWORD 'schoolos_app_dev' NOSUPERUSER NOBYPASSRLS NOCREATEDB NOCREATEROLE;
GRANT CONNECT ON DATABASE schoolos TO schoolos_app;
GRANT USAGE ON SCHEMA public TO schoolos_app;
