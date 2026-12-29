---
title: "ADR 0001: Ramsey County data stack"
date: 2026-12-28
tags: [municipal-ledger, adr, architecture, ramsey]
---

# ADR 0001: Ramsey County data stack

- **Status:** Draft for review. Charles agreed to the architecture on Dec 28, 2026. Peer-reviewed by ML Platform & DevOps (Dec 28, 2026); pending acceptance by Charles.
- **Owner:** Municipal Ledger Data
- **Baseline:** [Ramsey County build backlog](../backlog/ramsey-county.md), card RC-01. The initial backlog, ADR and lineage pages were committed locally to `poc/lakehouse` as `00d200a`.
- **Lineage:** [Data Lineage Overview](<../lineage/Data%20Lineage%20Overview.md>)

## Context

Municipal Ledger needs an auditable pipeline that makes Ramsey County financial transactions available while protecting private individuals. The Ramsey County Socrata dataset "Expenditures Data" (`4htu-nawa`) is public domain and updated monthly. The Dec 14, 2026 backfill on a box test database loaded 2,214,235 rows for FY2017–FY2026, totaling $8,397,379,324.63. Nothing has been loaded on Charles's Linux Mint desktop, crkuchlenz-mint, and nothing has been published.

## Decision

```mermaid
flowchart LR
    S["Ramsey Socrata API<br/>4htu-nawa"] --> D["Python 3.12 + uv + dlt"]
    D --> B[("Postgres 16 bronze.ramsey_expenditures")]
    B -->|dbt| SI[("silver.transaction")]
    SI -->|dbt| G[("gold.transaction_public")]
    G --> P["Parquet export"]
    P --> E["Static Evidence.dev site"]
    G --> A["Local read-only API"]
```

