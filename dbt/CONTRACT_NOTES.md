# gold.transaction_public contract (RC-03, Dec 28 2026)

`models/gold/transaction_public.sql` is the public contract for the local API (`GET /v1/transactions`) and the
RC-06 Parquet export. `gold.payment_public` was removed Dec 14 2026 (lead decision). The history below is kept
for reference; where it disagrees with this section, this section wins.

## Gold contract v1: 33 columns, enforced

`models/gold/_gold__models.yml` sets `contract: enforced: true` and declares every column with a `data_type`
and description. dbt checks names, column count and type families while building the `__dbt_tmp` table, before
the swap. dbt compares type families only (it accepted `numeric(12, 2)` for `numeric(14, 2)` and built the
column as `numeric(12, 2)`), so `tests/assert_gold_transaction_public_contract_types.sql` (error) also checks
the exact physical type, precision and scale included, and the position of all 33 columns.

| # | Column | Type | Notes |
|---|---|---|---|
| 1 | transaction_id | text | md5 surrogate; = silver.transaction.transaction_id; unique, not null |
| 2 | government_unit_id | text | not null |
| 3 | government_unit_name | text | not null |
| 4 | government_unit_type | text | |
| 5 | transaction_type | text | payment, payroll, journal_entry, transfer, refund, other; not null |
| 6 | payroll_component | text | payroll rows only: gross, deduction, benefit, garnishment, employer_contribution, net, other, unknown |
| 7 | transaction_date | date | |
| 8 | fiscal_year | integer | |
| 9 | fiscal_period | integer | |
| 10 | payee_name | text | `Private individual` when masked; `Payroll` / `Employee` placeholders; not null |
| 11 | payee_type | text | organization, government, individual, unknown, aggregate; not null |
| 12 | is_masked | boolean | canonical privacy flag; not null |
| 13 | payee_id | text | NULL on masked rows |
| 14 | payee_alias_id | text | NULL on masked rows and named gross payroll rows |
| 15 | payee_address | text | NULL when masked, on payroll gross rows and Payroll/Employee rows |
| 16 | amount | numeric(14,2) | signed, nullable |
| 17 | currency | text | USD; not null |
| 18 | fund_code | text | |
| 19 | fund_name | text | |
| 20 | department_code | text | |
| 21 | department_name | text | |
| 22 | account_code | text | |
| 23 | account_name | text | |
| 24 | ucoa_code | text | NULL until mapped |
| 25 | check_number | text | kept on masked rows |
| 26 | payment_method | text | |
| 27 | description | text | NULL when masked, sensitive context, Employee rows, payroll gross rows |
| 28 | is_sensitive_context | boolean | not null |
| 29 | invoice_number | text | kept on masked rows |
| 30 | source_channel | text | |
| 31 | source_document_id | text | not null |
| 32 | source_url | text | |
| 33 | dq_flags | text[] | |

Nullability: the contract declares no NOT NULL constraints. Columns marked "not null" keep their existing
`not_null` data tests, which run after the build.

## Removed: payee_is_masked

The deprecated alias `payee_is_masked` (a copy of `is_masked`) was removed in RC-03, before the first Parquet
export. `is_masked` is the only privacy flag. Gold went from 34 to 33 columns.

## Grants

RC-05 removed the schema-wide default SELECT on gold for `ml_grp_api_ro`. `transaction_public.sql` now sets
`grants={'select': ['ml_grp_api_ro']}`. The `gold_table` materialization calls
`apply_grants(target_relation, grant_config, ...)` on the new table after the swap, inside the same
transaction, so `ml_api_ro` (member of `ml_grp_api_ro`) keeps SELECT after every rebuild. Other gold tables
are not granted to `ml_grp_api_ro`.

## Unchanged in RC-03

- Six API indexes built on `__dbt_tmp` before the swap; `lock_timeout = '5s'`, 3 tries on 55P03.
- On-run-end `drop view if exists` for `gold.payment_public`, without CASCADE.
- Exactly one gold row per silver.transaction row; masking never drops rows.
- Masking behavior, including the three open decisions for Charles (law-enforcement names, employer-paid
  benefits, check_number on masked payroll rows). `pgcrypto` stays deferred; `silver.payee.payee_hash` is NULL
  when no salt is set.
- Ramsey staging still maps seed values `garnishment` and `other` to `unknown` (masked). No decision yet.

---

# gold.transaction_public contract vs API drafts (round 4, Dec 13 2026)

`models/gold/transaction_public.sql` is the contract for GET /v1/transactions.
`gold.payment_public` was **removed Dec 14 2026 by the lead's decision**. Clients use `gold.transaction_public`.

