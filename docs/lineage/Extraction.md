---
title: "Extraction"
date: 2026-12-28
tags: [municipal-ledger, lineage, ingestion, dlt, ramsey]
updated: 2026-12-28
source: ingestion/pipelines/ramsey_payments.py; ingestion/README.md; ingestion/research/ramsey_backfill_reconcile.md; ingestion/research/ramsey_backfill.log; platform/MACHINE_RUNBOOK.md
---

# Extraction: Ramsey expenditures to bronze

Previous: [Source - Ramsey County Expenditures](<Source%20-%20Ramsey%20County%20Expenditures.md>). Next: [Transformation](<Transformation.md>). Overview: [Data Lineage Overview](<Data%20Lineage%20Overview.md>).

## Pipeline
- Code: `ingestion/pipelines/ramsey_payments.py` (RC-02, integrated from the ML Ingestion box draft). Runbook: `ingestion/README.md`. dlt pipeline `ramsey_bronze`, resource `ramsey_expenditures`, `write_disposition="append"`.
- Calls `https://data.ramseycountymn.gov/resource/4htu-nawa.json` with `$where=fiscal_year=<FY>`, `$order=primary_key`, `$limit` and `$offset`.
- Page size 1,000; 1.5 s sleep between pages; 60 s request timeout; User-Agent `MunicipalLedger-PoC (+https://municipalledger.org)`.
- Optional app token from env `RAMSEY_SOCRATA_APP_TOKEN` (header `X-App-Token`).
- One dlt pipeline run per fiscal year, so each FY load gets its own `_dlt_load_id`.
- Nothing is filtered: payroll, journal entries and procurement-card lines all land in bronze.
- Destinations (ADR 0001): Postgres is the default, written as `ml_ingest` via `DESTINATION__POSTGRES__CREDENTIALS__*`. `--destination duckdb` (`ingestion/ml_poc.duckdb`) stays available for local development and needs the optional `dlt[duckdb]` extra. dlt state stays in `ingestion/.dlt_data/` (gitignored).

### bronze.ramsey_expenditures
| Column group | Columns |
|---|---|
| Source | all 41 source columns, text |
| Added by pipeline | `source_document_id` (= `4htu-nawa`), `ingested_at` (UTC, one value per FY run), `is_complete_fy_load` (true only when the run loaded the whole FY, i.e. no `--limit`, and the extract finished; see Failure handling) |
| Added by dlt | `_dlt_load_id`, `_dlt_id` |

Bronze is append-only: reloads append and never merge or dedupe. `ml_ingest` keeps UPDATE/DELETE only for dlt's own staging tables (Bronze Append-Only by Convention).

## Load strategy
Decided by the lead on Dec 13, 2026 (Ramsey Load Strategy).

| Mode | What it does |
|---|---|
| Monthly | Reload the whole current and prior fiscal year, filtered on `fiscal_year`. |
| Closed FYs | `--check-closed` compares each closed FY (older than the prior FY) with the API and reloads only FYs that differ. |
| Backfill | `--backfill --allow-full` loads every FY the API reports. |
| Sample | `--fiscal-year <FY> --limit N` loads the first N rows of an FY and marks them `is_complete_fy_load = false`. |

Why whole-FY reloads: a `payment_date` incremental cursor was unreliable because of late-dated and future period-end rows. Reloading a whole FY also captures source corrections and deletions.

**Silver contract:** for each (government unit, source document, fiscal_year), silver keeps only the rows of that FY's latest complete load (`is_complete_fy_load = true`). Rows the source deleted drop out because they are absent from the newer load. "Latest `_dlt_load_id` per `primary_key`" alone would not drop deleted rows. Implemented in `silver.int_fy_load_selected`; see [Transformation](<Transformation.md>).

## Reconciliation
`--check-closed` asks the API for `fiscal_year, count(*), sum(amount)` grouped by `fiscal_year`, and compares with the same numbers from bronze for the latest complete load of each FY. It prints a table with status `match`, `DIFF` or `MISSING`.
- `--dry-run` compares only.
- Without `--allow-full` (and no `--limit`), `--check-closed` runs as a dry run.
- `--all-fys` compares every FY, including current and prior.

**Backfill result** (Postgres, Dec 14, 2026 04:35 CT): all 10 FYs match on count and sum; 2,214,235 rows, equal to the dataset total. Per-FY numbers are on [Source - Ramsey County Expenditures](<Source%20-%20Ramsey%20County%20Expenditures.md>). The earlier DuckDB sample loads are not in Postgres.

## How to run
From the repository root, with the RC-05 uv environment:
```bash
uv sync --frozen
set -a && source .env && set +a          # DESTINATION__POSTGRES__CREDENTIALS__* for ml_ingest; never print values
uv run python ingestion/pipelines/ramsey_payments.py --allow-full                        # monthly: current + prior FY
uv run python ingestion/pipelines/ramsey_payments.py --check-closed --allow-full         # closed FYs: compare + reload diffs
uv run python ingestion/pipelines/ramsey_payments.py --check-closed --dry-run            # closed FYs: compare only
uv run python ingestion/pipelines/ramsey_payments.py --fiscal-year 2025 --limit 2000     # bounded sample of one FY
uv run python ingestion/pipelines/ramsey_payments.py --backfill --allow-full             # all FYs (~2.2M rows)
```
Postgres is the default destination. Add `--destination duckdb` for a local DuckDB file. Credentials come from env; never print them.

Guards:
- Whole-FY loads and the backfill need `--allow-full`.
- A lock file (`.ramsey_payments.lock`, `fcntl.flock`) stops a second run from starting while one is still going.

## Failure handling
- **Retries:** `_get` makes up to 4 attempts. On a connection error or timeout it backs off 10, 20, 30 s; on HTTP 429 or 5xx it backs off 5, 10, 15 s; other errors raise.
- **Box turn-pause incident:** the first Postgres backfill started Dec 13, 2026 at 22:17 CT and loaded FY2017 to FY2024. It then hung during FY2025 and was killed at 02:01 CT on Dec 14 after no I/O since 00:02 CT. Long jobs on the shared box stall when the agent's turn pauses: the clock keeps running but the process does not, and open HTTPS sockets drop. This does not apply on crkuchlenz-mint (`platform/MACHINE_RUNBOOK.md`).
- **Retry fix:** the partial extracts were moved to `ingestion/research/stale_extracts/`, and `_get` gained the retry on connection errors and timeouts.
- **Second attempt:** restarted at 02:02 CT and failed at 04:07 CT with a 60 s read timeout during extract.
- **Completion:** restarted at 04:08 CT; FY2025 and FY2026 loaded by 04:35 CT, then the reconcile matched all FYs.
- Partial loads: a whole-FY extract is buffered and written only after its last page is fetched, so a failed FY extract yields nothing and dlt discards it; it leaves no rows and no complete load. Sample loads have `is_complete_fy_load = false`; older sample loads from before this flag existed have NULL. Silver ignores both. Leftover partial extract files from earlier killed runs were noted under `.dlt_data/.../normalize/` (about 44 MB, never loaded).
- Guidance for long box runs: retry with backoff, move partial dlt extracts aside before rerunning, and keep the agent waiting until the job ends.
- Tests: `tests/test_ramsey_payments.py` (RC-02) runs offline with mocked HTTP against a disposable Postgres and covers corrections and deletions across reloads, an interrupted load, `--limit` samples, an FY with only sample loads, the `--allow-full` guard, the run lock, retries and `--check-closed --dry-run`.
