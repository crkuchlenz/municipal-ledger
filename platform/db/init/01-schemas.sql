-- 01-schemas.sql : Municipal Ledger lakehouse PoC
-- Runs once, on first init of an empty volume, as POSTGRES_USER on POSTGRES_DB
-- (the postgres image runs *.sql via psql with ON_ERROR_STOP=1).
-- Creates the layer schemas and NOLOGIN group roles that hold privileges.
-- Login roles are created in 02-roles-and-grants.sh from env passwords.

-- Lock down defaults: PUBLIC must not connect to the DB or use schema public.
DO $$
BEGIN
  EXECUTE format('REVOKE ALL ON DATABASE %I FROM PUBLIC', current_database());
END
$$;
REVOKE ALL ON SCHEMA public FROM public;

CREATE SCHEMA IF NOT EXISTS bronze;  -- raw as landed by dlt (append-only by contract)
CREATE SCHEMA IF NOT EXISTS silver;  -- canonical model
CREATE SCHEMA IF NOT EXISTS gold;    -- API-facing, masked, versioned (v1)
-- reference: lookup and seed data (e.g. reference.counties). Admin (POSTGRES_USER) owns it.
CREATE SCHEMA IF NOT EXISTS reference;
-- reference_staging: dlt creates <dataset>_staging for write_disposition="merge", which both
-- reference pipelines (mn_counties, county_access_survey) use. Pre-created so the loader
-- does not need CREATE on the database.
CREATE SCHEMA IF NOT EXISTS reference_staging;
-- extensions: home for Postgres extensions, kept out of public (which PUBLIC cannot use).
CREATE SCHEMA IF NOT EXISTS extensions;
REVOKE ALL ON SCHEMA bronze, silver, gold, reference, reference_staging, extensions FROM public;

-- pg_trgm: trigram matching, used by ml_transform for a GIN index on
-- gold.transaction_public.payee_name (gin_trgm_ops). Owned by admin (POSTGRES_USER).
CREATE EXTENSION IF NOT EXISTS pg_trgm WITH SCHEMA extensions;

-- Group roles (NOLOGIN). Privileges live here; login roles inherit them.
DO $$
BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'ml_grp_ingest') THEN
    CREATE ROLE ml_grp_ingest NOLOGIN;
  END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'ml_grp_transform') THEN
    CREATE ROLE ml_grp_transform NOLOGIN;
  END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'ml_grp_api_ro') THEN
    CREATE ROLE ml_grp_api_ro NOLOGIN;
  END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'ml_grp_reference_loader') THEN
    CREATE ROLE ml_grp_reference_loader NOLOGIN;
  END IF;
END
$$;

-- ml_grp_ingest: write bronze (dlt needs CREATE to land/evolve tables and _dlt_* tables).
-- TEMP kept so client libraries that use temp tables keep working.
DO $$
BEGIN
  EXECUTE format('GRANT CONNECT, TEMP ON DATABASE %I TO ml_grp_ingest, ml_grp_transform, ml_grp_api_ro, ml_grp_reference_loader', current_database());
END
$$;
GRANT USAGE, CREATE ON SCHEMA bronze TO ml_grp_ingest;

-- ml_grp_transform: read bronze, write silver + gold (dbt creates models there)
GRANT USAGE ON SCHEMA bronze TO ml_grp_transform;
GRANT USAGE, CREATE ON SCHEMA silver, gold TO ml_grp_transform;

-- ml_grp_api_ro: read gold only
GRANT USAGE ON SCHEMA gold TO ml_grp_api_ro;

-- extensions: transform needs the pg_trgm operator classes to build trigram indexes.
GRANT USAGE ON SCHEMA extensions TO ml_grp_transform;

-- reference: ml_grp_transform may read it (lookup/seed data). ml_ingest and ml_api_ro get nothing.
GRANT USAGE ON SCHEMA reference TO ml_grp_transform;

-- ml_grp_reference_loader: write reference only (mn_counties, county_access_survey). Nothing on bronze/silver/gold.
GRANT USAGE, CREATE ON SCHEMA reference, reference_staging TO ml_grp_reference_loader;