## Column-by-column

| API name (notes / OpenAPI) | dbt gold column | dbt type | Status |
|---|---|---|---|
| transaction_id | transaction_id | text | Differs: API assumed bigint. IDs stay text (lead). |
| government_unit_id | government_unit_id | text | Differs: API assumed bigint. IDs stay text. |
| government_unit_name / _type | same | text | Same |
| (new) | transaction_type | text: payment / payroll / journal_entry / transfer / refund / other | Added. accepted_values test. |
| (new) | payroll_component | text: gross / deduction / benefit / employer_contribution / net / unknown; NULL if not payroll | Added |
| transaction_date | transaction_date | date | Same |
| fiscal_year | fiscal_year | integer | Same |
| (new) | fiscal_period | integer | Added |
| payee_name | payee_name | text | Masked value `Private individual`. Placeholder payroll: `Payroll`. |
| payee_type | payee_type | text: organization / government / individual / unknown / **aggregate** | `aggregate` = placeholder payroll row (round 3). Masked employee-level payroll rows show `unknown`. |
| is_masked | is_masked | boolean | Same |
| (removed) | payee_is_masked | boolean | **REMOVED in RC-03** (was a deprecated alias of is_masked). |
| payee_id | payee_id | text, NULL when masked | No payee id of any kind on masked rows |
| (new) | payee_alias_id | text, NULL when masked | Added |
| (new) | payee_address | text, NULL when masked | Added; Ramsey has no address |
| amount | amount | numeric(14,2), nullable | Same |
| currency | currency | text | Same |
| fund / department / account code+name, ucoa_code | same | text | Same; always shown |
| check_number | check_number | text | KEPT on masked rows (Charles, Dec 13) |
| invoice_number | invoice_number | text | KEPT on masked rows (Charles, Dec 13) |
| payment_method | payment_method | text | Same |
| description | description | text | NULL when masked **or when is_sensitive_context** (round 3) |
| (new) | is_sensitive_context | boolean | **Added round 3.** Row's fund/department/account/description matches a DQ sensitive-context keyword. |
| source_document_id | source_document_id | text | Differs: API assumed bigint |
| source_channel, source_url, dq_flags | same | | Same |

## Masking rules (current)
- Every silver.transaction row appears in gold. Masking never drops rows.
- Non-payroll: masked when payee_type is individual, unknown or NULL, or the payee is suppressed.
- **Sensitive context (hybrid grain, DQ-approved Dec 13 2026):** sensitive context no longer masks by itself.
  - Row level: **description is ALWAYS NULL on is_sensitive_context rows**, even when the payee is shown.
  - Alias level: a person-like or unknown payee alias that appears on ANY sensitive row is masked on ALL its rows.
  - Organizational or government payees stay named everywhere.
- **Source-redacted labels** ("...(redacted") are always masked, even if tagged Government or Non-Profit.
- Payroll (Charles): gross-pay rows show the employee name and amount (MN Stat. 13.43), but only if the
  source names the employee. Deduction, benefit, garnishment, employer_contribution, net and unknown
  components are masked.
- **Placeholder payroll (round 3, lead):** payroll rows whose source payee is literally `Payroll` show
  payee_name `Payroll`, payee_type `aggregate`, is_masked = false, because no person is named.
  All 666 Ramsey payroll rows are of this kind. `aggregate` is never masked and is used only for these rows.
- Masked rows: payee_name = `Private individual`; NULL description, payee_address, payee_id, payee_alias_id.
  check_number and invoice_number are kept.
- Always shown: date, amount, government unit, fund, department, account.
- The salted payee hash exists only in `silver.payee.payee_hash`.

## Follow-up
- **Employee-level payroll:** real employee-level payroll (employee name + gross pay, approved by Charles
  under MN Stat. 13.43) needs a **separate source**. Ramsey's expenditures dataset only has the placeholder
  payee `Payroll`. When such a source arrives, named gross rows are unmasked with the employee name;
  other components stay masked. `payee_type = 'aggregate'` lets the API tell placeholder payroll rows
  from employee rows.
- DQ approved the sensitive-context change with edits (round 4); vendored from dq/.

## Tests
- `assert_gold_masked_rows_follow_contract`: masking applied; masked fields NULL; check/invoice kept.
- `assert_gold_payroll_masking`: named non-gross payroll is masked; placeholder rows show Payroll / aggregate / unmasked.
- `assert_aggregate_payee_type_only_placeholder_payroll`.
- `assert_gold_sensitive_context_description_null`, `assert_gold_source_redacted_masked`,
  `assert_sensitive_context_masks_payee_macro`.
