# Municipal Ledger PoC: data quality & governance drafts (DQ)

Owner: ML Data Quality & Governance. Drafted Dec 13, 2026 on the shared box only. Nothing was run on or copied to crkuchlenz-mint.
Inputs: `../poc-plan.md` (layers bronze/silver/gold, silver.transaction, gold.payment_public, roles) and `../roadmap-draft.md` section 4 (proposed column names).

## Files
| Path | What it is |
|---|---|
| `models/schema.yml` | dbt schema tests: unique/not_null on keys, accepted_values, relationships (FKs), bronze source not_null on lineage columns. Built-in tests only, so no packages.yml. |
| `tests/assert_transaction_*.sql` | Singular tests: unique source row, duplicate record_hash (warn), amount sanity (absurd = fail; zero/negative/outlier = warn), date sanity (future / before floor = fail; outside document period = fail). |
| `tests/assert_source_document_*.sql` | Provenance: every source document has a locator (URL, or storage_uri for MGDPA responses) and a non-future retrieved_at; missing period = warn. |
| `tests/reconcile_bronze_silver_row_counts.sql` | Per source document: bronze = silver + rejects, exact (0-row tolerance); also catches rows in both, orphans, duplicate refs. |
| `tests/reconcile_bronze_silver_amount_totals.sql` | Per source document: sum(bronze) = sum(silver) + sum(rejects), tolerance $0.01; unparsed bronze amounts fail. |
| `tests/reconcile_document_printed_totals.sql` | Silver total vs total printed on the source document/county report (needs silver.source_document_control_total). `warn_document_missing_printed_total.sql` lists documents without one. |
| `tests/reconcile_silver_gold_rows_and_totals.sql` | Masking must not drop rows or change amounts. |
| `tests/assert_gold_*.sql` | Privacy + provenance on gold.payment_public: non-org payees masked, label consistent, no restricted columns, no raw-name leak, source doc + retrieved_at (+URL) present. |
| `models/staging/stg_bronze__ramsey_rows.sql` | Sketch: uniform bronze row contract for reconciliation (latest _dlt_load_id per document). |
| `macros/payee_privacy.sql` | `normalize_payee_name`, `payee_public_id` (salted HMAC-SHA256; salt from env `ML_PAYEE_HASH_SALT`). |
| `models/intermediate/int_payee_classification.sql` | Sketch: classify payee alias, mask by default. |
| `models/gold/payment_public.sql` | Sketch: masked published view with provenance columns, fails closed. |
| `seeds/*.csv` | sensitive_context_keywords, government_entity_list, known_vendor_list, payee_privacy_override (placeholders to fill). |
| `payee_privacy_rule.md` | Masking rule, decision order, published fields, test cases, override process. |
| `mgdpa_privacy_checklist.md` | Pre-publish privacy checklist with statute sections checked on revisor.mn.gov. |
| `_check_project/` | Scratch dbt project used only to validate the drafts on the box (safe to delete). |

## Allowed drops (bronze -> silver)
Only rows recorded in `silver.transaction_reject` with one of: header_or_footer, subtotal_or_total_row, blank_row, non_transaction_row, duplicate_source_row, unparseable_amount, unparseable_date, missing_payee, out_of_scope_record_type. Anything else is an unexplained loss and fails reconciliation. Masking is **not** a drop: masked rows stay in gold with their amount.

## Validation done (box, Postgres 17 + dbt-core 1.12, toy fixture)
- Clean 3-row fixture: 84/84 tests pass; classifier masked "Smith, John", showed ACME PLUMBING LLC and CITY OF SAINT PAUL.
- Injected defects (future date, $0 amount, one silver row deleted): date tests failed, zero-amount warned, bronze->silver row/amount reconciliation and printed-total reconciliation failed, as intended.
- Classifier cases: JANE Q PUBLIC, NORTH STAR, SMITH & JONES, Estate of Mary Doe masked; ABC SERVICES INC masked by sensitive context (MFIP); Ramsey County shown; SMITH & JONES LLP shown.
- Note: with `dbt build`, a failing upstream test skips downstream models (e.g. gold); use `dbt run` then `dbt test` to see all results.

## Assumptions
1. Column names follow roadmap-draft.md (payment -> transaction). ML Analytics Engineering's `canonical_schema_v0.md` did not exist yet; rename to match it.
2. Bronze table name `bronze.ramsey_transactions` is a placeholder; bronze gets a stable `source_row_ref`.
3. New tables proposed: `silver.transaction_reject`, `silver.source_document_control_total`; seeds for lists/overrides.
4. Thresholds are placeholders: date floor 1990-01-01, outlier warn $10M, absurd fail $1B, amount tolerance $0.01.
5. "Fiscal period" = the source document's period_start/period_end.
6. Source formats (Ramsey portal export, county #2 CSV/PDF) are not yet verified.

## Open questions
For the lead (ML Data):
1. Confirm model/column names once AE's canonical schema lands; confirm `transaction_reject` and `source_document_control_total`.
2. Should silver be restricted from ml_api_ro only, or also from analysts? (Plan: ml_api_ro reads gold only.)
3. Keep `payee_public_id` for unmasked payees too (current sketch) or only for masked ones?
4. Who curates known_vendor_list and government_entity_list?

For Charles:
1. Confirm "Private individual" label and mask-by-default for unknown names (business names without a suffix stay hidden until reviewed).
2. Approve where the hash salt lives (e.g. .env on the Mint desktop) and who holds it.
3. Whether to get attorney review of the masking policy before any public demo.

Legal: all MGDPA classification questions need verification by a qualified attorney.
