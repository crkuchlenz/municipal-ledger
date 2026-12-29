-- Guard: only on the API scratch server, never the platform DB.
-- Local scratch listens on 55433. GitHub Actions maps that host port to container port 5432.
DO $guard$ BEGIN
  IF inet_server_port() NOT IN (55433, 5432) OR current_database() = 'municipal_ledger' THEN
    RAISE EXCEPTION 'make_contract_db.sql may only run on the scratch server, connected to % on port %', current_database(), inet_server_port();
  END IF;
END $guard$;
-- Run as superuser against the postgres db, AFTER seed_fixture.sql.
-- ml_api_alias   = contract minus is_masked (the API must refuse to serve).
-- ml_api_notype  = contract minus transaction_type.
DROP DATABASE IF EXISTS ml_api_alias;
CREATE DATABASE ml_api_alias TEMPLATE ml_api_test;
\connect ml_api_alias
ALTER TABLE gold.transaction_public DROP COLUMN is_masked;
\connect postgres
DROP DATABASE IF EXISTS ml_api_notype;
CREATE DATABASE ml_api_notype TEMPLATE ml_api_test;
\connect ml_api_notype
ALTER TABLE gold.transaction_public DROP COLUMN transaction_type;
\connect postgres
