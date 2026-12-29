#!/bin/sh
# 02-roles-and-grants.sh : create LOGIN roles from env passwords and set default
# privileges for objects those login roles create. No password is hardcoded.
# Runs during first init of an empty volume only, as POSTGRES_USER on POSTGRES_DB.
set -eu

for v in ML_INGEST_PASSWORD ML_TRANSFORM_PASSWORD ML_API_RO_PASSWORD ML_REFERENCE_LOADER_PASSWORD; do
  eval "val=\${$v:-}"
  if [ -z "$val" ]; then
    echo "ERROR: $v is empty; set it in .env" >&2
    exit 1
  fi
done

# Passwords go in as psql variables; :'var' quotes them safely as SQL literals.
psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" --no-psqlrc \
  -v ingest_pw="$ML_INGEST_PASSWORD" \
  -v transform_pw="$ML_TRANSFORM_PASSWORD" \
  -v api_pw="$ML_API_RO_PASSWORD" \
  -v refloader_pw="$ML_REFERENCE_LOADER_PASSWORD" <<'SQL'
-- Login roles named as in the PoC plan (ml_ingest, ml_transform, ml_api_ro).
-- Each is a member of its NOLOGIN group and inherits that group's privileges.
SELECT format('CREATE ROLE ml_ingest LOGIN PASSWORD %L NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION INHERIT IN ROLE ml_grp_ingest', :'ingest_pw')
WHERE NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'ml_ingest') \gexec
SELECT format('CREATE ROLE ml_transform LOGIN PASSWORD %L NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION INHERIT IN ROLE ml_grp_transform', :'transform_pw')
WHERE NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'ml_transform') \gexec
SELECT format('CREATE ROLE ml_api_ro LOGIN PASSWORD %L NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION INHERIT IN ROLE ml_grp_api_ro', :'api_pw')
WHERE NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'ml_api_ro') \gexec
SELECT format('CREATE ROLE ml_reference_loader LOGIN PASSWORD %L NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION INHERIT IN ROLE ml_grp_reference_loader', :'refloader_pw')
WHERE NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'ml_reference_loader') \gexec

-- dlt connects as ml_ingest and creates bronze tables -> transform must be able to read them
-- Bronze is append-only by convention (dlt write_disposition=append); UPDATE/DELETE stay granted for dlt's own staging/_dlt_* tables.
ALTER DEFAULT PRIVILEGES FOR ROLE ml_ingest IN SCHEMA bronze
  GRANT SELECT ON TABLES TO ml_grp_transform;
ALTER DEFAULT PRIVILEGES FOR ROLE ml_ingest IN SCHEMA bronze
  GRANT SELECT ON SEQUENCES TO ml_grp_transform;

-- dbt connects as ml_transform and creates silver/gold objects -> API reads gold
ALTER DEFAULT PRIVILEGES FOR ROLE ml_transform IN SCHEMA silver, gold
  GRANT ALL ON TABLES TO ml_grp_transform;
ALTER DEFAULT PRIVILEGES FOR ROLE ml_transform IN SCHEMA silver, gold
  GRANT USAGE, SELECT, UPDATE ON SEQUENCES TO ml_grp_transform;
-- ml_transform's new gold tables are NOT readable by ml_grp_api_ro by default.
-- Only gold.transaction_public is granted, by dbt `grants:` after each swap (see 01).
ALTER DEFAULT PRIVILEGES FOR ROLE ml_transform IN SCHEMA gold
  REVOKE SELECT ON TABLES FROM ml_grp_api_ro;

-- reference tables created by ml_reference_loader (dlt) -> transform must be able to read them
ALTER DEFAULT PRIVILEGES FOR ROLE ml_reference_loader IN SCHEMA reference
  GRANT SELECT ON TABLES TO ml_grp_transform;
ALTER DEFAULT PRIVILEGES FOR ROLE ml_reference_loader IN SCHEMA reference
  GRANT SELECT ON SEQUENCES TO ml_grp_transform;

-- Keep search_path predictable; public is not on it
ALTER ROLE ml_ingest SET search_path = bronze;
ALTER ROLE ml_transform SET search_path = silver, gold, bronze, extensions;
ALTER ROLE ml_api_ro SET search_path = gold;
-- JIT costs more than it saves on the API's short queries (measured 50-65 ms per query).
ALTER ROLE ml_api_ro SET jit = off;
-- An API session left idle inside a transaction blocks dbt's gold swap and queues readers behind it.
ALTER ROLE ml_api_ro SET idle_in_transaction_session_timeout = '5s';
-- Data fits in cache on SSD; with this the planner picks the fiscal-year index (measured by the API).
ALTER ROLE ml_api_ro SET random_page_cost = 1.1;
ALTER ROLE ml_reference_loader SET search_path = reference;
-- Keep ml_grp_api_ro limited to gold.transaction_public (same block as in 01; idempotent).
REVOKE SELECT ON ALL TABLES IN SCHEMA gold FROM ml_grp_api_ro;
DO $$
BEGIN
  IF to_regclass('gold.transaction_public') IS NOT NULL THEN
    GRANT SELECT ON TABLE gold.transaction_public TO ml_grp_api_ro;
  END IF;
END
$$;
SQL

echo "02-roles-and-grants.sh: login roles ml_ingest, ml_transform, ml_api_ro, ml_reference_loader created"
