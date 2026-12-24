-- Run as a superuser, inside the database the agent will read.
DO $$ BEGIN
  IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'askdb_reader') THEN
    CREATE ROLE askdb_reader LOGIN PASSWORD 'askdb_reader';
  END IF;
  EXECUTE format('REVOKE TEMPORARY ON DATABASE %I FROM PUBLIC', current_database());
END $$;
REVOKE CREATE ON SCHEMA public FROM PUBLIC;
GRANT USAGE ON SCHEMA public TO askdb_reader;
GRANT SELECT ON ALL TABLES IN SCHEMA public TO askdb_reader;
ALTER ROLE askdb_reader SET default_transaction_read_only = on;
