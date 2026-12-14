# Machine runbook: apply the Postgres platform to the existing pgdata volume

Status: DRAFT, rehearsed on the box only. **Do not run until Municipal Ledger Data relays Charles's OK.**
Run every command from the repo root `~/prj-municipal-ledger` on crkuchlenz-mint, in order, one step at a time.
Never print secret values. Assumes the existing compose is running (postgres:16-alpine, admin `municipal_ledger`,
port 5433 on all interfaces, volume `pgdata`) and holds data.

Set once per shell (not a change):
```bash
cd ~/prj-municipal-ledger
PLATFORM_SRC=<folder holding the approved platform draft: docker-compose.yml, .env.example, db/init/>
```

## 1. Preflight (read-only)
```bash
docker compose ps
docker compose exec -T postgres psql -U municipal_ledger -d municipal_ledger -c "select n.nspname, c.relname, c.relkind, pg_get_userbyid(c.relowner) owner from pg_class c join pg_namespace n on n.oid=c.relnamespace where n.nspname in ('reference','reference_staging') and c.relkind in ('r','p','v','m','S') order by 1,2" -c "select rolname from pg_roles where rolname like 'ml%'" -c "\dn"
for k in POSTGRES_USER POSTGRES_PASSWORD POSTGRES_DB ML_INGEST_PASSWORD ML_TRANSFORM_PASSWORD ML_API_RO_PASSWORD ML_REFERENCE_LOADER_PASSWORD DESTINATION__POSTGRES__CREDENTIALS__USERNAME DESTINATION__POSTGRES__CREDENTIALS__PASSWORD MN_COUNTIES__DESTINATION__POSTGRES__CREDENTIALS__USERNAME MN_COUNTIES__DESTINATION__POSTGRES__CREDENTIALS__PASSWORD COUNTY_ACCESS_SURVEY__DESTINATION__POSTGRES__CREDENTIALS__HOST COUNTY_ACCESS_SURVEY__DESTINATION__POSTGRES__CREDENTIALS__PORT COUNTY_ACCESS_SURVEY__DESTINATION__POSTGRES__CREDENTIALS__DATABASE COUNTY_ACCESS_SURVEY__DESTINATION__POSTGRES__CREDENTIALS__USERNAME COUNTY_ACCESS_SURVEY__DESTINATION__POSTGRES__CREDENTIALS__PASSWORD; do if grep -qE "^$k=.+" .env; then echo "$k: set"; else echo "$k: MISSING"; fi; done
```
Stop if the container is not healthy, or any key is MISSING. Save the owner listing: rollback needs to know the original owners.
Also check `POSTGRES_USER`/`POSTGRES_DB` in .env are `municipal_ledger` and `POSTGRES_PASSWORD` equals the existing admin password
(the volume keeps the password it was created with). Check names only plus equality, without printing:
```bash
grep -qx 'POSTGRES_USER=municipal_ledger' .env && echo user-ok; grep -qx 'POSTGRES_DB=municipal_ledger' .env && echo db-ok
```

## 2. Backup first (outside the repo)
```bash
TS=$(date +%Y%m%d-%H%M); B=~/ml-backups/$TS; mkdir -p "$B" && echo "$B" > /tmp/ml-backup-dir
docker compose exec -T postgres pg_dump -U municipal_ledger -d municipal_ledger -n reference -n reference_staging -Fc > "$B/reference.dump"
docker compose exec -T postgres pg_dump -U municipal_ledger -d municipal_ledger -Fc > "$B/full.dump"
docker compose exec -T postgres pg_dumpall -U municipal_ledger --roles-only > "$B/roles.sql"
cp docker-compose.yml "$B/docker-compose.yml.old"; cp .env "$B/env.old"; cp .env.example "$B/env.example.old"; chmod 600 "$B"/*
ls -l "$B"; docker compose exec -T postgres pg_restore --list < "$B/reference.dump" | grep -c "TABLE DATA"; docker compose exec -T postgres pg_restore --list < "$B/full.dump" | grep -c "TABLE DATA"
```
Stop if either dump is 0 bytes or the TABLE DATA counts are 0. (`env.old` contains secrets; it stays in ~/ml-backups, mode 600.)

## 3. Swap in the new compose, init scripts and .env.example
Same directory name means the same Compose project, so the same `prj-municipal-ledger_pgdata` volume is reused and data stays.
The port changes from all interfaces (`0.0.0.0:5433`) to `127.0.0.1:5433` only.
```bash
B=$(cat /tmp/ml-backup-dir)
cp "$PLATFORM_SRC/docker-compose.yml" docker-compose.yml && cp "$PLATFORM_SRC/.env.example" .env.example && mkdir -p db/init && cp "$PLATFORM_SRC/db/init/01-schemas.sql" "$PLATFORM_SRC/db/init/02-roles-and-grants.sh" db/init/ && chmod +x db/init/02-roles-and-grants.sh
docker compose up -d --wait
docker compose ps --format '{{.Name}} {{.Status}} {{.Ports}}'; sudo docker volume ls | grep pgdata
```
Expect `127.0.0.1:5433->5432/tcp` and the same volume name as before. Init scripts do NOT run on an existing volume; step 4 applies them.