Paths are from the repository root. Paths marked "(new)" are planned and do not exist in the current drafts. See the [repo landing map](../backlog/ramsey-county.md#repo-landing-map).

### 1. Runtime and storage

- Use one Python 3.12 project managed with uv: root `pyproject.toml` and `uv.lock` (new), with ruff, sqlfluff, mypy and secret scanning in `.pre-commit-config.yaml` (new).
- Run one Postgres 16 database, `municipal_ledger`, on crkuchlenz-mint through `platform/docker-compose.yml` (`postgres:16-alpine`), bound to `127.0.0.1:5433`. The existing root `docker-compose.yml` publishes port 5433 on all interfaces.
- `platform/db/init/01-schemas.sql` and `platform/db/init/02-roles-and-grants.sh` create the schemas `bronze`, `silver`, `gold`, `reference`, `reference_staging` and `extensions`, the roles, and the `pg_trgm` extension in `extensions`.
- Before migrating, back up the database. Set the Compose project name to `prj-municipal-ledger` to preserve the volume `prj-municipal-ledger_pgdata`. Init scripts run only on an empty volume, so apply them to the existing volume after approval, then transfer existing reference objects to `ml_reference_loader` as described in `platform/MACHINE_RUNBOOK.md`. RC-05 updated `platform/MACHINE_RUNBOOK.md` and `platform/docker-compose.yml` to run from `platform/` with the root `.env`.
- Retire the root Compose file in the same approved migration (archived into the backup folder), and update [Platform](../platform.md) so only one Compose definition remains active. Standard command: `docker compose --env-file .env -f platform/docker-compose.yml up -d --wait`.

### 2. Ingestion and transformation

| Layer | Implementation | Contract |
|---|---|---|
| Bronze | `ingestion/pipelines/ramsey_payments.py`, run with `--destination postgres` as `ml_ingest` | dlt appends all 41 source columns as text to `bronze.ramsey_expenditures`, plus `source_document_id`, `ingested_at`, `is_complete_fy_load`, `_dlt_load_id` and `_dlt_id`. |
| Staging and silver | `dbt/models/staging/`, `dbt/models/silver/`, as `ml_transform` | `silver.int_fy_load_selected` selects loads; `silver.transaction` and its dimensions form the canonical model. DQ seeds are in `silver`. |
| Gold | `dbt/models/gold/transaction_public.sql`, `dbt/models/gold/_gold__models.yml`, as `ml_transform` | `gold.transaction_public` is the only public table and contains exactly one row per `silver.transaction` row. `gold.payment_public` stays removed. |

- The ingestion script currently defaults to DuckDB, which remains available for local development. Operational runs must pass `--destination postgres`; RC-02 should change the integrated default to Postgres or otherwise make the choice explicit.
- Each month, reload the whole current and prior fiscal year, filtered on `fiscal_year`, with one dlt run per year. Ramsey's fiscal year is the calendar year. `--check-closed` compares closed years with the API on count and sum and reloads only differing years; `--check-closed --dry-run` compares only. Whole-year loads require `--allow-full`. `--limit` creates sample loads, which are incomplete.
- Use pages of 1,000 rows with 1.5 seconds between pages, the Municipal Ledger User-Agent, retries and the run lock. Store provenance in [Source - Ramsey County Expenditures](<../lineage/Source%20-%20Ramsey%20County%20Expenditures.md>) and [Extraction](../lineage/Extraction.md).
- For each government unit, source document and fiscal year, silver keeps the latest complete load, ordered by `ingested_at`, then `_dlt_load_id`. This captures corrections and deletes. If a year has no complete load, silver keeps the latest row per source `primary_key` and sets `silver.transaction.fy_load_complete = false`. That flag stays in silver.
- Bronze retains all loads and is append-only by convention; silver retains every transaction from the selected loads. Silver and gold produce the same contents when rebuilt from an unchanged source.
- Bronze and silver hold the row-level lineage: `source_document_id`, source `primary_key` (`silver.transaction.source_row_ref`), `_dlt_load_id` (`silver.transaction.dlt_load_id`) and `ingested_at`. Gold exposes `source_document_id`, `source_channel` and `source_url`; the deterministic `transaction_id` links back to silver internally.
- Run dbt with `--threads 1` for full builds; the Postgres container has a 64 MB `/dev/shm`. `dbt/profiles.yml.example` connects as `ml_transform` to `127.0.0.1:5433` and currently sets `threads: 4`.

### 3. Public data contract and privacy

- `dbt/models/gold/transaction_public.sql` is the source of the public columns; `dbt/CONTRACT_NOTES.md` records the history. Gold currently has 34 columns. IDs are text, amounts are signed `numeric(14,2)` and nullable, dates are `date`, and `dq_flags` is `text[]`.
- RC-03 must add `contract: enforced: true` and all column types to `_gold__models.yml`; that file currently defines tests for only 11 columns and no enforced contract.
- `is_masked` is the canonical privacy flag. `payee_is_masked` is a deprecated duplicate. The current API, DQ tests and dashboard do not consume it; RC-03 and RC-06 will remove it from gold and from API fixtures before the first versioned Parquet export.
- The custom `gold_table` materialization (`dbt/macros/gold_table.sql`, `dbt/macros/gold_api_indexes.sql`) builds six indexes on the temporary table, then swaps it in with `lock_timeout = '5s'` and up to 3 tries. The indexes are `gold_tp_keyset_idx`, `gold_tp_type_keyset_idx`, `gold_tp_fy_keyset_idx`, `gold_tp_unit_keyset_idx`, `gold_tp_amount_idx` and the GIN trigram index `gold_tp_payee_name_trgm_idx`. `dbt/tests/assert_gold_transaction_public_indexes_present.sql` checks them. A versioned-view swap is deferred to production.
- Every transaction from every account is retained, including payments, payroll and journal entries. Masking hides identity fields only and never drops rows.
- Private individuals, unknown or NULL payee types, missing classifications and source-redacted payees are masked. Masked rows show `payee_name = 'Private individual'`; `description`, `payee_address`, `payee_id` and `payee_alias_id` are NULL; `check_number` and `invoice_number` are kept.
- Organizations and governments stay named, including in sensitive contexts, where `description` is always NULL. Named gross payroll rows keep the employee name, gross pay and surrogate `payee_id` under Minn. Stat. 13.43; other payroll components are masked. The aggregate placeholders `Payroll` and `Employee` remain unmasked. `silver.payee.payee_hash` never leaves silver.
- ML Data Quality & Governance owns `dq/payee_privacy_rule.md`, `dq/mgdpa_privacy_checklist.md` and `dq/seeds/`; Analytics Engineering vendors them into `dbt/`. See [Privacy and Masking](<../lineage/Privacy%20and%20Masking.md>).

### 4. Access control

| Login role | Rights | Used by |
|---|---|---|
| `ml_ingest` | Read and write `bronze` | dlt Ramsey ingestion |
| `ml_transform` | Read `bronze` and `reference`; read and write `silver` and `gold`; use `extensions` | dbt |
| `ml_api_ro` | Read `gold.transaction_public` only | Local API, Parquet export |
| `ml_reference_loader` | Read and write `reference` and `reference_staging` | Existing `pipelines/mn_counties/` and `pipelines/county_access_survey/` |

No pipeline uses the admin role. `ml_api_ro` has `search_path = gold`, `jit = off`, `idle_in_transaction_session_timeout = 5s` and `random_page_cost = 1.1`. It gets no usage on `extensions` unless the API needs `similarity()`. RC-05 removed broad `gold` table grants and default privileges for `ml_grp_api_ro`, restricting it to `SELECT` on `gold.transaction_public` only. Because dbt's `gold_table` swap creates a new table on each build, preserving `ml_api_ro` read access across swaps depends on RC-03 adding `grants={'select': ['ml_grp_api_ro']}` to `transaction_public.sql` (land RC-03 grants with or before migration, or rerun the init scripts after builds).

### 5. Serving

- **Local API:** FastAPI in `api/app/main.py` serves `GET /v1/transactions` as `ml_api_ro`, bound to `127.0.0.1:8000`, and applies a second masking check. Its contract is `api/openapi.yaml`. Connect to Postgres on port 5433; the example DSN in `api/README.md` still shows 5432.
- **Parquet:** `api/export_parquet.py` (new) reads only `gold.transaction_public` as `ml_api_ro` in one consistent snapshot and follows `api/gold_contract_v1.json` (new). Export only after a successful `dbt build` and privacy checks, and block export if any fiscal year is incomplete. Write gitignored output to `data/exports/ramsey/fiscal_year=<YYYY>/*.parquet` plus `data/exports/ramsey/manifest.json`, preserving decimals and dates. The manifest records the contract version, source, load identifiers, export time, row counts, sums and SHA-256 checksums. Replace the previous export only after verification.
- **Dashboard:** build a static Evidence.dev site in `dashboard/evidence/` (new) from the Parquet export. The existing Chart.js dashboard (`dashboard/index.html`, `dashboard/build_aggregates.py`, `dashboard/verify.py`) is a design reference. Choose between Grok Build and Cloudflare Pages later.

### 6. Quality gates

Follow the [shared Definition of Done](../backlog/ramsey-county.md#shared-definition-of-done): `ruff check` and `ruff format --check`; `sqlfluff lint` with Postgres dialect and the dbt templater for dbt SQL; mypy; pytest; `dbt build --threads 1`; data quality and privacy review; and review by another agent before merge. RC-05 should use the plain SQL templater for non-dbt SQL such as `platform/db/init/`.

- Reconcile exact row counts and signed amount sums per fiscal year from the selected bronze load to silver, gold and Parquet, with zero tolerance for Ramsey. Report superseded and sample loads separately. New test: `dbt/tests/reconcile_ramsey_bronze_silver_gold.sql`.
- Freshness, to be configured in `dbt/models/staging/_bronze__sources.yml`, uses the latest complete load's `ingested_at` and the source's last-updated metadata. Proposed thresholds: warn after 35 days, error after 45 days. Do not use the maximum transaction date.
- Keep the warn-level tests `dbt/tests/warn_future_year_end_period_entries.sql` and `dbt/tests/warn_fy_load_incomplete.sql`; the latter does not itself block export, so the exporter must enforce that gate. Other future dates fail.
- CI (`.github/workflows/ci.yml`, new) starts once the private GitHub repository exists. It runs on pull requests with synthetic fixtures and a disposable Postgres 16 service, has no deployment step and receives no production secrets. `api/tests` runs separately against the port-55433 scratch server rather than CI's disposable Postgres.
- **Baseline note:** Existing code has pre-existing check failures (`ruff check`: 150 issues; `mypy`: 7 errors; `sqlfluff`: 49 dbt files; `pytest`: 1 known failure `test_render_email_replaces_placeholders` owned by RC-02; duplicate `+schema` key in `dbt/dbt_project.yml`). CI will be red until RC-02, RC-03 and RC-06 clean those up; keep CI non-blocking for branch protection until the baseline is green.

### 7. Secrets, backup and restore

- Keep secrets in gitignored `.env` files; commit only `.env.example` files with blank placeholders. RC-05 merges `platform/.gitignore.additions` into root `.gitignore` and adds ignores for `ingestion/.dlt_data/`, `ingestion/.ramsey_payments.lock`, `data/exports/`, `dbt/profiles.yml`, and Evidence's `node_modules/` and generated output.
- Use the repository root `.env` as the single secrets file (`--env-file .env -f platform/docker-compose.yml`). Treat `platform/.env.example` as a reference copy only; do not create `platform/.env`. Both `.env.example` files now list the same 50 blank keys (including `ML_PG_PASSWORD`, `ML_API_DSN`, `ML_PAYEE_HASH_SALT` and `RAMSEY_SOCRATA_APP_TOKEN`).
- `pgcrypto` is deferred until the payee-hash decision lands. Without a salt, the silver hash is NULL; DQ's rule document expects the build to fail instead, so RC-03 and RC-04 should align this behavior.
- Take custom-format `pg_dump` backups (`database.dump`) and a separate role backup (`roles.sql`) before migrations and after each monthly load, using `platform/backup.sh` and `platform/restore.sh`. Role settings live in `roles.sql`, which must be restored before `database.dump` on a fresh cluster. Store backups in `~/ml-backups/`, outside git, with directory mode 700 and file mode 600 (retention: 8 weekly and 6 monthly copies); expect backup size to grow with append-only bronze history.
- Backups contain unmasked data, and role backups may contain password hashes; treat them as restricted. The current manual backup procedure is in `platform/MACHINE_RUNBOOK.md`. Document the scripted procedure in `docs/runbooks/postgres-backups.md` (new). Restore into a separate scratch database and verify row counts, sums and grants before relying on a backup.
- The GitHub repository `crkuchlenz/municipal-ledger` remains private. Rotate the SMTP password and confirm it is absent from tracked files and git history.

## Open decisions

The license, three masking questions and dashboard hosting remain open; see [Decisions for Charles](../backlog/ramsey-county.md#decisions-for-charles). Keep current masking behavior until Charles decides. Resolve the masking questions before RC-04 finalizes masking or anything goes public. County #2 has not been selected.

## Alternatives

| Alternative | Why not now |
|---|---|
| Iceberg with Trino or DuckDB as the primary lakehouse | More operational work than one county needs. Revisit in a later phase; keep the existing layer contracts. |
| `payment_date` incremental cursor | Misses late corrections and mishandles future-dated period entries. Whole fiscal-year reloads capture corrections and deletions. |
| Cloud warehouse or AWS | Adds cost and operating complexity. The current plan has no AWS spend. |
| Keep the existing Chart.js dashboard or run a hosted server dashboard | The Chart.js draft remains a design reference. A static Evidence.dev site generates the public pages from Parquet and does not need public database access. |

## Consequences

- The full stack runs locally at no cloud cost, and public consumers never connect to Postgres.
- Append-only reloads increase disk use. The Dec 14 full gold table and its indexes used about 1.6 GB. Monitor disk space and include all retained history in backups.
- A single desktop is the system of record, so tested backups and restores are required. Copying backups off the desktop needs Charles's approval.
- Moving Compose into `platform/` must preserve the existing Postgres volume by fixing the Compose project name.
- Long-running jobs on the agent box can stall or drop sockets when agent turns pause; crkuchlenz-mint is unaffected.
- County #2, licensing, dashboard hosting and three masking questions remain open; see the [decision list](../backlog/ramsey-county.md#decisions-for-charles).

## Guardrails

No data requests to governments, no spending, and no public data or deployment without Charles's explicit OK. Changes on crkuchlenz-mint require his sequential approvals.
