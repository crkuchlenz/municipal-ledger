---
title: "Transformation"
date: 2026-12-28
tags: [municipal-ledger, lineage, dbt, silver, gold]
updated: 2026-12-28
source: dbt/{models,macros,CONTRACT_NOTES.md,README.md,reports}; dq/
---

# Transformation: bronze to silver to gold (dbt)

Previous: [Extraction](<Extraction.md>). Next: [Privacy and Masking](<Privacy%20and%20Masking.md>). Overview: [Data Lineage Overview](<Data%20Lineage%20Overview.md>).

Owner: ML Analytics Engineering; classification rules, seeds and many tests come from ML Data Quality & Governance. DQ files are vendored copies in `dbt/` (no symlinks); re-copy from `dq/` when DQ changes them. dbt runs as `ml_transform` (`ML_PG_USER`, `ML_PG_PASSWORD`).

```mermaid
flowchart TB
    B[("bronze.ramsey_expenditures")] --> S1["stg_ramsey__payments (view)"]
    S2["stg_county2__payments (disabled placeholder)"] -.-> U
    S1 --> U["int_payments_unioned (view)<br/>payee_normalized, record_hash"]
    U --> F["int_fy_load_selected (table)<br/>latest complete load per FY"]
    F --> PA["payee_alias"]
    PA --> PC["int_payee_classification"]
    PC --> P["payee (+ payee_hash)"]
    F --> D["int_source_lines_deduped (view)<br/>record_id + dimension keys"]
    PA --> D
    U --> DIM["fund, department, account"]
    DIM --> D
    D --> T["silver.transaction"]
    GU["government_unit (seed)"] --> G
    SD["source_document"] --> G
    T --> G["gold.transaction_public<br/>materialized gold_table"]
    P --> G
    PC --> G
```

## Staging
- **`stg_ramsey__payments`** maps Ramsey columns to the common staging contract used by every county:
  - `government_unit_id = 'mn-ramsey-county'`, `source_system = 'ramsey_socrata_expenditures'`, `source_row_ref = primary_key`.
  - Parses dates (`ml_parse_date`) and amounts (`ml_parse_amount`); trims text and turns blanks into NULL.
  - `check_number = payment_number`; `invoice_number = invoice_id`; `payee_address` is NULL.
  - `is_complete_fy_load` coalesced to false; treated as false if the column is missing (older scratch sample).
  - Sets `transaction_type` and `payroll_component` (below).
- **`stg_county2__payments`**: disabled placeholder for the second PoC county. See [Other Sources and County Coverage](<Other%20Sources%20and%20County%20Coverage.md>).
- **`int_payments_unioned`**: union of enabled county staging models; adds `payee_normalized` and `record_hash` (md5 over content columns, for cross-load duplicate checks).

## Load selection and keys
- **`int_fy_load_selected`** (table) applies the silver load rule per (government_unit_id, source_document_id, fiscal_year):
  - If the FY has at least one complete load, keep only the rows of its latest complete load (by `ingested_at`, then `_dlt_load_id`). `fy_load_complete = true`.
  - Otherwise (fallback), keep the latest row per `source_row_ref` and set `fy_load_complete = false`.
  - On the full backfill every FY had a complete load, so the fallback never ran.
- **`int_source_lines_deduped`**: adds `record_id = md5(government_unit_id | source_document_id | source_row_ref)`, which becomes `transaction_id`, and joins the payee, fund, department and account keys.
- Surrogate keys are md5 of '|'-joined, null-safe parts (`ml_surrogate_key`), kept as text.

## Silver models
| Model | Grain / content |
|---|---|
| `government_unit` | from seed `government_unit_seed.csv` (`mn-ramsey-county`, `mn-state-of-minnesota`) |
| `source_document` | one row per distinct `source_document_id`; channel `portal` for Ramsey; URL `https://data.ramseycountymn.gov/d/4htu-nawa`; `sha256` NULL (no per-extract hash captured yet) |
| `payee_alias` | distinct raw payee string per government unit; `payee_normalized` via DQ's `normalize_payee_name`; `payee_id` = md5 of the normalized name (exact normalized match) |
| `int_payee_classification` | one row per alias: `payee_type`, `classification_rule`, `alias_in_sensitive_context`, `is_masked` |
| `payee` | one row per normalized name; `payee_type` rolled up fail-closed across aliases; salted `payee_hash` (silver only) |
| `fund`, `department`, `account` | distinct code/name pairs per government unit; UCOA mapping columns are NULL/`unmapped` for now |
| `transaction` | one source line per (government_unit_id, source_document_id, source_row_ref); all record types |

`silver.transaction` also carries `fy_load_complete`, `is_sensitive_context`, `alias_in_sensitive_context`, `is_source_redacted`, `is_year_end_period_entry` and `dq_flags` (`missing_or_bad_date`, `future_year_end_period_entry`, `future_date`, `missing_or_bad_amount`, `missing_payee`, `negative_amount`, `missing_account`, `voided`). Raw payee names stay in silver.

