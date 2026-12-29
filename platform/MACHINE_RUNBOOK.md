# Machine runbook: migrate crkuchlenz-mint to platform/docker-compose.yml

Status: DRAFT, rehearsed on the box only. **Do not run until Municipal Ledger Data relays Charles's own OK.**
Every step that changes the machine needs that approval, run sequentially, one step at a time.
Never print secret values; check key names only.

## Command convention (use this everywhere)

Run from the repository root, and always name the Compose file and the env file explicitly:

~~~bash
cd ~/prj-municipal-ledger
docker compose --env-file .env -f platform/docker-compose.yml <command>
~~~

- `-f platform/docker-compose.yml` selects the only active Compose definition.
- `--env-file .env` feeds `${...}` interpolation from the repository root `.env`. Without it, Compose looks for `platform/.env` and fails with "required variable ... is missing".
- The service's `env_file: ../.env` passes the same root `.env` into the container. There is one secrets file: the root `.env`. Do not create `platform/.env`.
- `name: prj-municipal-ledger` in the Compose file fixes the project name, so the volume stays `prj-municipal-ledger_pgdata` even though the file lives in `platform/`. Do not pass `-p`.
- If Docker needs sudo on Mint, prefix with `sudo`. `backup.sh` and `restore.sh` detect this themselves.

For shorter commands in one shell session (optional):
~~~bash
dc() { docker compose --env-file .env -f platform/docker-compose.yml "$@"; }
~~~

## What changes

| | Before | After |
|---|---|---|
| Compose file | root `docker-compose.yml` (hardcoded local admin values, `5433:5432` on all interfaces) | `platform/docker-compose.yml` (values from `.env`, `127.0.0.1:5433` only) |
| Init scripts | none mounted | `platform/db/init/` mounted read-only |
| Volume | `prj-municipal-ledger_pgdata` | same volume, preserved |
| Roles | admin only | plus `ml_ingest`, `ml_transform`, `ml_api_ro`, `ml_reference_loader` |

Init scripts run only when the volume is empty. On the existing volume they are applied by hand in step 5.

## 1. Preflight (read-only)
~~~bash
cd ~/prj-municipal-ledger
docker compose ps
docker compose exec -T postgres psql -U municipal_ledger -d municipal_ledger -c "select n.nspname, c.relname, c.relkind, pg_get_userbyid(c.relowner) owner from pg_class c join pg_namespace n on n.oid=c.relnamespace where n.nspname in ('reference','reference_staging') and c.relkind in ('r','p','v','m','S') order by 1,2" -c "select rolname from pg_roles where rolname like 'ml%'" -c "\dn"
docker volume ls | grep pgdata
df -h ~ | tail -1
for k in POSTGRES_USER POSTGRES_PASSWORD POSTGRES_DB ML_INGEST_PASSWORD ML_TRANSFORM_PASSWORD ML_API_RO_PASSWORD ML_REFERENCE_LOADER_PASSWORD DESTINATION__POSTGRES__CREDENTIALS__USERNAME DESTINATION__POSTGRES__CREDENTIALS__PASSWORD MN_COUNTIES__DESTINATION__POSTGRES__CREDENTIALS__USERNAME MN_COUNTIES__DESTINATION__POSTGRES__CREDENTIALS__PASSWORD COUNTY_ACCESS_SURVEY__DESTINATION__POSTGRES__CREDENTIALS__USERNAME COUNTY_ACCESS_SURVEY__DESTINATION__POSTGRES__CREDENTIALS__PASSWORD; do if grep -qE "^$k=.+" .env; then echo "$k: set"; else echo "$k: MISSING"; fi; done
grep -qx 'POSTGRES_USER=municipal_ledger' .env && echo user-ok; grep -qx 'POSTGRES_DB=municipal_ledger' .env && echo db-ok
ls platform/docker-compose.yml platform/db/init/ platform/backup.sh platform/restore.sh
docker compose --env-file .env -f platform/docker-compose.yml config --format json | python3 -c 'import json,sys; c=json.load(sys.stdin); print(c["name"], c["volumes"]["pgdata"]["name"])'
~~~
Stop if the container is not healthy, any key is MISSING, `user-ok`/`db-ok` do not print (the volume keeps the admin user and password it was created with), or the last line is not `prj-municipal-ledger prj-municipal-ledger_pgdata`.
Save the owner listing: rollback needs the original owners. Check free disk: backups need room for the full dump plus the roles file.

