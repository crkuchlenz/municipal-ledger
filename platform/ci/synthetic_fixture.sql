-- platform/ci/synthetic_fixture.sql
-- Synthetic data for CI and local platform checks. No real transactions, no real people.
-- Run as the admin user on a freshly initialized platform database, AFTER
-- platform/db/init/01-schemas.sql and 02-roles-and-grants.sh.

SET ROLE ml_ingest;
CREATE TABLE bronze.ramsey_expenditures (
    id BIGSERIAL PRIMARY KEY,
    fiscal_year INTEGER,
    amount_text TEXT,
    payee_text TEXT,
    _dlt_load_id TEXT
);
INSERT INTO bronze.ramsey_expenditures (fiscal_year, amount_text, payee_text, _dlt_load_id)
SELECT
    2023 + (g % 3) AS fiscal_year,
    ((g % 97) * 1.25 - 10)::NUMERIC(14, 2)::TEXT AS amount_text,
    'Synthetic vendor ' || (g % 20) AS payee_text,
    'ci_load_' || (g % 2) AS _dlt_load_id
FROM GENERATE_SERIES(1, 600) AS g;
RESET ROLE;

SET ROLE ml_transform;
CREATE TABLE silver.transaction (
    transaction_id TEXT PRIMARY KEY,
    fiscal_year INTEGER,
    amount NUMERIC(14, 2)
);
INSERT INTO silver.transaction
SELECT
    't' || g AS transaction_id,
    2023 + (g % 3) AS fiscal_year,
    ((g % 97) * 1.25 - 10)::NUMERIC(14, 2) AS amount
FROM GENERATE_SERIES(1, 600) AS g;

CREATE TABLE gold.transaction_public (
    transaction_id TEXT PRIMARY KEY,
    fiscal_year INTEGER,
    amount NUMERIC(14, 2),
    payee_name TEXT
);
INSERT INTO gold.transaction_public
SELECT
    t.transaction_id,
    t.fiscal_year,
    t.amount,
    CASE WHEN g % 5 = 0 THEN 'Private individual' ELSE 'Synthetic vendor ' || (g % 20) END AS payee_name
FROM silver.transaction AS t
INNER JOIN GENERATE_SERIES(1, 600) AS g ON t.transaction_id = 't' || g;
CREATE INDEX gold_tp_payee_name_trgm_idx ON gold.transaction_public USING gin (payee_name extensions.gin_trgm_ops);

-- A second gold table that ml_api_ro must NOT be able to read.
CREATE TABLE gold.internal_audit (
    id INTEGER PRIMARY KEY,
    note TEXT
);
INSERT INTO gold.internal_audit VALUES (1, 'synthetic');

-- What dbt does after each gold swap once RC-03 adds grants: {'select': ['ml_grp_api_ro']}.
GRANT SELECT ON gold.transaction_public TO ml_grp_api_ro;
RESET ROLE;

SET ROLE ml_reference_loader;
CREATE TABLE reference.counties (
    county_id INTEGER PRIMARY KEY,
    county_name TEXT
);
INSERT INTO reference.counties
SELECT
    g AS county_id,
    'Synthetic county ' || g AS county_name
FROM GENERATE_SERIES(1, 87) AS g;
RESET ROLE;
