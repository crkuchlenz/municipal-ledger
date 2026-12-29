#!/usr/bin/env bash
# platform/backup.sh : back up the Municipal Ledger Postgres database and its roles.
#
#   platform/backup.sh [--kind weekly|monthly|adhoc] [--dir DIR] [--no-prune] [--dry-run]
#
# Writes, under the backup directory (default ~/ml-backups, override with --dir or ML_BACKUP_DIR):
#   <kind>/<YYYYmmdd-HHMMSS>/database.dump   pg_dump custom format (-Fc), includes ACLs/grants
#   <kind>/<YYYYmmdd-HHMMSS>/roles.sql       pg_dumpall --roles-only (cluster roles; contains password hashes)
#   <kind>/<YYYYmmdd-HHMMSS>/SHA256SUMS      checksums of the two files
#   <kind>/<YYYYmmdd-HHMMSS>/MANIFEST        kind, time, database name, server version, sizes
# Directories are mode 700, files mode 600. Backups contain unmasked data: keep them private.
#
# Retention (after a successful backup, unless --no-prune):
#   weekly : keep the newest 8      monthly: keep the newest 6      adhoc: never pruned automatically
# Only directories named exactly YYYYmmdd-HHMMSS under weekly/ or monthly/ are ever removed.
#
# Runs from any directory. Talks to the container through Compose:
#   docker compose --env-file <repo>/.env -f <repo>/platform/docker-compose.yml
# Uses sudo for docker when the current user cannot reach the daemon (as on crkuchlenz-mint).
# Never prints secret values.
set -euo pipefail
umask 077

KIND=adhoc
BACKUP_DIR="${ML_BACKUP_DIR:-$HOME/ml-backups}"
PRUNE=1
DRY_RUN=0
KEEP_WEEKLY=8
KEEP_MONTHLY=6

usage() { sed -n '2,20p' "$0" | sed 's/^# \{0,1\}//'; }

while [ $# -gt 0 ]; do
  case "$1" in
    --kind) KIND="${2:?--kind needs a value}"; shift 2 ;;
    --kind=*) KIND="${1#*=}"; shift ;;
    --dir) BACKUP_DIR="${2:?--dir needs a value}"; shift 2 ;;
    --dir=*) BACKUP_DIR="${1#*=}"; shift ;;
    --no-prune) PRUNE=0; shift ;;
    --dry-run) DRY_RUN=1; shift ;;
    -h|--help) usage; exit 0 ;;
    *) echo "backup.sh: unknown argument: $1" >&2; usage >&2; exit 2 ;;
  esac
done

case "$KIND" in weekly|monthly|adhoc) ;; *) echo "backup.sh: --kind must be weekly, monthly or adhoc" >&2; exit 2 ;; esac

PLATFORM_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(dirname "$PLATFORM_DIR")"
COMPOSE_FILE="${ML_COMPOSE_FILE:-$PLATFORM_DIR/docker-compose.yml}"
ENV_FILE="${ML_ENV_FILE:-$REPO_ROOT/.env}"

if [ -n "${ML_DOCKER:-}" ]; then
  DOCKER="$ML_DOCKER"
elif docker info >/dev/null 2>&1; then
  DOCKER="docker"
elif sudo -n docker info >/dev/null 2>&1; then
  DOCKER="sudo docker"
else
  echo "backup.sh: cannot reach the Docker daemon (tried docker and sudo -n docker)" >&2
  exit 1
fi

compose() {
  # ML_COMPOSE_PROJECT overrides the project name (testing only; default comes from `name:` in the compose file).
  local proj=()
  [ -n "${ML_COMPOSE_PROJECT:-}" ] && proj=(-p "$ML_COMPOSE_PROJECT")
  if [ -f "$ENV_FILE" ]; then
    $DOCKER compose "${proj[@]}" --env-file "$ENV_FILE" -f "$COMPOSE_FILE" "$@"
  else
    $DOCKER compose "${proj[@]}" -f "$COMPOSE_FILE" "$@"
  fi
}