## 2. Back up first (outside the repository)
The old container is still running under the root Compose file, so take this backup with the old command:
~~~bash
umask 077; TS=$(date +%Y%m%d-%H%M%S); B=~/ml-backups/premigration-$TS; mkdir -p ~/ml-backups "$B"; chmod 700 ~/ml-backups "$B"; echo "$B" > /tmp/ml-backup-dir
docker compose exec -T postgres pg_dump -U municipal_ledger -d municipal_ledger -Fc > "$B/database.dump"
docker compose exec -T postgres pg_dumpall -U municipal_ledger --roles-only > "$B/roles.sql"
docker compose exec -T postgres pg_dump -U municipal_ledger -d municipal_ledger -n reference -n reference_staging -Fc > "$B/reference.dump"
cp docker-compose.yml "$B/docker-compose.yml.old"; cp .env "$B/env.old"; [ -f .env.example ] && cp .env.example "$B/env.example.old"
( cd "$B" && sha256sum database.dump roles.sql reference.dump > SHA256SUMS )
chmod 600 "$B"/*
ls -l "$B"; docker compose exec -T postgres pg_restore --list < "$B/database.dump" | grep -c 'TABLE DATA'
~~~
Stop if any dump is 0 bytes or the TABLE DATA count is 0. `env.old` contains secrets; it stays in `~/ml-backups`, mode 600.
Optional but recommended: test the restore with the new script once `platform/` is in place (step 4), before changing the database.

## 3. Stop the old stack (keep the volume)
~~~bash
docker compose -f docker-compose.yml stop
docker compose -f docker-compose.yml rm -f postgres
docker volume ls | grep pgdata
~~~
Never use `down -v` or `docker volume rm`. The volume `prj-municipal-ledger_pgdata` must still be listed.

## 4. Retire the root Compose file and start platform/
The approved RC-05 files are already committed under `platform/`. Move the old root file out of the way (git keeps its history):
~~~bash
B=$(cat /tmp/ml-backup-dir)
git mv docker-compose.yml "$B/docker-compose.yml.root-retired" 2>/dev/null || mv docker-compose.yml "$B/docker-compose.yml.root-retired"
ls docker-compose.yml 2>&1   # expect: No such file
docker compose --env-file .env -f platform/docker-compose.yml up -d --wait
docker compose --env-file .env -f platform/docker-compose.yml ps --format '{{.Name}} {{.Status}} {{.Ports}}'
docker inspect prj-municipal-ledger-postgres-1 --format '{{range .Mounts}}{{.Type}} {{.Name}}{{.Source}}{{"\n"}}{{end}}'
ss -ltn | grep 5433
~~~
Expect container `prj-municipal-ledger-postgres-1`, `127.0.0.1:5433->5432/tcp`, and the volume `prj-municipal-ledger_pgdata`.
If the container starts with an empty database, stop: the wrong volume was mounted. Go to Rollback.

Optional restore test into a scratch database (does not touch `municipal_ledger`):
~~~bash
B=$(cat /tmp/ml-backup-dir); platform/restore.sh --from "$B" --verify
~~~

## 5. Apply schemas, roles and grants (idempotent)
~~~bash
docker compose --env-file .env -f platform/docker-compose.yml exec -T postgres psql -U municipal_ledger -d municipal_ledger -v ON_ERROR_STOP=1 -f /docker-entrypoint-initdb.d/01-schemas.sql
docker compose --env-file .env -f platform/docker-compose.yml exec -T postgres sh /docker-entrypoint-initdb.d/02-roles-and-grants.sh
~~~
This also tightens `ml_api_ro`: it keeps USAGE on `gold`, loses SELECT on every gold table, and gets SELECT on `gold.transaction_public` only if that table exists.

**Sequencing with RC-03:** after this step, the next dbt gold swap creates a new `gold.transaction_public` without SELECT for `ml_api_ro`, unless the model has `grants={'select': ['ml_grp_api_ro']}`. Land the RC-03 grants change before or with this migration, or rerun step 5 after each dbt build until RC-03 lands.

## 6. Hand existing reference tables to ml_reference_loader
Statements are generated from the catalog, not hardcoded. Covers tables, views, materialized views and sequences in `reference` and `reference_staging`, including dlt's `_dlt_*` tables. Review the generated list before running it.
~~~bash
B=$(cat /tmp/ml-backup-dir)
docker compose --env-file .env -f platform/docker-compose.yml exec -T postgres psql -U municipal_ledger -d municipal_ledger -Atc "select format('ALTER %s %I.%I OWNER TO ml_reference_loader;', case c.relkind when 'S' then 'SEQUENCE' when 'v' then 'VIEW' when 'm' then 'MATERIALIZED VIEW' else 'TABLE' end, n.nspname, c.relname) from pg_class c join pg_namespace n on n.oid=c.relnamespace where n.nspname in ('reference','reference_staging') and c.relkind in ('r','p','v','m','S') and pg_get_userbyid(c.relowner) <> 'ml_reference_loader' and not (c.relkind='S' and exists (select 1 from pg_depend d where d.objid=c.oid and d.classid='pg_class'::regclass and d.deptype in ('a','i'))) order by n.nspname, c.relname" | tee "$B/owner-change.sql"
docker compose --env-file .env -f platform/docker-compose.yml exec -T postgres psql -U municipal_ledger -d municipal_ledger -v ON_ERROR_STOP=1 < "$B/owner-change.sql"
~~~
Sequences owned by a table column follow their table automatically, so they are skipped in the list.

## 7. Verify
~~~bash
docker compose --env-file .env -f platform/docker-compose.yml exec -T postgres psql -U municipal_ledger -d municipal_ledger -c "select n.nspname, c.relname, pg_get_userbyid(c.relowner) owner from pg_class c join pg_namespace n on n.oid=c.relnamespace where n.nspname in ('reference','reference_staging') and c.relkind in ('r','p','v','m') order by 1,2" -c "select rolname, rolcanlogin from pg_roles where rolname like 'ml%' order by 1"
docker compose --env-file .env -f platform/docker-compose.yml exec -T postgres psql -U municipal_ledger -d municipal_ledger -f /dev/stdin < platform/ci/check_grants.sql   # only once synthetic or real gold exists
docker compose --env-file .env -f platform/docker-compose.yml exec -T postgres psql -U municipal_ledger -d municipal_ledger -c "select c.relname, has_table_privilege('ml_api_ro', c.oid, 'SELECT') api_ro_select from pg_class c where c.relnamespace='gold'::regnamespace and c.relkind in ('r','v','m') order by 1"
docker compose --env-file .env -f platform/docker-compose.yml exec -T postgres psql -U municipal_ledger -d municipal_ledger -c "select e.extname, n.nspname, pg_get_userbyid(e.extowner) owner from pg_extension e join pg_namespace n on n.oid=e.extnamespace where extname='pg_trgm'" -c "select r.rolname, s.setconfig from pg_db_role_setting s join pg_roles r on r.oid=s.setrole where r.rolname in ('ml_api_ro','ml_transform')"
ss -ltn | grep 5433
~~~
Also, with role passwords loaded from `.env` without printing them:
~~~bash
set -a && . ./.env && set +a
PGPASSWORD="$ML_TRANSFORM_PASSWORD" psql -h 127.0.0.1 -p 5433 -U ml_transform -d municipal_ledger -c "select count(*) from reference.counties"
PGPASSWORD="$ML_API_RO_PASSWORD" psql -h 127.0.0.1 -p 5433 -U ml_api_ro -d municipal_ledger -c "select 1 from reference.counties" ; PGPASSWORD="$ML_INGEST_PASSWORD" psql -h 127.0.0.1 -p 5433 -U ml_ingest -d municipal_ledger -c "select 1 from reference.counties"
.venv/bin/python pipelines/mn_counties/run.py --test
~~~
Expect:
- all reference owners `ml_reference_loader`; transform reads reference; api_ro and ingest get "permission denied" on reference;
- `ml_api_ro` SELECT only on `gold.transaction_public` among gold relations;
- `pg_trgm` in schema `extensions`, owned by `municipal_ledger`;
- `ml_api_ro` settings include `jit=off`, `idle_in_transaction_session_timeout=5s` and `random_page_cost=1.1`; `ml_transform` search_path ends in `extensions`. New sessions pick up role settings, so restart the API after step 5;
- port shows `127.0.0.1:5433` only;
- existing reference data row counts unchanged from step 1.

If `psql` is not installed on the host, run role checks with `docker compose --env-file .env -f platform/docker-compose.yml exec -T -e PGPASSWORD=... postgres psql -h 127.0.0.1 -U <role> -d municipal_ledger -c ...`.

## 8. First scheduled-style backup with the new scripts
~~~bash
platform/backup.sh --kind adhoc
platform/restore.sh --from ~/ml-backups/adhoc/<timestamp> --verify
~~~

## Rollback
Restores the old root Compose file, the old `.env` and `.env.example`, and the pre-change data. Roles and `ml_grp_*` groups created by step 5 are left in place (harmless).
~~~bash
B=$(cat /tmp/ml-backup-dir)
cd ~/prj-municipal-ledger
docker compose --env-file .env -f platform/docker-compose.yml stop
cp "$B/docker-compose.yml.old" docker-compose.yml && cp "$B/env.old" .env && [ -f "$B/env.example.old" ] && cp "$B/env.example.old" .env.example
docker compose -f docker-compose.yml up -d --wait
# The restored .env still holds the pipeline-scoped keys, which would send mn_counties to ml_reference_loader.
# Comment them out so the old pipelines fall back to the shared (admin) credentials they used before.
sed -i -E 's/^(MN_COUNTIES|COUNTY_ACCESS_SURVEY)__DESTINATION__POSTGRES__CREDENTIALS__/#rolled-back \1__DESTINATION__POSTGRES__CREDENTIALS__/' .env
docker compose exec -T postgres pg_restore -U municipal_ledger -d municipal_ledger --clean --if-exists --exit-on-error < "$B/database.dump"
docker compose exec -T postgres psql -U municipal_ledger -d municipal_ledger -c "\dn" -c "select schemaname, tablename, tableowner from pg_tables where schemaname like 'reference%' order by 1,2"
~~~
The old root file uses the directory name as the project name (`prj-municipal-ledger`), so it reattaches the same volume.
`--clean` drops and recreates the objects in the dump, so changes made after the backup are lost. Empty schemas created by step 5 remain; drop them only if Charles agrees. If only `reference` must be rolled back, use `reference.dump` with `pg_restore --clean --if-exists -n reference -n reference_staging`.

## Notes
- `ml_api_ro` and gold grants: see `platform/db/init/01-schemas.sql` (end of file). dbt must grant SELECT on `gold.transaction_public` to `ml_grp_api_ro` after every swap through the model's `grants:` config. Any future public gold relation needs its own explicit grant.
- pg_trgm lives in its own `extensions` schema because `public` is revoked from PUBLIC. ml_transform has USAGE on it and can run `CREATE INDEX ... ON gold.transaction_public USING gin (payee_name extensions.gin_trgm_ops)`. ml_api_ro gets no USAGE; plain `ILIKE '%x%'` queries still use the index. Grant USAGE to ml_grp_api_ro only if the API needs `similarity()` or `%`.
- pgcrypto is not installed by init. If the silver payee hash is enabled, it needs `pgcrypto` in `extensions`; add it only after the lead decides.
- Long background jobs on the shared box (not Charles's machine) stall when the agent's turn pauses: the clock keeps running but the process does not, and open HTTPS sockets drop. In one Ramsey backfill a nohup'd job sat idle about 2 hours, then failed with a 60 s read timeout. For long box runs: retry with backoff on ConnectionError and Timeout, move partial dlt extracts aside before rerunning, and keep the agent on AwaitShell until the job ends. This does not apply on crkuchlenz-mint, which does not pause.
- Backups: see `docs/runbooks/postgres-backups.md`.