- Vendored DQ tests in `tests/dq/`: 5 sensitive-context tests, `assert_gold_payroll_literal_unmasked`,
  `assert_gold_payroll_non_gross_masked`, `assert_gold_masked_label_consistent`, `assert_gold_masks_non_org_payees`.
- `assert_gold_unmasked_rows_are_org_or_government` (non-payroll).
- `assert_gold_has_no_payee_hash`.
- `reconcile_silver_gold_by_source_document`: per document, row count, sum(amount) with NULLs as 0, and NULL-amount count match.
- `assert_gold_row_count_matches_silver`. (`assert_gold_payment_public_view_matches` was removed with the view.)

## For ML API
1. Read `gold.transaction_public`. `gold.payment_public` no longer exists (removed Dec 14 2026, lead decision).
2. Add `transaction_type`, `payroll_component`, `is_sensitive_context`.
3. `payee_type = 'aggregate'` marks placeholder payroll rows (payee_name `Payroll`, not masked).
4. description can be NULL on unmasked rows when is_sensitive_context is true.
5. Masked rows carry check_number and invoice_number.
6. IDs are text. Read `is_masked`; `payee_is_masked` was removed in RC-03.

## Payee ID rule (decided by ML Data lead, Dec 13 2026, 10:13 PM CT)
- Unmasked rows (`is_masked = false`) carry the normal surrogate `payee_id` and `payee_alias_id`.
- The literal 'Payroll' placeholder (`payee_type = 'aggregate'`) is an aggregate, not a person, so it is unmasked and keeps its surrogate ids.
- Masked rows, including non-gross payroll lines (deduction, benefit, employer_contribution, net), have every payee id NULL (`payee_id`, `payee_alias_id`), plus NULL `description` and `payee_address`.
- The salted `payee_hash` exists only in `silver.payee` and never in gold.
- ML API and DQ tests should follow this rule.

## Silver load rule (ML Ingestion README, "Load strategy"; implemented Dec 14 2026)
- Bronze is append-only. For each (government unit, source document, fiscal_year), silver keeps ONLY the rows of that FY's
  latest load with is_complete_fy_load = true (latest by ingested_at, then _dlt_load_id). Sample loads are ignored.
  Rows the source deleted drop out because they are absent from the newer load.
- Fallback: if an FY has no complete load, silver keeps the latest row per primary_key for that FY and sets fy_load_complete = false.
  Otherwise fy_load_complete = true.
- silver.transaction.fy_load_complete (boolean). DQ-facing warn test: warn_fy_load_incomplete. Check: assert_silver_follows_fy_load_rule.
- Implemented in silver.int_fy_load_selected (table). payee_alias and sensitive-context classification read the same kept rows.
- fy_load_complete is silver only; not exposed in gold.
- Full backfill (FY2017-FY2026): exact row and amount parity bronze -> silver -> gold; see reports/ramsey_full_backfill_round4.md.
- Scale: run with --threads 1 on the platform container (64 MB /dev/shm); model pre-hooks disable parallel query workers.

## Round 5: DQ rule calls (lead, Dec 14 2026)
- **'Employee' placeholder** (exact match after trim, any case, non-payroll rows only): payee_name 'Employee',
  payee_type 'aggregate', is_masked = false. Exempt from the sensitive-alias rule. 16,186 rows.
  Id rule superseded Dec 14 2026; see Round 6 below.
- **Gross payroll without an employee name:** gross rows whose payee is blank, a placeholder ('Journal Entry') or
  source-redacted are masked. Literal 'Payroll' stays payee_name 'Payroll', payee_type 'aggregate', is_masked = false.
- **payroll_component:** DQ seed payroll_account_component_map is joined on source_system + account_name for payroll
  accounts not already mapped. Map value 'unknown' stays unknown and masked. employer_contribution stays masked.
- payee_type 'aggregate' now covers both placeholders: literal 'Payroll' (payroll) and 'Employee' (non-payroll).

## Round 6: payee id alignment (decided by ML Data lead, Dec 14 2026)
Replaces the open decisions from round 5 about ids on 'Employee' rows and on named gross payroll rows.

1. **'Employee' placeholder rows** keep their surrogate `payee_id` and `payee_alias_id`, the same as literal 'Payroll'.
   They stay unmasked, payee_name 'Employee', payee_type 'aggregate'. `payee_address` and `description` are NULL.
   The ids identify the single placeholder, not a person, and must be constant per government unit
   (DQ test assert_gold_placeholder_ids_constant).
