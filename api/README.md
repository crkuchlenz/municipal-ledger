# Municipal Ledger API: GET /v1/transactions (PoC stub)

Box-only draft by ML API, Dec 13 2026. Nothing here is deployed, and Charles's machine was not touched.

Read-only endpoint over `gold.payment_public`, connecting as the `ml_api_ro` role.
Column contract: ML Analytics Engineering's dbt model `../dbt/models/gold/payment_public.sql`
and `../dbt/CONTRACT_NOTES.md`.
API contract: [`openapi.yaml`](openapi.yaml) (OpenAPI 3.1). Notes: [`API_DESIGN_NOTES.md`](API_DESIGN_NOTES.md).

## Files
- `openapi.yaml`: OpenAPI 3.1 spec for `GET /v1/transactions`
- `app/main.py`: FastAPI stub (parameterized SQL, keyset pagination over text ids, masking)
- `tests/seed_fixture.sql`: scratch gold table with the contract columns and fake data
- `tests/make_contract_db.sql`: builds `ml_api_alias` (contract minus `is_masked`) to check the API refuses it
- `tests/test_api.py`: integration tests
- `requirements.txt`, `requirements-dev.txt`

## Run locally (localhost only)
```bash
python3.12 -m venv .venv && . .venv/bin/activate
pip install -r requirements.txt

# DSN for the read-only role comes from the environment. Never hard-code credentials.
export ML_API_DSN='postgresql://ml_api_ro@127.0.0.1:5432/<db>'   # password via env/.env, not in git

uvicorn app.main:app --host 127.0.0.1 --port 8000
```
Always pass `--host 127.0.0.1`. Do not bind `0.0.0.0`: the PoC is local-only and nothing is public.

- Docs: http://127.0.0.1:8000/docs (serves `openapi.yaml`)
- Example: `curl 'http://127.0.0.1:8000/v1/transactions?government_unit=mn-ramsey-county&date_from=2026-01-01&limit=50'`
- Next page: repeat the same query and add `&cursor=<pagination.next_cursor>`

## Behaviour
- Filters (AND): `government_unit` (text id such as `mn-ramsey-county`, or exact name; repeatable),
  `date_from`/`date_to` (inclusive), `amount_min`/`amount_max` (inclusive), `payee` (case-insensitive
  substring), `fund`, `department` (exact code or name).
- Ids are strings: `transaction_id`, `government_unit.id`, `payee_id`, `source_document_id`.
- Pagination: keyset on `(transaction_date DESC, transaction_id DESC)`, undated rows last. `limit` default 100,
  max 1000. `next_cursor` is opaque and tied to the filters (400 `cursor_filter_mismatch` otherwise).
- Null amounts: rows with `amount = NULL` are returned normally (ordering uses date and id, not amount),
  but any `amount_min` or `amount_max` filter excludes them.
- Masking (gold masks upstream; the API re-checks as a second layer). A row is masked if gold's `is_masked`
  is true or null, if `payee_name` is null or `Private individual`, or if `payee_type` is `individual`,
  `unknown` or null. The deprecated `payee_is_masked` alias is not read.
  Masked rows return `payee_name = "Private individual"`, `is_masked = true`, and null `payee_id`,
  `description`, `check_number`, `invoice_number`, `payee_address`. `payee_alias_id` is never returned.
  Date, amount, government unit, fund, department and account stay visible.
- The `payee` filter only searches unmasked rows, so it cannot reveal a private individual's name.
- Amounts are decimal strings (e.g. `"2450.00"`) or null.
- Errors: `{"error": {"code", "message", "details"?}}` with 400, 422, 500 or 503
  (503 `gold_contract_mismatch` if gold lacks contract columns).
- DB sessions are read-only (`default_transaction_read_only=on`) with a 15 s statement timeout.

## Test (scratch Postgres on the box)
```bash
pip install -r requirements-dev.txt
psql -d ml_api_test -f tests/seed_fixture.sql
psql -d postgres -f tests/make_contract_db.sql
pytest -q tests
python -c "import yaml; from openapi_spec_validator import validate; validate(yaml.safe_load(open('openapi.yaml')))"
```
