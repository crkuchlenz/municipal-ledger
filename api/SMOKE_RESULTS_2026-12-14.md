# Smoke results: GET /v1/transactions against real Ramsey data (Dec 14 2026)

Box and localhost only. Database: platform Postgres at 127.0.0.1:5433, role `ml_api_ro`.
The DSN was loaded from `platform/.env` inside the process and never printed.
uvicorn ran on 127.0.0.1:8000. The compose files, the database and its indexes were not changed.

## Contract sync
- `dbt/CONTRACT_NOTES.md` is round 4 (file time Dec 14, 05:07 CT).
- The live `gold.transaction_public` columns, read from information_schema as `ml_api_ro`, match round 4. There was no column drift.
- One gap: the API had no `fiscal_year` filter, and the smoke test asks for one. I added a repeatable `fiscal_year` filter (SQL `fiscal_year = ANY(...)`, included in the cursor fingerprint) to `app/main.py` and `openapi.yaml`.
- While adding it, the `department` parameter assignment was briefly misplaced, which broke the department filter. That was fixed before any measurement.
- Existing test suite on scratch Postgres: **43 passed**. The OpenAPI spec is valid.

## Contention
ML Data Quality ran `dbt build --threads 1` on the same Postgres several times:
- One run started around 05:58 CT and ended before 06:08.
- The next ran from about 06:08 to 06:20 (rc=0).
- Another started about 06:23 and was still at step 54 of 129 at 06:29, when the 30-minute wait cap was reached.
- Another started about 06:34.

The filter checks (about 06:23 to 06:26) and the latency and EXPLAIN runs (about 06:30 to 06:34) therefore **overlap a dbt build and were taken under contention**.
The full pagination and privacy scan (about 05:15 to 05:37) ran before these builds. After the rebuilds, gold still has 2,214,235 rows, but the masked count changed from 815,760 to 798,794.

## a) Full pagination (limit=1000, unfiltered)
| Metric | Result |
|---|---|
| Rows returned by the API | 2,214,235 |
| `SELECT count(*)` | 2,214,235 (match) |
| Distinct transaction_id | 2,214,235 (0 duplicates) |
| Pages | 2,215 |
| Total time | 1,373.5 s (about 22.9 min, about 0.62 s per page) |

## b) Filter checks
Filters returning more than 300k rows were checked on their first 20 pages (20,000 rows, no duplicates), with the total verified by a direct SQL count.

| Query | API result | SQL count | Match |
|---|---|---|---|
| fiscal_year=2024 | 225,395 (full walk) | 225,395 | yes |
| fiscal_year=2024 & 2025 | first 20 pages, 20,000 rows | 458,735 | yes |
| transaction_type=payroll | first 20 pages, 20,000 rows | 636,587 | yes |
| transaction_type=journal_entry | first 20 pages, 20,000 rows | 371,135 | yes |
| transaction_type=payment | first 20 pages, 20,000 rows | 1,206,513 | yes |
| transaction_type=payroll & journal_entry (repeated) | first 20 pages, 20,000 rows | 1,007,722 | yes |
| payee=county | 7,840 (full walk) | 7,840 | yes |
| payee=paving | 256 (full walk) | 256 | yes |
| payee=Payroll | first 20 pages, 20,000 rows | 636,596 | yes |
| transaction_type=salary | HTTP 422 | | yes |

The SQL counts for payee use the API's own masking expression, because the payee filter skips masked rows.
No 503 occurred during these checks.

## c) Latency (60 requests each, limit=100, under dbt contention)
| Query | p50 ms | p95 ms | max ms | p95 > 300 ms |
|---|---|---|---|---|
| First page, unfiltered | 913.1 | 942.1 | 954.0 | yes |
| fiscal_year=2024 | 272.8 | 287.6 | 293.7 | no |
| transaction_type=payroll | 420.9 | 436.2 | 491.0 | yes |
| payee=county | 387.0 | 430.4 | 471.2 | yes |
| government_unit + date range (2024-01-01 to 2024-03-31) | 220.7 | 249.3 | 258.7 | no |
| amount range 10000..50000 | 274.7 | 299.8 | 322.6 | no (borderline) |
| Deep cursor page, after row 1,500,000 | 467.4 | 533.1 | 608.4 | yes |

All 420 requests returned 200.

