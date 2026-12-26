-- Local development & disposable test database roles only (S04).
-- Runtime roles have no SUPERUSER, no CREATEDB, no CREATEROLE, and no BYPASSRLS.
-- Replace passwords via secret management outside local disposable environments.

DO $$
BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'clinic_migrator') THEN
    CREATE ROLE clinic_migrator LOGIN PASSWORD 'local_dev_only' NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS;
  END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'clinic_app') THEN
    CREATE ROLE clinic_app LOGIN PASSWORD 'local_dev_only' NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS;
  END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'clinic_worker') THEN
    CREATE ROLE clinic_worker LOGIN PASSWORD 'local_dev_only' NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS;
  END IF;
END
$$;

-- PostgreSQL 15+ restricts CREATE on schema public; allow clinic_migrator to own migrations.
GRANT USAGE, CREATE ON SCHEMA public TO clinic_migrator;

-- Required for cross-tenant practitioner overlap GiST exclusion constraint (I01, M1-03).
CREATE EXTENSION IF NOT EXISTS btree_gist;

