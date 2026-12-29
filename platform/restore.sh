#!/usr/bin/env bash
# platform/restore.sh : restore a backup made by platform/backup.sh into a SEPARATE scratch database.
#
#   platform/restore.sh --from <backup-set-dir> --target-db <name> [--replace] [--with-roles]
#   platform/restore.sh --from <backup-set-dir> --verify [--target-db <name>]
#   platform/restore.sh --drop-scratch <name>
#
# Safety rules:
#   * The target must be a scratch database whose name starts with ml_restore_ (for example
#     ml_restore_check). Restoring over the live database is refused; that is a separate,
#     approved procedure (see docs/runbooks/postgres-backups.md, "Disaster recovery").
#   * --replace drops and recreates the scratch target only.
#   * Roles are cluster-wide. By default roles.sql is NOT applied (the roles already exist on
#     this cluster). --with-roles applies it and is meant for a fresh cluster only.
#   * Checksums in SHA256SUMS are verified before restoring.
#   * --verify restores into the scratch database (default ml_restore_verify), then compares
#     row counts, numeric column sums and table grants with the live database, prints the
#     result, and drops the scratch database again.
# Never prints secret values.
set -euo pipefail
umask 077

FROM=""
TARGET=""
REPLACE=0
WITH_ROLES=0
VERIFY=0
DROP=""

usage() { sed -n '2,19p' "$0" | sed 's/^# \{0,1\}//'; }

while [ $# -gt 0 ]; do
  case "$1" in
    --from) FROM="${2:?--from needs a value}"; shift 2 ;;
    --target-db) TARGET="${2:?--target-db needs a value}"; shift 2 ;;
    --replace) REPLACE=1; shift ;;
    --with-roles) WITH_ROLES=1; shift ;;
    --verify) VERIFY=1; shift ;;
    --drop-scratch) DROP="${2:?--drop-scratch needs a value}"; shift 2 ;;
    -h|--help) usage; exit 0 ;;
    *) echo "restore.sh: unknown argument: $1" >&2; usage >&2; exit 2 ;;
  esac
done

PLATFORM_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(dirname "$PLATFORM_DIR")"
COMPOSE_FILE="${ML_COMPOSE_FILE:-$PLATFORM_DIR/docker-compose.yml}"
ENV_FILE="${ML_ENV_FILE:-$REPO_ROOT/.env}"

if [ -n "${ML_DOCKER:-}" ]; then DOCKER="$ML_DOCKER"
elif docker info >/dev/null 2>&1; then DOCKER="docker"
elif sudo -n docker info >/dev/null 2>&1; then DOCKER="sudo docker"
else echo "restore.sh: cannot reach the Docker daemon (tried docker and sudo -n docker)" >&2; exit 1
fi

compose() {
  # ML_COMPOSE_PROJECT overrides the project name (testing only; default comes from `name:` in the compose file).
  local proj=()
  [ -n "${ML_COMPOSE_PROJECT:-}" ] && proj=(-p "$ML_COMPOSE_PROJECT")
  if [ -f "$ENV_FILE" ]; then $DOCKER compose "${proj[@]}" --env-file "$ENV_FILE" -f "$COMPOSE_FILE" "$@"
  else $DOCKER compose "${proj[@]}" -f "$COMPOSE_FILE" "$@"; fi
}
# psql/dropdb/createdb as admin inside the container. Extra args follow.
pg() { compose exec -T postgres "$@"; }
admin_sql() { pg sh -c 'exec psql -X -q -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d "$1" -At "${@:2}"' _ "$@"; }
live_db() { pg sh -c 'printf %s "$POSTGRES_DB"'; }

valid_scratch_name() {
  [[ "$1" =~ ^ml_restore_[a-z0-9_]+$ ]]
}

drop_scratch() {
  local db="$1"
  valid_scratch_name "$db" || { echo "restore.sh: refusing to drop '$db': scratch names must match ml_restore_[a-z0-9_]+" >&2; exit 2; }
  [ "$db" != "$(live_db)" ] || { echo "restore.sh: refusing to drop the live database" >&2; exit 2; }
  pg sh -c 'exec dropdb -U "$POSTGRES_USER" --if-exists --force "$1"' _ "$db"
  echo "dropped scratch database: $db"
}

if [ -n "$DROP" ]; then drop_scratch "$DROP"; exit 0; fi

[ -n "$FROM" ] || { echo "restore.sh: --from is required" >&2; exit 2; }
[ -f "$FROM/database.dump" ] || { echo "restore.sh: $FROM/database.dump not found" >&2; exit 2; }
if [ "$VERIFY" = 1 ] && [ -z "$TARGET" ]; then TARGET=ml_restore_verify; fi
[ -n "$TARGET" ] || { echo "restore.sh: --target-db is required" >&2; exit 2; }

LIVE="$(live_db)"
if ! valid_scratch_name "$TARGET" || [ "$TARGET" = "$LIVE" ]; then
  echo "restore.sh: refusing target '$TARGET'. Restore only into a scratch database named ml_restore_<name>." >&2
  exit 2
fi

if [ -f "$FROM/SHA256SUMS" ]; then
  ( cd "$FROM" && sha256sum --quiet -c SHA256SUMS ) || { echo "restore.sh: checksum mismatch in $FROM" >&2; exit 1; }
  echo "checksums ok"
else
  echo "restore.sh: warning: $FROM/SHA256SUMS missing; continuing without checksum check" >&2
fi

if [ "$VERIFY" = 1 ]; then REPLACE=1; fi

exists="$(admin_sql postgres -c "select 1 from pg_database where datname = '$TARGET'")"
if [ "$exists" = 1 ]; then
  if [ "$REPLACE" = 1 ]; then drop_scratch "$TARGET" >/dev/null
  else echo "restore.sh: scratch database '$TARGET' exists; pass --replace to recreate it" >&2; exit 1; fi
