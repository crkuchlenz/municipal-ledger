# ML Ingestion: Ramsey County expenditures -> bronze.ramsey_expenditures

RC-02 integration of the Ramsey Socrata dlt pipeline into the repository at `ingestion/pipelines/ramsey_payments.py`.
Stack and contracts: [ADR 0001](../docs/adr/0001-ramsey-stack.md). Provenance: [Source - Ramsey County Expenditures](<../docs/lineage/Source%20-%20Ramsey%20County%20Expenditures.md>) and [Extraction](../docs/lineage/Extraction.md).

## Source
- Dataset page: https://data.ramseycountymn.gov/County-Administration/Expenditures-Data/4htu-nawa
- API: Socrata SODA v2, `https://data.ramseycountymn.gov/resource/4htu-nawa.json` (also .csv). No key needed.
- History: "January 2017 - present"; FY 2017-2026 (Ramsey FY = calendar year).
- Cadence: "Monthly" (Finance).
- License: Public Domain (dataset metadata).
- Access (lead decision): the `/resource/` API is meant for programs and is treated as allowed. robots.txt's
  `Disallow: /` is read as covering crawling of the site's HTML pages, which the pipeline never fetches.
  Politeness: pages of 1,000 rows, 1.5 s between pages, User-Agent `MunicipalLedger-PoC (+https://municipalledger.org)`.
- Optional app token: if `RAMSEY_SOCRATA_APP_TOKEN` is set, it is sent as the `X-App-Token` header; skipped if unset.
- Retries: up to 4 attempts per request. Connection errors and timeouts back off 10, 20, 30 s; HTTP 429 and 5xx
  back off 5, 10, 15 s; other HTTP errors raise immediately.
- Payees: `supplier_name` has vendor names. About 238k rows are redacted as "<account description> (redacted)".
  Payroll rows say "Payroll" and reimbursements say "Employee". `invoice_id` and `entry_type` are empty in every row.
- Every row is kept: payroll, journal entries, procurement card, etc. Nothing is filtered in bronze or silver.
  Silver classifies rows with `transaction_type`; masking handles privacy.

## Layout and destination
- `ingestion/pipelines/ramsey_payments.py`: dlt pipeline `ramsey_bronze`, resource `ramsey_expenditures`,
  `write_disposition="append"`, dataset `bronze`, table `ramsey_expenditures`.
- **Postgres is the default destination** (ADR 0001), written as `ml_ingest`. Credentials come from env
  `DESTINATION__POSTGRES__CREDENTIALS__*` (host `127.0.0.1`, port `5433` for the platform compose) or dlt secrets.
  Never print or commit them.
- `--destination duckdb` keeps DuckDB for local development (`ingestion/ml_poc.duckdb`). It needs the optional
  `dlt[duckdb]` extra, which is not in the root `uv.lock`; ask RC-05 before adding it.
- dlt state stays in `ingestion/.dlt_data/` (gitignored). The run lock is `ingestion/.ramsey_payments.lock` (gitignored).
- Bronze columns: all 41 source columns as text (kept as-is), plus `source_document_id` (= `4htu-nawa`),
  `ingested_at` (UTC, one value per FY run), `is_complete_fy_load`, and dlt's `_dlt_load_id` / `_dlt_id`.

## `is_complete_fy_load`
True only for a whole-FY load (no `--limit`) whose extract finished:
- `--limit N` samples are always `false`, even if N covers every row of the FY.
- A whole-FY extract is buffered and written only after its last page has been fetched. If the extract fails
  midway (network error after retries), nothing from that FY is yielded and dlt discards the unfinished extract,
  so an interrupted load leaves no rows and never marks a load complete.

## Load strategy (lead decision, Dec 13 2026)
- **Monthly:** reload the whole current and prior fiscal year, filtered on `fiscal_year`. Each FY is loaded by its
  own pipeline run, so each FY reload gets its own `_dlt_load_id`. Reloads append; bronze never merges or dedupes.
- **Closed FYs:** `--check-closed` compares the API's `count(*)` and `sum(amount)` per FY (Socrata `$select`/`$group`)
  with the same numbers from the latest *complete* load of that FY in bronze, prints a comparison table
  (`match`, `DIFF`, `MISSING`), and reloads only the years that differ. `--dry-run` compares only. Without
  `--allow-full` (and no `--limit`), it runs as a dry run. `--all-fys` compares every FY, including current and prior.
  An FY that has only sample loads counts as `MISSING`.
- **Backfill:** `--backfill --allow-full` loads every FY the API reports.
- The old `payment_date` incremental was removed (late-dated and future period-end rows made it unreliable).

## Silver contract (owned by ML Analytics Engineering)
- For each (government unit, source document, `fiscal_year`), silver keeps only the rows whose `_dlt_load_id` is the
  latest load of that FY with `is_complete_fy_load = true`, ordered by `ingested_at`, then `_dlt_load_id`
  (sample loads are ignored). Rows the source deleted then drop out, because they are absent from the newer load;
  corrected rows appear with their new values.
  Note: "latest `_dlt_load_id` per `primary_key`" alone would NOT drop deleted rows, since a deleted key's latest
  load is still its old one. The per-FY rule above is what gives the intended result.
- **Fallback (lead decision):** if an FY has no complete load yet (only samples), silver keeps the latest row per
  `primary_key` for that FY and sets `fy_load_complete = false` so DQ can warn. Otherwise `fy_load_complete = true`.
- Two identical loads append bronze history but produce the same silver rows.

## Run (from the repository root)
```bash
uv sync --frozen
set -a && source .env && set +a          # DESTINATION__POSTGRES__CREDENTIALS__* for ml_ingest; never print values
uv run python ingestion/pipelines/ramsey_payments.py --allow-full                        # monthly: current + prior FY, whole
uv run python ingestion/pipelines/ramsey_payments.py --check-closed --allow-full         # closed FYs: compare + reload diffs
uv run python ingestion/pipelines/ramsey_payments.py --check-closed --dry-run            # closed FYs: compare only
uv run python ingestion/pipelines/ramsey_payments.py --check-closed --all-fys --dry-run   # every FY: compare only
uv run python ingestion/pipelines/ramsey_payments.py --fiscal-year 2025 --limit 2000     # bounded sample of one FY
uv run python ingestion/pipelines/ramsey_payments.py --backfill --allow-full             # all FYs (~2.2M rows)
uv run python ingestion/pipelines/ramsey_payments.py --destination duckdb --limit 100    # local dev sample
```
Guards: whole-FY loads and the backfill need `--allow-full`. A lock file (`.ramsey_payments.lock`, `fcntl.flock`)
stops a second run from starting while one is still going.

## Tests
`tests/test_ramsey_payments.py` runs offline: Socrata is replaced by an in-memory fake and a socket guard blocks
non-local connections. It loads into Postgres (the default destination) using `DESTINATION__POSTGRES__CREDENTIALS__*`
or the libpq `PG*` variables, and is skipped when no Postgres is reachable. It drops and recreates the `bronze`
schema, so point it only at a disposable test database, never at a database holding real loads.

```bash
uv run pytest tests/test_ramsey_payments.py
```

## Results so far
- Box Postgres backfill (Dec 14, 2026 04:35 CT): FY2017-FY2026, 2,214,235 rows, every FY matched the API on count
  and sum(amount). Nothing has been loaded on crkuchlenz-mint.
- Earlier DuckDB sample loads on the box are not in Postgres.