## d) Privacy
- Full scan over the whole pagination: **815,760 masked rows checked, 0 violations**.
- A violation would be a masked row with a payee_name other than `Private individual`, or a non-null description, payee_address or payee_id, or any alias, hash or public-id key.
- Also checked: 0 rows with `is_sensitive_context` had a description. 636,587 aggregate payroll rows were returned unmasked, as designed.
- After the rebuilds, gold has 798,794 masked rows. A direct SQL check found 0 gold-masked rows with a leaked field, and an API spot check of the first 50 pages (15,676 masked rows) found 0 violations.

## EXPLAIN (ANALYZE, BUFFERS), as ml_api_ro
`gold.transaction_public` has **no indexes**. Every query does a parallel sequential scan of about 114k buffers (about 890 MB, mostly read from disk), then a top-N heapsort.
The sort key is `((transaction_date IS NULL)), transaction_date DESC, transaction_id DESC`. JIT adds about 50 to 65 ms per query.

| Query | Plan | Execution |
|---|---|---|
| First page, unfiltered | Parallel Seq Scan, 2.21M rows, then sort | 957 ms |
| transaction_type=payroll | Parallel Seq Scan with filter | 426 ms |
| payee=county | Parallel Seq Scan with ILIKE and masking filter | 369 ms |
| Deep cursor | Parallel Seq Scan with row comparison, 500k rows removed per worker | 446 ms |
| fiscal_year=2024 | Parallel Seq Scan with filter | 275 ms |
| amount range | Parallel Seq Scan with filter | 264 ms |

## Index recommendations (not created)
The keyset order is `(transaction_date IS NULL), transaction_date DESC, transaction_id DESC`. Undated rows come last, and there are none today, but the index must include the expression to match the ORDER BY.
1. **Keyset index (primary):**
   `CREATE INDEX ON gold.transaction_public ((transaction_date IS NULL), transaction_date DESC, transaction_id DESC);`
   This serves the first page, deep cursor pages, date ranges and government_unit plus date range, as an ordered index scan that stops after `limit` rows.
2. **Type filter:**
   `CREATE INDEX ON gold.transaction_public (transaction_type, (transaction_date IS NULL), transaction_date DESC, transaction_id DESC);`
3. **Fiscal year filter:**
   `CREATE INDEX ON gold.transaction_public (fiscal_year, (transaction_date IS NULL), transaction_date DESC, transaction_id DESC);`
4. **Government unit plus date range:**
   `CREATE INDEX ON gold.transaction_public (government_unit_id, (transaction_date IS NULL), transaction_date DESC, transaction_id DESC);`
   This is optional while there is only one unit; index 1 already covers date ranges.
5. **Payee substring (`ILIKE '%x%'`):** a btree cannot help a leading-wildcard search. Use a trigram index:
   `CREATE EXTENSION IF NOT EXISTS pg_trgm;`
   `CREATE INDEX ON gold.transaction_public USING gin (payee_name gin_trgm_ops);`
   Creating an extension needs elevated rights, so Platform should decide. The `payee` filter also evaluates the masking expression on every row.
6. **Amount range:** optional.
   `CREATE INDEX ON gold.transaction_public (amount);`
   It is low priority because p95 is about 300 ms and the range is not selective enough to beat the ordered scan in every case.

Indexes should be built by Platform or dbt, for example in a post-hook, and rebuilt or checked after each gold table rebuild, because dbt recreates the table.
Also consider `jit = off` for the API role or session: JIT costs about 50 to 65 ms on these short queries.

## 503 finding
- The 503 `database_unavailable` happened once, earlier, in `filters_latency.py` while paging `transaction_type=payroll`, during a DQ `dbt build`.
- It did **not** recur in this continuation: the filter checks and all 420 latency requests returned 200, even though a build was running.
- Likely cause: dbt rebuilds gold by dropping and recreating or swapping the table. A request during the swap can fail with "relation does not exist", a lock wait past the 15 s statement timeout, or a serialization error. The API maps every `psycopg.Error` to 503 `database_unavailable`, so the cause is not visible to clients. The server log did not capture the underlying error because uvicorn ran at warning level.
- Suggestions:
  - Have dbt rebuild gold into a new table and swap it in within one transaction (`ALTER TABLE ... RENAME`), so readers never see a missing table. This is for AE/Platform.
  - In the API, retry once or twice on transient errors: undefined table, lock timeout, serialization failure, or deadlock.
  - Return 503 with code `gold_rebuilding` and a `Retry-After` header when the gold relation is missing or locked, instead of the generic `database_unavailable`.
  - Log the exception class and SQLSTATE server-side, without the DSN.