## 4. Apply schemas, roles and grants (idempotent)
```bash
docker compose exec -T postgres psql -U municipal_ledger -d municipal_ledger -v ON_ERROR_STOP=1 -f /docker-entrypoint-initdb.d/01-schemas.sql
docker compose exec -T postgres sh /docker-entrypoint-initdb.d/02-roles-and-grants.sh
```

## 5. Hand existing reference tables to ml_reference_loader
Statements are generated from the catalog, not hardcoded. Covers tables, views, materialized views and sequences in
`reference` and `reference_staging`, including dlt's `_dlt_*` tables. Review the generated list before running it.
```bash
B=$(cat /tmp/ml-backup-dir)
docker compose exec -T postgres psql -U municipal_ledger -d municipal_ledger -Atc "select format('ALTER %s %I.%I OWNER TO ml_reference_loader;', case c.relkind when 'S' then 'SEQUENCE' when 'v' then 'VIEW' when 'm' then 'MATERIALIZED VIEW' else 'TABLE' end, n.nspname, c.relname) from pg_class c join pg_namespace n on n.oid=c.relnamespace where n.nspname in ('reference','reference_staging') and c.relkind in ('r','p','v','m','S') and pg_get_userbyid(c.relowner) <> 'ml_reference_loader' and not (c.relkind='S' and exists (select 1 from pg_depend d where d.objid=c.oid and d.classid='pg_class'::regclass and d.deptype in ('a','i'))) order by n.nspname, c.relname" | tee "$B/owner-change.sql"
docker compose exec -T postgres psql -U municipal_ledger -d municipal_ledger -v ON_ERROR_STOP=1 < "$B/owner-change.sql"
```
Sequences owned by a table column follow their table automatically, so they are skipped in the list.

## 6. Verify
```bash
docker compose exec -T postgres psql -U municipal_ledger -d municipal_ledger -c "select n.nspname, c.relname, pg_get_userbyid(c.relowner) owner from pg_class c join pg_namespace n on n.oid=c.relnamespace where n.nspname in ('reference','reference_staging') and c.relkind in ('r','p','v','m') order by 1,2" -c "select rolname, rolcanlogin from pg_roles where rolname like 'ml%' order by 1"
set -a && . ./.env && set +a
PGPASSWORD="$ML_TRANSFORM_PASSWORD" psql -h 127.0.0.1 -p 5433 -U ml_transform -d municipal_ledger -c "select count(*) from reference.counties"
PGPASSWORD="$ML_API_RO_PASSWORD" psql -h 127.0.0.1 -p 5433 -U ml_api_ro -d municipal_ledger -c "select 1 from reference.counties" ; PGPASSWORD="$ML_INGEST_PASSWORD" psql -h 127.0.0.1 -p 5433 -U ml_ingest -d municipal_ledger -c "select 1 from reference.counties"
.venv/bin/python pipelines/mn_counties/run.py --test
docker compose exec -T postgres psql -U municipal_ledger -d municipal_ledger -c "select schemaname, tablename, tableowner from pg_tables where schemaname like 'reference%' order by 1,2"
ss -ltn | grep 5433
```
Expect: all reference owners `ml_reference_loader`; transform reads; api_ro and ingest get "permission denied";
mn_counties loads (merge) without error; port shows `127.0.0.1:5433` only.
If `psql` client is not installed on the host, run those role checks with `docker compose exec -T -e PGPASSWORD=... postgres psql -h 127.0.0.1 -U <role> -d municipal_ledger -c ...`.
The county_access_survey source.py patch is a separate follow-up commit; until it lands, the survey's Postgres read still uses the shared keys and will fail over to the matrix file.

## Rollback
Restores the old compose, the old .env and .env.example, and the pre-change data. Roles created by step 4 are left in place (harmless, no login used by old code).
```bash
B=$(cat /tmp/ml-backup-dir)   # run from the repo root
cp "$B/docker-compose.yml.old" docker-compose.yml && cp "$B/env.example.old" .env.example && cp "$B/env.old" .env && docker compose up -d --wait
docker compose exec -T postgres pg_restore -U municipal_ledger -d municipal_ledger --clean --if-exists --exit-on-error < "$B/full.dump"
docker compose exec -T postgres psql -U municipal_ledger -d municipal_ledger -c "\dn" -c "select schemaname, tablename, tableowner from pg_tables where schemaname like 'reference%' order by 1,2"
```
The full dump includes bronze/silver/gold only if they existed at backup time; `--clean` drops and recreates the objects in the dump,
so changes made after the backup are lost. The empty bronze, silver and gold schemas created by step 4 remain (they did not exist at backup time); drop them only if Charles agrees. If only `reference` must be rolled back, use `reference.dump` with
`pg_restore --clean --if-exists -n reference -n reference_staging`. Removing `db/init/` is optional; the old compose does not mount it.