-- Existing objects (none on a fresh DB, but harmless and explicit)
-- UPDATE/DELETE kept for dlt staging; bronze append-only by convention
GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA bronze TO ml_grp_ingest;
GRANT SELECT ON ALL TABLES IN SCHEMA bronze TO ml_grp_transform;
GRANT ALL ON ALL TABLES IN SCHEMA silver, gold TO ml_grp_transform;
-- ml_grp_api_ro gets NO schema-wide SELECT on gold (RC-01 audit, Dec 28 2026). See the
-- table-level grant block at the end of this file.
GRANT SELECT ON ALL TABLES IN SCHEMA reference TO ml_grp_transform;
GRANT SELECT ON ALL SEQUENCES IN SCHEMA reference TO ml_grp_transform;
GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA reference TO ml_grp_reference_loader;
GRANT USAGE, SELECT, UPDATE ON ALL SEQUENCES IN SCHEMA reference TO ml_grp_reference_loader;
GRANT ALL ON ALL TABLES IN SCHEMA reference_staging TO ml_grp_reference_loader;
GRANT ALL ON ALL SEQUENCES IN SCHEMA reference_staging TO ml_grp_reference_loader;

-- Default privileges for objects created by the admin/superuser (e.g. migrations).
-- Default privileges for objects created by the login roles are in 02, after they exist.
ALTER DEFAULT PRIVILEGES FOR ROLE current_user IN SCHEMA bronze
GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO ml_grp_ingest;
ALTER DEFAULT PRIVILEGES FOR ROLE current_user IN SCHEMA bronze
GRANT SELECT ON TABLES TO ml_grp_transform;
ALTER DEFAULT PRIVILEGES FOR ROLE current_user IN SCHEMA bronze
GRANT USAGE, SELECT, UPDATE ON SEQUENCES TO ml_grp_ingest;
ALTER DEFAULT PRIVILEGES FOR ROLE current_user IN SCHEMA bronze
GRANT SELECT ON SEQUENCES TO ml_grp_transform;

ALTER DEFAULT PRIVILEGES FOR ROLE current_user IN SCHEMA silver, gold
GRANT ALL ON TABLES TO ml_grp_transform;
ALTER DEFAULT PRIVILEGES FOR ROLE current_user IN SCHEMA silver, gold
GRANT ALL ON SEQUENCES TO ml_grp_transform;
-- (No default SELECT for ml_grp_api_ro on gold: see end of file.)

-- reference objects created by admin: future tables/views readable by transform
ALTER DEFAULT PRIVILEGES FOR ROLE current_user IN SCHEMA reference
GRANT SELECT ON TABLES TO ml_grp_transform;
ALTER DEFAULT PRIVILEGES FOR ROLE current_user IN SCHEMA reference
GRANT SELECT ON SEQUENCES TO ml_grp_transform;
-- reference objects created by admin: future tables writable by the reference loader
ALTER DEFAULT PRIVILEGES FOR ROLE current_user IN SCHEMA reference
GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO ml_grp_reference_loader;
ALTER DEFAULT PRIVILEGES FOR ROLE current_user IN SCHEMA reference
GRANT USAGE, SELECT, UPDATE ON SEQUENCES TO ml_grp_reference_loader;
-- reference_staging objects created by admin
ALTER DEFAULT PRIVILEGES FOR ROLE current_user IN SCHEMA reference_staging
GRANT ALL ON TABLES TO ml_grp_reference_loader;
ALTER DEFAULT PRIVILEGES FOR ROLE current_user IN SCHEMA reference_staging
GRANT ALL ON SEQUENCES TO ml_grp_reference_loader;

-- ---------------------------------------------------------------------------
-- ml_grp_api_ro reads gold.transaction_public ONLY (RC-03 criterion, RC-01 audit).
-- Earlier drafts granted SELECT on ALL tables in gold, including via default
-- privileges, so any future gold table (including dbt's __dbt_backup / __dbt_tmp
-- swap tables while they exist) would have been readable by the API role.
-- Now:
--   * schema USAGE stays (needed to resolve gold.transaction_public);
--   * the broad grants are revoked, also on databases created by earlier drafts;
--   * SELECT is granted on gold.transaction_public only, if it exists;
--   * dbt re-grants it after every gold swap through the model's `grants:` config
--     (gold_table calls apply_grants on the new table inside the swap transaction).
--     RC-03 adds to dbt/models/gold/transaction_public.sql:
--       {{ config(materialized='gold_table', grants={'select': ['ml_grp_api_ro']}) }}
--   * any future public gold relation must be granted explicitly the same way.
-- Idempotent: safe to rerun on an existing database.
REVOKE SELECT ON ALL TABLES IN SCHEMA gold FROM ml_grp_api_ro;
ALTER DEFAULT PRIVILEGES FOR ROLE current_user IN SCHEMA gold
REVOKE SELECT ON TABLES FROM ml_grp_api_ro;
DO $$
BEGIN
  IF to_regclass('gold.transaction_public') IS NOT NULL THEN
    GRANT SELECT ON TABLE gold.transaction_public TO ml_grp_api_ro;
  END IF;
END
$$;
