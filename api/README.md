# Municipal Ledger API and Parquet export (RC-06 draft)

Box-only draft by ML API, Dec 28 2026. Nothing here is deployed or published, and Charles's machine was not touched.

Read-only API over `gold.transaction_public` (gold contract v1, 33 columns), connecting as the `ml_api_ro`
role, plus a streaming Parquet exporter for bulk downloads. The API binds to `127.0.0.1:8000` only.

- API contract: [`openapi.yaml`](openapi.yaml) (OpenAPI 3.1)
- Gold contract: [`gold_contract_v1.json`](gold_contract_v1.json) (versioned, machine-readable)
- Design notes: [`API_DESIGN_NOTES.md`](API_DESIGN_NOTES.md)

## Files
- `app/main.py`: FastAPI app (`GET /v1/transactions`, `GET /healthz`, `GET /v1/meta`, docs)
- `app/masking.py`: second-layer masking rules, shared by the API and the exporter
- `export_parquet.py`: streaming Parquet exporter with build-status gate, verification and atomic swap
- `gold_contract_v1.json`: gold contract v1 (33 columns, types, enums, masking rules, export projection)
- `openapi.yaml`: OpenAPI 3.1 spec served at `/openapi.json`, `/docs` and `/redoc`
- `tests/`: integration tests (scratch Postgres on port 55433) and `tests/test_export_parquet.py`

## Setup (uv, from the repository root)
```bash
uv sync                      # installs runtime + dev tools from pyproject.toml / uv.lock
```
The exporter needs `pyarrow`, which is not yet in the RC-05 `pyproject.toml`. Requested dependency
(for RC-05 to add): `"pyarrow>=17"` under `[project] dependencies`. Until then: `uv pip install pyarrow`.

## Run the API (localhost only)
```bash
export ML_API_DSN='postgresql://ml_api_ro@127.0.0.1:5433/municipal_ledger'   # password via env / .pgpass, never in git
uv run uvicorn app.main:app --app-dir api --host 127.0.0.1 --port 8000
```
Always pass `--host 127.0.0.1`. Nothing is public.

`ml_api_ro` gets `random_page_cost = 1.1`, `jit = off` and `idle_in_transaction_session_timeout = 5s`
as role settings from RC-05 (`platform/db/init/02-roles-and-grants.sh`), so the API no longer sets
`random_page_cost` per session.

## Interactive docs
With the API running, open:

| URL | What |
|---|---|
| http://127.0.0.1:8000/docs | Swagger UI: try requests from the browser |
| http://127.0.0.1:8000/redoc | ReDoc: readable reference |
| http://127.0.0.1:8000/openapi.json | The OpenAPI 3.1 document (same as `openapi.yaml`) |
| http://127.0.0.1:8000/healthz | 200 when gold is readable and matches the contract, else 503 |
| http://127.0.0.1:8000/v1/meta | API/contract versions, gold status, served fields, enums, export summary |

The docs describe the filters, keyset pagination, masking rules and bulk Parquet downloads, with examples.

## API behaviour
- Filters (AND): `government_unit` (repeatable), `date_from`/`date_to`, `amount_min`/`amount_max`,
  `payee`, `fund`, `department`, `fiscal_year` (repeatable), `transaction_type` (repeatable; other values 422).
- Pagination: keyset on `(transaction_date DESC, transaction_id DESC)`, undated rows last. Cursors are tied to their filters.
- Masking (second layer after gold, `app/masking.py`): masked if `is_masked` is true or null, or the name is null or
  `Private individual`. Non-payroll rows are masked unless `payee_type` is `organization`, `government` or
  `aggregate` (fail closed). Payroll follows gold's `is_masked`; a payroll row whose `payroll_component` is not
  `gross` (null, `deduction`, `benefit`, `garnishment`, `employer_contribution`, `net`, `other`, `unknown`)
  is masked unless `payee_type = aggregate`.
  Masked rows: `payee_name = "Private individual"`, null `payee_id`, `description`, `payee_address`;
  `check_number` and `invoice_number` are returned. `description` is also null when `is_sensitive_context` is true.
- `payee_alias_id` and `fiscal_period` are never returned. The `payee` filter only searches unmasked rows.
- Temporary DB errors are retried once; 503 `gold_rebuilding` / `database_unavailable` carry `Retry-After: 30`.
  Every response carries `X-Request-Id`. Logs never contain the DSN, query parameters or row data.

## Parquet export
```bash
export ML_API_DSN='postgresql://ml_api_ro@127.0.0.1:5433/municipal_ledger'
uv run python api/export_parquet.py --build-status data/exports/build_status.json
uv run python api/export_parquet.py --build-status data/exports/build_status.json --verify-only
```
Options: `--build-status` (or `--build-manifest`, same thing), `--output` (default `data/exports/ramsey`),
`--contract` (default `api/gold_contract_v1.json`), `--verify-only`.