Payee hash: `silver.payee.payee_hash` is a salted HMAC-SHA256 for internal dedupe. The salt comes from env `ML_PAYEE_HASH_SALT` or dbt var `ml_payee_hash_salt`; if unset the hash is NULL (it was NULL on the full build). It never reaches gold.

## transaction_type
From `payment_method` in Ramsey staging:
- `Journal Entry` → `journal_entry`
- `Payroll` → `payroll`
- NULL → `other`
- anything else → `payment` (Check, EFT/ACH, Procurement Card, Payment Plus, Reimbursement, Wire, Intra-County)

Allowed values: payment, payroll, journal_entry, transfer, refund, other.

Full backfill mix: payment 1,206,513 (54.49%, 3,319,203,322.41); payroll 636,587 (28.75%, 3,788,414,332.99); journal_entry 371,135 (16.76%, 1,289,761,669.23).

## payroll_component
Only on payroll rows; NULL otherwise. Assigned from `account_name`:
1. Salary and allowance accounts → `gross`: SALARIES PERMANENT, SALARIES TEMPORARY, SALARIES OVERTIME, INTERMITTENT SALARIES, ELECTION JUDGE SALARIES, SALARY DIFFERENTIALS & PREMIUM PAY, TRANSPORTATION ALLOWANCE, CELL PHONE ALLOWANCE, UNIFORMS & CLOTHING ALLOWANCE.
2. PERA, FICA - OASDI, FICA - HI, PAID FAMILY AND MEDICAL LEAVE → `employer_contribution`.
3. Otherwise look up `seeds/dq/payroll_account_component_map.csv` on source_system + account_name. A map value of `unknown` stays unknown.
4. Anything else → `unknown` (fails closed to masked).

DQ map (17 accounts): OPEB LIABILITY → employer_contribution; DEFERRED COMPENSATION → deduction; LONG-TERM DISABILITY, LIFE INSURANCE, HEALTH & WELFARE INSURANCE → benefit; HEALTH CARE SAVINGS PLAN and 10 others → unknown. HEALTH CARE SAVINGS PLAN stays unknown because the account does not say whether it is the employer or employee side.

| payroll_component | rows (round 5 onward) |
|---|---|
| gross | 167,642 |
| employer_contribution | 299,112 |
| benefit | 56,119 |
| deduction | 54,480 |
| unknown | 59,234 |
| total | 636,587 |

Allowed values: gross, deduction, benefit, garnishment, employer_contribution, net, other, unknown.

## Payee classification
`silver.int_payee_classification` is DQ's classifier. First match wins:
0. active override in `payee_privacy_override`
0b. source-redacted (`...(redacted`) → unknown
0c. placeholders `JOURNAL ENTRY`, `PAYROLL` → unknown here; gold shows literal `Payroll` on payroll rows as `aggregate`
1. `government_entity_list` or government keyword → government
2. `known_vendor_list` or organization suffix/keyword → organization
3. person-like pattern ("LAST, FIRST" unless an org suffix follows; "FIRST M LAST") → individual
4. `source_payee_class_map` (Ramsey `supplier_classification`), only if not person-like
5. `payee_lexicon` (org/government terms, including nonprofit phrases added Dec 14), only if not person-like
6. default → unknown (masked)

In `silver.transaction`, literal `Payroll` on payroll rows and literal `Employee` on non-payroll rows become `payee_type = aggregate`. The repeat-vendor rule was rejected by DQ. Seed sources: `dq/seed_sources.md`.

## Gold: gold.transaction_public
The API contract (`dbt/CONTRACT_NOTES.md`). Every `silver.transaction` row appears. Masking rules: [Privacy and Masking](<Privacy%20and%20Masking.md>).

| Column | Notes |
|---|---|
| `transaction_id` | text, = silver `record_id` |
| `government_unit_id`, `government_unit_name`, `government_unit_type` | text |
| `transaction_type` | see above |
| `payroll_component` | see above |
| `transaction_date`, `fiscal_year`, `fiscal_period` | date, integer, integer |
| `payee_name` | `Private individual` when masked; `Payroll` / `Employee` for placeholders |
| `payee_type` | organization, government, individual, unknown, aggregate |
| `is_masked` | boolean; canonical privacy flag (`payee_is_masked`, the deprecated alias, was removed in RC-03) |
| `payee_id`, `payee_alias_id` | NULL on masked rows |
| `payee_address` | NULL when masked, and on gross payroll and placeholder rows |
| `amount`, `currency` | numeric(14,2); `USD` |
| fund, department, account code and name, `ucoa_code` | always shown |
| `check_number`, `invoice_number` | kept on masked rows |
| `payment_method` | |
| `description` | NULL when masked, sensitive context, placeholder `Employee`, or payroll gross |
| `is_sensitive_context` | boolean |
| `source_channel`, `source_document_id`, `source_url` | provenance |
| `dq_flags` | from silver |

