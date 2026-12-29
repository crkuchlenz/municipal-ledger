# Postgres backups and restore

Local platform on crkuchlenz-mint. Scripts: `platform/backup.sh`, `platform/restore.sh`.
Run from the repository root. Never print secret values.

## What a backup contains

Each backup is one timestamped folder:

| File | Contents |
|---|---|
| `database.dump` | `pg_dump -Fc` of `municipal_ledger`: all schemas, data, owners and grants |
| `roles.sql` | `pg_dumpall --roles-only`: cluster roles, memberships, role settings; **contains password hashes** |
| `SHA256SUMS` | checksums of the two files |
| `MANIFEST` | kind, local time, database, server version, sizes |

Backups contain unmasked bronze and silver data, including private individuals' names. Treat them as restricted.

## Where

- Default: `~/ml-backups/`, outside the repository. Override with `--dir DIR` or `ML_BACKUP_DIR` (testing).
- Layout: `~/ml-backups/{weekly,monthly,adhoc}/YYYYmmdd-HHMMSS/`
- Directories mode 700, files mode 600 (the scripts set `umask 077`).
- `.gitignore` also ignores `*.dump`, `*.backup` and `backups/` as a safety net.
- Copying backups off the desktop needs Charles's approval.

## When

- Before every migration or platform change.
- After each monthly load, once dbt and the checks pass.
- Weekly (`--kind weekly`) and monthly (`--kind monthly`) copies for retention.
- Before risky manual work (`--kind adhoc`, the default).

Scheduling on Mint (cron or systemd timer) is a machine change and needs Charles's approval.

## Commands

~~~bash
platform/backup.sh --kind weekly
platform/backup.sh --kind monthly
platform/backup.sh --kind adhoc
platform/backup.sh --kind weekly --dry-run     # show what would be written and pruned
platform/backup.sh --kind weekly --no-prune
~~~

## Retention

| Kind | Kept |
|---|---|
| weekly | newest 8 |
| monthly | newest 6 |
| adhoc (including pre-migration) | never pruned automatically; delete by hand when no longer needed |

Pruning runs after a successful backup and removes only folders named exactly `YYYYmmdd-HHMMSS` under `weekly/` or `monthly/`.

Because bronze is append-only, each dump holds all retained history. Watch disk space in `~/ml-backups`.

## Test a restore (scratch database)

~~~bash
platform/restore.sh --from ~/ml-backups/weekly/<timestamp> --verify
~~~

`--verify`:
1. checks `SHA256SUMS`;
2. restores into scratch database `ml_restore_verify` (recreated if present);
3. compares with the live database: exact row count of every table, exact sum of every numeric column, table owners and ACLs, effective SELECT/INSERT/UPDATE/DELETE of every `ml_*` role on every table, schema ACLs, and default privileges;
4. prints `verify ok` or `MISMATCH`, then drops the scratch database.

Restore without dropping, to inspect:
~~~bash
platform/restore.sh --from ~/ml-backups/weekly/<timestamp> --target-db ml_restore_check
# ... inspect ml_restore_check ...
platform/restore.sh --drop-scratch ml_restore_check
~~~

Safety rules built into `restore.sh`:
- The target must match `ml_restore_[a-z0-9_]+`. Restoring over `municipal_ledger` is refused.
- Roles are cluster-wide and already exist, so `roles.sql` is not applied by default.

Test a restore at least monthly and after any change to the backup scripts.

## Disaster recovery (live database lost or corrupted)

Only with Charles's approval, sequentially:
1. Take an adhoc backup of whatever is still there, if the server starts.
2. Stop writers (pipelines, dbt, API).
3. Restore into a scratch database first and verify it.
4. Restore over the live database only as an approved step, from the repository root:
   ~~~bash
   docker compose --env-file .env -f platform/docker-compose.yml exec -T postgres pg_restore -U municipal_ledger -d municipal_ledger --clean --if-exists --exit-on-error < ~/ml-backups/<kind>/<timestamp>/database.dump
   ~~~
5. On a fresh cluster or volume, apply `roles.sql` first (or `restore.sh --with-roles` when restoring into a scratch database), because grants refer to role names. Role passwords in `roles.sql` are hashes; confirm `.env` still matches.
6. Rerun the grant check `platform/ci/check_grants.sql` and the reconciliation checks.

## Grants after restore

A custom-format dump keeps owners and ACLs, including the table-level SELECT on `gold.transaction_public` for `ml_grp_api_ro`. Role settings (`jit`, timeouts, `search_path`) are in `roles.sql`, not in the database dump.