## Files
- `smoke/paginate_result.json`, `smoke/filters2_result.json`, `smoke/latency_result.json`, `smoke/explain.txt`

## Latency before/after indexes (added 08:06 CT)
All runs: 60 requests per query, limit=100, HTTP against uvicorn on 127.0.0.1:8000, database 127.0.0.1:5433 as ml_api_ro. Times are p50 / p95 in ms.

| Query | Before, 06:32 (no indexes, dbt contention, seq scan + sort) | 07:44 (indexes, before planner fix) | Now, 08:05 (indexes + random_page_cost=1.1, jit=off, autocommit) | Plan now |
|---|---|---|---|---|
| First page, unfiltered | 913.1 / 942.1 | 7.0 / 7.8 | 7.4 / 9.4 | Index Scan gold_tp_keyset_idx |
| fiscal_year=2024 | 272.8 / 287.6 | 246.2 / 347.5 | 7.2 / 8.9 | Index Scan gold_tp_fy_keyset_idx |
| transaction_type=payroll | 420.9 / 436.2 | 7.6 / 9.2 | 8.2 / 10.0 | Index Scan gold_tp_type_keyset_idx |
| payee=county | 387.0 / 430.4 | 48.7 / 55.4 | 49.1 / 57.7 | Parallel Index Scan gold_tp_keyset_idx + ILIKE filter (trigram index not chosen) |
| government_unit + date range | 220.7 / 249.3 | 21.8 / 25.1 | 19.0 / 21.7 | Index Scan gold_tp_keyset_idx |
| amount range 10000..50000 | 274.7 / 299.8 | 139.3 / 154.9 | 9.0 / 11.6 | Index Scan gold_tp_keyset_idx + filter |
| Deep cursor, after row 1,500,000 | 467.4 / 533.1 | 42.6 / 52.4 | 36.0 / 41.0 | Merge Append of Index Scans gold_tp_keyset_idx |
| transaction_type=payroll & journal_entry | not run | 8.5 / 10.9 | 8.3 / 11.1 | Merge Append of Index Scans gold_tp_type_keyset_idx |
| fiscal_year=2023 & 2024 | not run | not run | 7.6 / 8.9 | Merge Append of Index Scans gold_tp_fy_keyset_idx |

All requests returned 200. No dbt build was running during the 07:44 or 08:05 runs.

Other runs, not used as the "after" baseline:
- 07:20: indexed, but a dbt build was running at the start. Similar to 07:44 (fiscal_year=2024 231.6 / 242.5).
- 07:33 to 07:36: **invalid**. A dbt build started at 07:33:21 and had swapped in a gold table with only `gold_tp_payee_name_trgm_idx`; the keyset indexes were missing. Plans were Seq Scan + sort (first page 840 / 869, deep cursor 523 / 573). The indexes were back after that build finished (checked 07:43).

### fiscal_year
The SQL already used scalar `fiscal_year = $n` for a single value (checked in the generated SQL), and UNION ALL of per-value scalar queries for several values. The planner still chose `gold_tp_keyset_idx` with `Filter: fiscal_year = 2024`, removing 437,834 rows (about 230 ms). With the default `random_page_cost = 4`, the fy index looks more expensive because of random heap fetches. Setting `random_page_cost = 1.1` as a connection startup option on the API pool makes it pick `gold_tp_fy_keyset_idx` (0.3 ms in the database). No other query's plan got worse. The EXPLAIN connection in `smoke/latency2.py` now uses the same startup options as the app.

### payee
`gold_tp_payee_name_trgm_idx` (GIN, `extensions.gin_trgm_ops`) is live. ml_api_ro can use it: with seq scans disabled, `payee_name ILIKE '%county%'` uses a Bitmap Index Scan on it. For the ordered LIMIT 101 query the planner still prefers the parallel keyset index scan with a filter, about 40 ms in the database. Payee matching stays ILIKE; no similarity() or % operator.

### Transactions and sessions
Pool connections use autocommit, startup options `default_transaction_read_only=on`, `statement_timeout=15000`, `random_page_cost=1.1`, and `check=ConnectionPool.check_connection`. 25P03 and closed connections are retried once. The app's pooled session was `idle` (not idle in transaction) between requests.
