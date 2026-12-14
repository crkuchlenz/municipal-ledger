# Municipal Ledger local Postgres platform (DRAFT)

Box-only draft by ML Platform & DevOps, Dec 13 2026. Not applied to Charles's machine.
Follows `poc-plan.md`: one Postgres 16 with schemas bronze / silver / gold and roles
ml_ingest (bronze rw), ml_transform (read bronze, write silver/gold), ml_api_ro (gold read only).

## Files
- `docker-compose.yml` - Postgres 16 (postgres:16-alpine), named volume `pgdata`, healthcheck, port 5433 on 127.0.0.1 only, `./db/init` mounted read-only.
- `db/init/01-schemas.sql` - schemas bronze/silver/gold plus `reference` and `reference_staging` (admin-owned; ml_transform reads reference), NOLOGIN groups `ml_grp_ingest|transform|api_ro`, grants, PUBLIC revoked on the database and schema public, default privileges for admin-created objects.
- `db/init/02-roles-and-grants.sh` - LOGIN roles `ml_ingest`, `ml_transform`, `ml_api_ro`, `ml_reference_loader` (members of the groups), passwords from env; default privileges for objects they create.
- `.env.example` - sanitized full replacement for the repo's .env.example (all key names, every value blank).
- `dlt-destination.patch.md` - proposed env + one small code change for per-pipeline dlt credentials.
- `.gitignore.additions` - lines to ADD to the existing .gitignore.
- `GIT_PROPOSAL.md` - git init + private remote; every step needs Charles's OK.

## Reconciliation with the existing repo (from the box snapshot repo-snapshot/)
Existing `docker-compose.yml`: postgres:16-alpine; user/password/db hardcoded as `municipal_ledger`;
port `"5433:5432"` (listens on ALL interfaces); volume `pgdata`; healthcheck. This draft keeps the
image, volume key and port 5433, moves credentials to .env, binds 127.0.0.1 only, adds init scripts.
Existing pipelines load dlt dataset `reference` (e.g. `reference.counties`) as user `municipal_ledger` on port 5433.
Lead decision: `reference` stays its own schema for lookup/seed data; ml_transform can read it.
Existing `.env` is not in the snapshot, so the sanitized `.env.example` covers the snapshot `.env.example` keys plus platform keys only.
Existing `.env.example` appears to contain a real-looking SMTP password value (not repeated here). Scrub it before any commit.

## Bring-up (one command, after .env exists)
```bash
cp .env.example .env     # fill in values; never commit .env
docker compose up -d
```
Init scripts run ONLY on the first start of an EMPTY volume. If an existing `pgdata` volume
already holds a database, apply them by hand instead:
```bash
docker compose exec -T postgres psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -v ON_ERROR_STOP=1 -f /docker-entrypoint-initdb.d/01-schemas.sql
docker compose exec -T postgres sh /docker-entrypoint-initdb.d/02-roles-and-grants.sh
```
Both scripts are safe to re-run (roles are created only if missing; re-running does not change existing passwords).

## Verify
```bash
docker compose ps                                   # STATUS should say (healthy)
docker compose exec postgres psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -c '\dn'   # bronze silver gold reference
docker compose exec postgres psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -c '\du'   # ml_* roles

# ml_api_ro reads gold
docker compose exec -e PGPASSWORD="$ML_API_RO_PASSWORD" postgres psql -h 127.0.0.1 -U ml_api_ro -d "$POSTGRES_DB" -c 'select 1'
# ml_api_ro must NOT read bronze (expect: permission denied for schema bronze)
docker compose exec -e PGPASSWORD="$ML_API_RO_PASSWORD" postgres psql -h 127.0.0.1 -U ml_api_ro -d "$POSTGRES_DB" -c 'select * from bronze.ramsey_expenditures limit 1'

# port is local only (expect 127.0.0.1:5433, never 0.0.0.0:5433)
ss -ltn | grep 5433
```

## Reset (destroys local DB data; needs Charles's OK on his machine)
```bash
docker compose down -v
```

## Notes / still open
- Privacy: ml_api_ro reads gold only, but a gold view runs with its owner's rights, so gold must contain only masked columns (gold.payment_public). Raw individual payee names stay in bronze/silver.
- Bronze is append-only by convention (dlt append disposition); ml_ingest keeps UPDATE/DELETE for dlt's own staging tables. Revisit later (lead decision).
- Port: 5433 bound to 127.0.0.1 only (lead decision).
- dbt draft profiles default ML_PG_PORT to 5432; decided port is 5433. Set ML_PG_PORT=5433 in .env.
- Password rotation for the ml_* roles is manual (ALTER ROLE ... PASSWORD), not handled by init.

## Roles
| Login role | Group (NOLOGIN) | Rights |
|---|---|---|
| ml_ingest | ml_grp_ingest | bronze read/write (dlt bronze loads) |
| ml_transform | ml_grp_transform | read bronze + reference, write silver/gold |
| ml_api_ro | ml_grp_api_ro | read gold only |
| ml_reference_loader | ml_grp_reference_loader | write `reference` (+ `reference_staging`) only; used by mn_counties and county_access_survey |

No pipeline uses the admin role (POSTGRES_USER).

## dlt credentials per pipeline (lead decision)
- Shared `DESTINATION__POSTGRES__CREDENTIALS__USERNAME/PASSWORD` = `ml_ingest` (bronze loads).
- `mn_counties` and `county_access_survey` use pipeline-scoped keys
  `MN_COUNTIES__DESTINATION__POSTGRES__CREDENTIALS__USERNAME/PASSWORD` and
  `COUNTY_ACCESS_SURVEY__DESTINATION__POSTGRES__CREDENTIALS__USERNAME/PASSWORD` = `ml_reference_loader`.
  Verified with dlt 1.27.2 (requirements.txt version) on the box.
- `county_access_survey/source.py` reads `reference.counties` via psycopg2 with the shared keys directly,
  so it needs the small patch in `dlt-destination.patch.md` to read the scoped keys.
- Both reference pipelines use dlt `merge`, which uses a `reference_staging` schema; init pre-creates it.
- Details and diffs: `dlt-destination.patch.md`.

## Box test notes (Dec 13 2026)
Tested with toy dlt pipelines named `mn_counties`, `county_access_survey` (dataset reference) and `ramsey_bronze`
(dataset bronze). Table owners in Postgres showed which role each pipeline connected as.