### Gold contract v1 (RC-03, Dec 28, 2026)
- `gold.transaction_public` has **33 columns**, in the order of the table above without `payee_is_masked`.
- `models/gold/_gold__models.yml` enforces the dbt contract (`contract: enforced: true`) and documents and types every column: text ids, `numeric(14,2)` signed amount, `date`, integer fiscal fields, booleans, `text[]` `dq_flags`.
- dbt's contract check compares type families only, so `assert_gold_transaction_public_contract_types` (error) checks the exact physical type and position of every column.
- `transaction_public.sql` sets `grants={'select': ['ml_grp_api_ro']}`. `gold_table` applies it to the new table after each swap, because RC-05 removed the schema-wide default SELECT on gold for the API role. `ml_api_ro` can read `gold.transaction_public` only.

`gold.payment_public` was removed on Dec 14, 2026 (lead decision); an on-run-end hook drops it without CASCADE if it reappears. The API never returns `payee_alias_id` or any hash.

## Tests
Latest platform build: 129 pass, 1 warn, 0 errors (`dbt/reports/gold_indexes_and_swap.md`). The warning is `warn_future_year_end_period_entries` (47 rows).

| Area | Tests |
|---|---|
| Load rule | `assert_silver_follows_fy_load_rule`; `warn_fy_load_incomplete` (warn) |
| Grain | `assert_transaction_source_row_unique`; `transaction_id` unique / not null |
| Completeness | `assert_gold_row_count_matches_silver`; `reconcile_silver_gold_by_source_document` (rows, amounts, NULL-amount counts); `assert_gold_keeps_amounts_and_dates` |
| Dates | `assert_future_dates_other_than_year_end` (fail); `warn_future_year_end_period_entries` (warn) |
| Masking contract | `assert_gold_masked_rows_follow_contract`, `assert_gold_unmasked_rows_are_org_or_government`, `assert_gold_source_redacted_masked`, `assert_gold_has_no_payee_hash` |
| Payroll and placeholders | `assert_gold_payroll_masking`, `assert_aggregate_payee_type_only_placeholder_payroll` |
| Sensitive context | `assert_gold_sensitive_context_description_null`, `assert_sensitive_context_masks_payee_macro` |
| Vendored DQ (`tests/dq/`) | masked label, non-org masked, no identifier on masked rows, placeholder ids constant, employee placeholder unmasked and description NULL, employer_contribution masked, payroll literal unmasked, payroll non-gross masked, named gross keeps payee_id, gross address/description NULL, payroll check-number linkage, five sensitive-context tests |
| Indexes | `assert_gold_transaction_public_indexes_present` (error) |

RC-03 adds `assert_gold_transaction_public_contract_types` (error): exact type and position of all 33 gold columns.

DQ tests now live in `dbt/tests/dq/` (RC-04), including `assert_sanity_schema_drift`, plus `dbt/tests/reconcile_ramsey_bronze_silver_gold.sql` (exact per-FY reconciliation from the selected bronze load to silver and gold). DQ's older tests in `dq/tests/` are not built.

## Indexes
Built on the `__dbt_tmp` table before the swap, with stable names:

| Index | Definition | Size |
|---|---|---|
| `gold_tp_keyset_idx` | ((transaction_date IS NULL), transaction_date DESC, transaction_id DESC) | 143 MB |
| `gold_tp_type_keyset_idx` | transaction_type + keyset order | 164 MB |
| `gold_tp_fy_keyset_idx` | fiscal_year + keyset order | 143 MB |
| `gold_tp_unit_keyset_idx` | government_unit_id + keyset order | 183 MB |
| `gold_tp_amount_idx` | amount | 48 MB |
| `gold_tp_payee_name_trgm_idx` | GIN (payee_name gin_trgm_ops), only if pg_trgm is installed | 50 MB |

Heap 886 MB; indexes 731 MB. The API's measured p95 latencies after indexes were 9 to 58 ms depending on the query (`api/SMOKE_RESULTS_2026-12-14.md`).

## Rebuild swap (gold_table)
`gold.transaction_public` uses the custom materialization `gold_table` (`macros/gold_table.sql`):
1. BEGIN; pre-hook disables parallel workers.
2. Create `__dbt_tmp`.
3. Build all API indexes on tmp under names ending `__new`.
4. `lock_timeout = 5s`; lock the live table, up to 3 tries. If all fail, the build errors with "gold swap failed" and the old table stays.
5. Rename the live table's indexes to `__old`, rename the live table to `__dbt_backup`, rename tmp into place, rename `__new` indexes to their stable names.
6. Apply the model's grants (`ml_grp_api_ro` SELECT) to the new table, still inside the transaction.
7. COMMIT, then drop the backup.

Readers therefore see either the old table with its indexes or the new table with its indexes. A reader loop on the test DB saw 0 of 230 checks with a missing index. Background: dbt's default swap used to drop `gold.payment_public` with the backup and could make API queries wait past their 15 s statement timeout (57014); the API now retries 57014 once and returns 503 `gold_rebuilding` with `Retry-After`. A stable-view swap over versioned tables was proposed but not built.

## Operating notes
- The platform container has 64 MB of `/dev/shm`. Models and seeds set `max_parallel_workers_per_gather = 0`; run `dbt build --threads 1`.
- Full builds took about 10 to 14 minutes on the box.