fi

if [ "$WITH_ROLES" = 1 ]; then
  [ -f "$FROM/roles.sql" ] || { echo "restore.sh: $FROM/roles.sql not found" >&2; exit 2; }
  echo "applying roles.sql (existing roles produce harmless 'already exists' errors)"
  pg sh -c 'exec psql -X -q -U "$POSTGRES_USER" -d postgres -f -' < "$FROM/roles.sql" 2>&1 | grep -v 'already exists' || true
fi

pg sh -c 'exec createdb -U "$POSTGRES_USER" -T template0 "$1"' _ "$TARGET"
pg sh -c 'exec pg_restore -U "$POSTGRES_USER" -d "$1" --exit-on-error' _ "$TARGET" < "$FROM/database.dump"
echo "restored $FROM/database.dump into scratch database: $TARGET"

[ "$VERIFY" = 1 ] || exit 0

# ---- verification: counts, numeric sums, grants -------------------------------------------------
WORK="$(mktemp -d)"
trap 'rm -rf -- "$WORK"; drop_scratch "$TARGET" >/dev/null || true' EXIT

# Every user table: exact row count (query_to_xml avoids dynamic SQL per table in the client).
counts_sql="select n.nspname||'.'||c.relname||'|'||(xpath('/row/c/text()', query_to_xml(format('select count(*) as c from %I.%I', n.nspname, c.relname), false, true, '')))[1]::text from pg_class c join pg_namespace n on n.oid=c.relnamespace where c.relkind in ('r','p','m') and n.nspname not in ('pg_catalog','information_schema') and n.nspname not like 'pg_toast%' and n.nspname not like 'pg_temp%' order by 1"
# Every numeric/integer column: exact sum.
sums_sql="select table_schema||'.'||table_name||'.'||column_name||'|'||coalesce((xpath('/row/s/text()', query_to_xml(format('select sum(%I)::text as s from %I.%I', column_name, table_schema, table_name), false, true, '')))[1]::text, 'NULL') from information_schema.columns c where data_type in ('numeric','integer','bigint','smallint','real','double precision') and table_schema not in ('pg_catalog','information_schema') and exists (select 1 from pg_class k join pg_namespace n on n.oid=k.relnamespace where n.nspname=c.table_schema and k.relname=c.table_name and k.relkind in ('r','p','m')) order by 1"
# Table privileges per grantee (ACL), plus owners and schema usage.
grants_sql="select n.nspname||'.'||c.relname||'|owner='||pg_get_userbyid(c.relowner)||'|'||coalesce((select string_agg(a::text, ',' order by a::text) from unnest(c.relacl) a), 'default') from pg_class c join pg_namespace n on n.oid=c.relnamespace where c.relkind in ('r','p','v','m','S') and n.nspname not in ('pg_catalog','information_schema') and n.nspname not like 'pg_toast%' order by 1"
# Effective privileges of every ml_* role on every user table (catches inherited group rights).
effective_sql="select r.rolname||'|'||n.nspname||'.'||c.relname||'|select='||has_table_privilege(r.oid, c.oid, 'SELECT')||'|insert='||has_table_privilege(r.oid, c.oid, 'INSERT')||'|update='||has_table_privilege(r.oid, c.oid, 'UPDATE')||'|delete='||has_table_privilege(r.oid, c.oid, 'DELETE') from pg_roles r cross join pg_class c join pg_namespace n on n.oid=c.relnamespace where r.rolname like 'ml\_%' and c.relkind in ('r','p','v','m') and n.nspname not in ('pg_catalog','information_schema') and n.nspname not like 'pg_toast%' order by 1"
schema_sql="select nspname||'|owner='||pg_get_userbyid(nspowner)||'|'||coalesce((select string_agg(a::text, ',' order by a::text) from unnest(nspacl) a), 'default') from pg_namespace where nspname not in ('pg_catalog','information_schema') and nspname not like 'pg_toast%' and nspname not like 'pg_temp%' order by 1"
defacl_sql="select pg_get_userbyid(defaclrole)||'|'||coalesce(defaclnamespace::regnamespace::text,'-')||'|'||defaclobjtype::text||'|'||(select string_agg(a::text, ',' order by a::text) from unnest(defaclacl) a) from pg_default_acl order by 1"

for db in "$LIVE" "$TARGET"; do
  admin_sql "$db" -c "$counts_sql" > "$WORK/counts.$db"
  admin_sql "$db" -c "$sums_sql" > "$WORK/sums.$db"
  admin_sql "$db" -c "$grants_sql" > "$WORK/grants.$db"
  admin_sql "$db" -c "$schema_sql" > "$WORK/schema.$db"
  admin_sql "$db" -c "$defacl_sql" > "$WORK/defacl.$db"
  admin_sql "$db" -c "$effective_sql" > "$WORK/effective.$db"
done

rc=0
for what in counts sums grants effective schema defacl; do
  if diff -u "$WORK/$what.$LIVE" "$WORK/$what.$TARGET" > "$WORK/$what.diff"; then
    echo "match: $what ($(wc -l < "$WORK/$what.$LIVE") entries)"
  else
    echo "MISMATCH: $what"; sed -n '1,40p' "$WORK/$what.diff"; rc=1
  fi
done
echo "row counts checked:"; sed 's/^/  /' "$WORK/counts.$LIVE"
echo "numeric sums checked:"; sed 's/^/  /' "$WORK/sums.$LIVE"
if [ "$rc" = 0 ]; then echo "verify ok: $TARGET matches $LIVE on row counts, numeric sums and grants"
else echo "verify FAILED" >&2; fi
exit "$rc"