2. **Named gross payroll rows** (gross rows where the source names the employee): show the employee name and gross
   amount and keep `payee_id` (our surrogate; never an SSN; Minn. Stat. 13.43 subd. 2(a)(1)).
   `payee_alias_id`, `payee_address` and `description` are NULL. This matches DQ's realigned gold and
   payee_privacy_rule.md; the lead's wording only said to keep payee_id.
3. Literal 'Payroll' gross rows keep both ids (they are the aggregate placeholder), but address and description are NULL.
4. Masked rows are unchanged: no payee_id, no payee_alias_id, NULL address and description; check and invoice numbers kept.

Vendored from DQ (real copies, adapted names transaction_public / payroll_component): gold logic from
dq/models/gold/payment_public.sql merged into models/gold/transaction_public.sql; tests
assert_gold_masked_rows_have_no_identifier, assert_gold_employee_placeholder_unmasked,
assert_gold_placeholder_ids_constant, assert_gold_named_gross_keeps_payee_id,
assert_gold_gross_address_description_null, assert_gold_payroll_check_number_linkage (in tests/dq/).
Reference copies of DQ payment_public.sql, schema.yml, payee_privacy_rule.md and mgdpa_privacy_checklist.md
are in vendored_dq/ (not built).
payroll_component accepted values: gross, deduction, benefit, garnishment, employer_contribution, net, other, unknown.

## API indexes and rebuild swap (Dec 14 2026, requested by ML Data lead)
- gold.transaction_public has post-hook indexes with stable names: gold_tp_keyset_idx, gold_tp_type_keyset_idx, gold_tp_fy_keyset_idx,
  gold_tp_unit_keyset_idx, gold_tp_amount_idx. Each keyset index ends with ((transaction_date IS NULL), transaction_date DESC, transaction_id DESC).
- gold_tp_payee_name_trgm_idx (GIN gin_trgm_ops) is created only when pg_trgm is installed. Platform owns the extension. Skipped as of Dec 14 2026.
- Public columns are unchanged.
- Known issue (resolved Dec 14 2026 by removing gold.payment_public; see below): the dbt table swap drops gold.transaction_public__dbt_backup with CASCADE after commit, which drops the dependent view gold.payment_public
  until dbt rebuilds it. The API reads only gold.transaction_public. A session holding an open transaction that read gold can make the swap wait,
  and queued API queries can hit the 15 s statement timeout (57014).
- Proposed fix (not implemented, needs lead approval): stable gold view over versioned tables, swapped with CREATE OR REPLACE VIEW.
- Details: reports/gold_indexes_and_swap.md.

## Scratch DB restore, payment_public removal, fail-fast swap, trigram index (Dec 14 2026)
- `gold.payment_public` removed Dec 14 2026 by the lead's decision: model, its tests and doc references. Clients use `gold.transaction_public`.
  An on-run-end hook drops the leftover view with `drop view if exists` (no CASCADE) if it still exists.
- gold.transaction_public uses custom materialization `gold_table` (macros/gold_table.sql). Before the renames it sets
  `lock_timeout = '5s'` and tries up to 3 times to lock the existing table. If all 3 fail with 55P03, the build fails with a clear
  "gold swap failed" error and the old table stays in place.
- Trigram index gold_tp_payee_name_trgm_idx is created when pg_trgm exists, with gin_trgm_ops qualified by the schema pg_trgm is installed in
  (platform: extensions).
- Fix: stable index names on the backup table made `create index if not exists` skip on rebuilds. The post-hook now drops same-named indexes
  that belong to another relation (the backup) before creating them.
- Scratch DB ml-ae-pg16 bronze sample has no is_complete_fy_load column. Staging and assert_silver_follows_fy_load_rule treat a missing column as false.
  The assert no longer compares fallback FYs (no complete load) against a complete-load row count.

## Gold indexes built before the swap (Dec 14 2026, lead follow-up)
- The gold_table materialization builds all six API indexes on gold.transaction_public__dbt_tmp before the swap, under names ending in __new.
- Inside the locked swap (lock_timeout 5s, 3 tries), the old indexes are renamed to __old, the tables are swapped, and the __new indexes get their stable names. Then COMMIT.
- Index post-hooks were removed from models/gold/transaction_public.sql.
- Test: assert_gold_transaction_public_indexes_present (error) checks the six index names on gold.transaction_public; the trigram index is required only when pg_trgm is installed.
- Details: reports/gold_indexes_and_swap.md.
