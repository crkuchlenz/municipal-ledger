-- Run as superuser against the postgres db, AFTER seed_fixture.sql.
-- ml_api_alias   = contract minus is_masked (only the deprecated payee_is_masked alias).
-- ml_api_notype  = contract minus transaction_type.
-- ml_api_oldname = only the deprecated alias name gold.payment_public exists (made by seed_fixture.sql).
DROP DATABASE IF EXISTS ml_api_alias;
CREATE DATABASE ml_api_alias TEMPLATE ml_api_test;
\connect ml_api_alias
DROP VIEW gold.payment_public;
ALTER TABLE gold.transaction_public DROP COLUMN is_masked;
CREATE VIEW gold.payment_public AS SELECT * FROM gold.transaction_public;
GRANT SELECT ON gold.payment_public TO ml_api_ro;
\connect postgres
DROP DATABASE IF EXISTS ml_api_notype;
CREATE DATABASE ml_api_notype TEMPLATE ml_api_test;
\connect ml_api_notype
DROP VIEW gold.payment_public;
ALTER TABLE gold.transaction_public DROP COLUMN transaction_type;
CREATE VIEW gold.payment_public AS SELECT * FROM gold.transaction_public;
GRANT SELECT ON gold.payment_public TO ml_api_ro;
\connect postgres
