-- Run as superuser on the `consulta_datos` database AFTER loading the dataset.
-- The agent connects as `consulta_lector`, which can only read: it is the last security layer
-- even if the application's SQL validation failed.

GRANT CONNECT ON DATABASE consulta_datos TO consulta_lector;
GRANT USAGE ON SCHEMA public TO consulta_lector;
GRANT SELECT ON ALL TABLES IN SCHEMA public TO consulta_lector;
ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT SELECT ON TABLES TO consulta_lector;

-- By default every reader session is read-only and has a maximum duration.
ALTER ROLE consulta_lector SET default_transaction_read_only = on;
ALTER ROLE consulta_lector SET statement_timeout = '5s';