Exit codes: 0 ok, 1 export failed, 2 build-status gate rejected, 3 privacy guard failed.

Output (gitignored by `data/exports/` and `*.parquet`):
```
data/exports/ramsey/
  manifest.json
  fiscal_year=2017/part-00000.parquet
  ...
  fiscal_year=__null__/part-00000.parquet    # only if some rows have no fiscal_year
```

How it works:
1. **Gate.** Reads the build-status JSON before connecting. Export is refused unless the build is verified.
2. **Snapshot.** Connects as `ml_api_ro` and reads only `gold.transaction_public` in one
   `REPEATABLE READ READ ONLY` transaction through a server-side cursor (bounded memory).
3. **Contract check.** All 33 contract columns must exist, `amount` must be `numeric(14,2)` and
   `transaction_date` must be `date`.
4. **Masking.** Applies the same second-layer guard as the API, then checks every row again.
5. **Write.** Writes Parquet (zstd) per fiscal year into a temporary sibling directory. `amount` stays
   `decimal128(14,2)`, `transaction_date` stays `date32`, `dq_flags` stays a list of strings.
6. **Verify.** Re-reads every file: schema, row counts, exact decimal sums, SHA-256, masking. If the
   build-status file has gold totals, they must match exactly. Every fiscal year in gold must be listed as complete.
7. **Swap.** Only after verification, renames the temporary directory into place. Any failure removes the
   temporary directory and leaves the previous export intact.

### Projection
Parquet has 32 columns: all gold contract v1 columns except `payee_alias_id`. `payee_alias_id` is a surrogate
payee linkage key that the JSON API never returns, so it is omitted from both (see `gold_contract_v1.json`,
`payee_alias_id_decision`). `fiscal_period` is included in Parquet.

### Build-status gate file (`ml-build-status-v1`)
Produced outside the API role (for example from `dbt build` results and DQ checks), because `ml_api_ro`
cannot read silver, bronze or dbt artifacts.
```json
{
  "schema": "ml-build-status-v1",
  "status": "verified",
  "dbt_build": {"status": "success"},
  "privacy_checks": {"status": "passed"},
  "contract_version": "1",
  "source": "gold.transaction_public",
  "build_id": "ramsey-2026-12",
  "built_at": "2026-12-28T12:00:00Z",
  "load_identifiers": {"dbt_invocation_id": "<id>", "dlt_load_ids": ["<id>"]},
  "fiscal_years": [{"fiscal_year": 2025, "complete": true}, {"fiscal_year": 2026, "complete": true}],
  "gold": {"row_count": 2214235, "amount_sum": "8397379324.63"}
}
```
Required: `status` (`verified` or `passed`), `dbt_build` success, `privacy_checks` passed,
`contract_version` = `"1"`, and a non-empty `fiscal_years` list where every entry has `complete: true`.
Optional: `source`, `build_id`, `built_at`, `load_identifiers` (copied into the manifest), and `gold`
totals (checked exactly against the export).

### manifest.json
```json
{
  "manifest_version": "1",
  "contract_id": "gold_contract_v1",
  "contract_version": "1",
  "exporter_version": "1.0.0",
  "source": "gold.transaction_public",
  "exported_at": "2026-12-29T03:00:00Z",
  "snapshot": {"isolation": "repeatable read", "read_only": true, "pg_snapshot": "..."},
  "load_identifiers": {"dbt_invocation_id": "<id>"},
  "build_status": {"status": "verified", "...": "approved fields from the gate file"},
  "columns": ["transaction_id", "..."],
  "omitted_columns": ["payee_alias_id"],
  "row_count": 0,
  "null_amount_rows": 0,
  "amount_sum": "0.00",
  "partitions": [
    {"fiscal_year": 2025, "path": "fiscal_year=2025/part-00000.parquet", "row_count": 0,
     "null_amount_rows": 0, "amount_sum": "0.00", "sha256": "<hex>", "bytes": 0}
  ]
}
```
`exported_at` is UTC ISO-8601. Sums are exact decimal strings. `amount_sum` ignores null amounts.

## Test (scratch Postgres on port 55433, never the platform DB on 5433)
```bash
psql -h 127.0.0.1 -p 55433 -U postgres -d ml_api_test -f api/tests/seed_fixture.sql
psql -h 127.0.0.1 -p 55433 -U postgres -d postgres -f api/tests/make_contract_db.sql
cd api && uv run pytest tests -q
uv run python -c "import yaml; from openapi_spec_validator import validate; validate(yaml.safe_load(open('api/openapi.yaml')))"
uv run ruff check api && uv run ruff format --check api && uv run mypy api
```
The fixture builds the 33-column gold contract v1 (no `payee_is_masked`, no `payee_public_id`) and applies the
RC-05 role settings to `ml_api_ro`.
