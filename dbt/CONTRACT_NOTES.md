# gold.transaction_public contract vs API drafts (round 2, Dec 13 2026)

`models/gold/transaction_public.sql` is the contract for GET /v1/transactions.
`gold.payment_public` is now a **DEPRECATED** view (`select * from gold.transaction_public`) so ML API keeps working during the rename.

## Column-by-column

| API name (notes / OpenAPI) | dbt gold column | dbt type | Status |
|---|---|---|---|
| transaction_id | transaction_id | text | Differs: API assumed bigint. IDs stay text (lead). |
| government_unit_id | government_unit_id | text | Differs: API assumed bigint. IDs stay text. |
| government_unit_name / _type | same | text | Same |
| (new) | transaction_type | text: payment / payroll / journal_entry / transfer / refund / other | **Added** (Charles: include every transaction). accepted_values test. |
| (new) | payroll_component | text: gross / deduction / benefit / employer_contribution / net / unknown; NULL if not payroll | **Added** |
| transaction_date | transaction_date | date | Same |
| fiscal_year | fiscal_year | integer | Same |
| (new) | fiscal_period | integer | Added |
| payee_name | payee_name | text | Masked value `Private individual` |
| payee_type | payee_type | text | Same. Masked payroll rows show `unknown`. |
| is_masked | is_masked | boolean | Same |
| (API stub reads payee_is_masked) | payee_is_masked | boolean | **DEPRECATED** alias of is_masked. Drop once ML API switches to is_masked. |
| payee_id | payee_id | text, NULL when masked | No payee id of any kind on masked rows |
| (new) | payee_alias_id | text, NULL when masked | Added |
| (new) | payee_address | text, NULL when masked | Added; Ramsey has no address |
| amount | amount | numeric(14,2), nullable | Same |
| currency | currency | text | Same |
| fund / department / account code+name, ucoa_code | same | text | Same; always shown |
| check_number | check_number | text | **Now KEPT on masked rows** (Charles, Dec 13) |
| invoice_number | invoice_number | text | **Now KEPT on masked rows** (Charles, Dec 13) |
| payment_method | payment_method | text | Same |
| description | description | text, NULL when masked | Same |
| source_document_id | source_document_id | text | Differs: API assumed bigint |
| source_channel, source_url, dq_flags | same | | Same |

## Masking rules (current)
- Every silver.transaction row appears in gold. Masking never drops rows.
- Non-payroll: masked when payee_type is individual, unknown or NULL, or the payee is suppressed.
- Payroll (Charles): gross-pay rows show the employee name and amount, but only if the source names the employee.
  Deduction, benefit, employer_contribution, net and unknown components are masked.
  Ramsey payroll rows carry supplier `Payroll` and no employee name, so all 666 are masked.
- Masked rows: payee_name = `Private individual`; NULL description, payee_address, payee_id, payee_alias_id.
  check_number and invoice_number are kept.
- Always shown: date, amount, government unit, fund, department, account.
- The salted payee hash exists only in `silver.payee.payee_hash`.

## Tests
- `assert_gold_masked_rows_follow_contract`: masking applied; masked fields NULL; check/invoice kept.
- `assert_gold_payroll_masking`: non-gross payroll, and gross without a name, are masked.
- `assert_gold_unmasked_rows_are_org_or_government` (non-payroll).
- `assert_gold_has_no_payee_hash`.
- `reconcile_silver_gold_by_source_document`: per document, row count, sum(amount) with NULLs as 0, and NULL-amount count match.
- `assert_gold_row_count_matches_silver`, `assert_gold_payment_public_view_matches`.

## For ML API
1. Read `gold.transaction_public`; `gold.payment_public` is a deprecated view.
2. Add `transaction_type` and `payroll_component`.
3. Masked rows now carry check_number and invoice_number.
4. IDs are text. Switch from `payee_is_masked` to `is_masked`.