# Run a command inside the postgres container; $POSTGRES_USER / $POSTGRES_DB come from the container env.
in_pg() { compose exec -T postgres sh -c "$1"; }

prune_kind() {  # $1 = kind dir name, $2 = keep count
  local base="$BACKUP_DIR/$1" keep="$2" d
  [ -d "$base" ] || return 0
  # Newest first by name (timestamp names sort chronologically); skip the first $keep.
  while IFS= read -r d; do
    [ -n "$d" ] || continue
    if [ "$DRY_RUN" = 1 ]; then
      echo "would prune: $base/$d"
    else
      rm -rf -- "${base:?}/$d"
      echo "pruned: $1/$d"
    fi
  done < <(find "$base" -mindepth 1 -maxdepth 1 -type d -printf '%f\n' \
             | grep -E '^[0-9]{8}-[0-9]{6}$' | sort -r | tail -n +"$((keep + 1))")
}

if ! in_pg 'pg_isready -q -U "$POSTGRES_USER" -d "$POSTGRES_DB"'; then
  echo "backup.sh: postgres container is not ready" >&2
  exit 1
fi

TS="$(date +%Y%m%d-%H%M%S)"
DEST="$BACKUP_DIR/$KIND/$TS"
if [ "$DRY_RUN" = 1 ]; then
  echo "dry run: would write $DEST/{database.dump,roles.sql,SHA256SUMS,MANIFEST}"
  [ "$PRUNE" = 1 ] && { prune_kind weekly "$KEEP_WEEKLY"; prune_kind monthly "$KEEP_MONTHLY"; }
  exit 0
fi

mkdir -p "$BACKUP_DIR" "$BACKUP_DIR/weekly" "$BACKUP_DIR/monthly" "$BACKUP_DIR/adhoc" "$DEST"
chmod 700 "$BACKUP_DIR" "$BACKUP_DIR/weekly" "$BACKUP_DIR/monthly" "$BACKUP_DIR/adhoc" "$DEST"

TMP="$DEST/.partial"
mkdir -p "$TMP"; chmod 700 "$TMP"
trap 'rm -rf -- "$TMP"' EXIT

in_pg 'pg_dump -U "$POSTGRES_USER" -d "$POSTGRES_DB" -Fc' > "$TMP/database.dump"
in_pg 'pg_dumpall -U "$POSTGRES_USER" --roles-only' > "$TMP/roles.sql"

# Validate before publishing: dump must be readable and non-empty, roles file must define roles.
[ -s "$TMP/database.dump" ] || { echo "backup.sh: database.dump is empty" >&2; exit 1; }
TOC_TABLES="$(in_pg 'pg_restore --list' < "$TMP/database.dump" | grep -c 'TABLE DATA' || true)"
grep -q 'CREATE ROLE' "$TMP/roles.sql" || { echo "backup.sh: roles.sql has no CREATE ROLE" >&2; exit 1; }

DBNAME="$(in_pg 'printf %s "$POSTGRES_DB"')"
PGVER="$(in_pg 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -Atc "show server_version"')"
{
  echo "kind=$KIND"
  echo "created_local=$(date '+%Y-%m-%d %H:%M:%S %Z')"
  echo "database=$DBNAME"
  echo "server_version=$PGVER"
  echo "table_data_entries=$TOC_TABLES"
  echo "database_dump_bytes=$(stat -c %s "$TMP/database.dump")"
  echo "roles_sql_bytes=$(stat -c %s "$TMP/roles.sql")"
} > "$TMP/MANIFEST"
( cd "$TMP" && sha256sum database.dump roles.sql > SHA256SUMS )

chmod 600 "$TMP"/*
mv "$TMP/database.dump" "$TMP/roles.sql" "$TMP/SHA256SUMS" "$TMP/MANIFEST" "$DEST/"
rm -rf -- "$TMP"
trap - EXIT

echo "backup ok: $DEST (kind=$KIND, table data entries=$TOC_TABLES)"

if [ "$PRUNE" = 1 ]; then
  prune_kind weekly "$KEEP_WEEKLY"
  prune_kind monthly "$KEEP_MONTHLY"
fi
