# API design notes: GET /v1/transactions (updated Dec 13 2026, ~10:08 PM CT)

## Contract and gold name
`dbt/models/gold/transaction_public.sql` is the column contract. `dbt/CONTRACT_NOTES.md` round 3
(file time 22:04:37 CT) includes the `aggregate` rebuild.

The API reads **only** `gold.transaction_public`. The fallback to `gold.payment_public` was dropped
(architect, ~22:03 CT: nothing has consumed v1 yet), and the old-name fixture variant was removed.

| Item | API |
|---|---|
| ids | strings |
| mask flag | reads `is_masked`; the deprecated `payee_is_masked` alias is not read |
| transaction_type | returned; repeatable filter (payment, payroll, journal_entry, transfer, refund, other; else 422) |
| payroll_component | returned; also used by the second payroll check |
| payee_type | passed through, including `aggregate` and `organization` on a masked suppressed organization |
| is_sensitive_context | returned (null if gold lacks the column) |
| payee_alias_id, payee_public_id, payee_hash | never selected or returned |
| amount | nullable |

## Masking rules: live
A row is masked if `is_masked` is true or null, or `payee_name` is null or `Private individual`.
- Non-payroll rows are also masked if `payee_type` is `individual`, `unknown` or null.
- **(a)** Masked rows return `check_number` and `invoice_number`. `description`, `payee_address` and all ids stay null.
- **(b)** Payroll: named gross-pay rows show the employee. Gold's `is_masked` decides, and the `payee_type` check is not applied to payroll rows.
- **Placeholder payroll (round 3, landed):** payroll rows whose source payee is literally `Payroll` are shown
  unmasked with `payee_name = 'Payroll'` and `payee_type = 'aggregate'`. This covers all 666 Ramsey payroll rows.
- **Second payroll check (architect):** mask any payroll row whose `payroll_component` is not `gross`
  (null included), unless `payee_type = 'aggregate'`. `is_masked` true still always masks, aggregate rows included.
  If gold has no `payroll_component` column, every payroll row counts as non-gross.
- **Sensitive context (round 3, pending DQ sign-off):** `description` is always null when
  `is_sensitive_context` is true, even on unmasked rows. The API enforces this as a second layer.

Policy constants in `app/main.py`: `MASKED_RETURN_CHECK_AND_INVOICE = True`,
`PAYROLL_MASKED_BY_DEFAULT = False`, `PAYROLL_SKIP_PAYEE_TYPE_CHECK = True`,
`PAYROLL_MASK_NON_GROSS_COMPONENT = True`, `SENSITIVE_CONTEXT_NULLS_DESCRIPTION = True`.

## Pending
- DQ sign-off on the narrowed sensitive-context rule (gold side).
- DQ's salted `payee_public_id`: not returned.
- `fiscal_period` is in gold but not returned (not requested).

## Index-aware queries (Dec 14 2026, ~7:30 AM CT)
Gold has keyset indexes `((transaction_date IS NULL), transaction_date DESC, transaction_id DESC)`, plus
`transaction_type`, `fiscal_year` and `government_unit_id` versions (see `dbt/reports/gold_indexes_and_swap.md`).
- A single-value `fiscal_year` or `transaction_type` filter uses scalar `col = $n`. `= ANY` skipped those indexes.
- A multi-value `transaction_type` or `fiscal_year` filter (when the other is not multi-valued) becomes a
  UNION ALL of one keyset query per value, each with `LIMIT n+1`, then an outer ORDER BY and `LIMIT n+1`.
- Fallback when both are multi-valued: split on `transaction_type` (at most 6 values) and apply
  `fiscal_year = ANY(...)` inside each branch.
- Cursor: the suggested row comparison `((transaction_date IS NULL), transaction_date, transaction_id) < (false, d, id)`
  uses the index, but it drops every undated row, because `(true, NULL, id) < (false, d, id)` is false.
  Ramsey has no undated rows today, but the API supports them. Instead, a dated cursor runs two branches:
  `(transaction_date IS NULL) = false AND (transaction_date, transaction_id) < (d, id)`, then the whole undated group
  `(transaction_date IS NULL) = true`. An undated cursor runs only the undated group with `transaction_id < id`.
  Each branch is an index scan. The outer sort only merges at most a few hundred branch rows.
- SQLSTATE 57014 (statement timeout, e.g. queued behind a gold swap lock) is retried once, then returns
  503 `gold_rebuilding` with `Retry-After: 30`.

## Planner setting for fiscal_year (08:05 CT)
Even with scalar `fiscal_year = $n`, the default `random_page_cost = 4` made the planner scan `gold_tp_keyset_idx` and filter on fiscal_year (about 230 ms for FY2024, about 1 s for FY2017). The pool now connects with `-c random_page_cost=1.1`, and the planner uses `gold_tp_fy_keyset_idx` (under 1 ms). If Platform sets random_page_cost for ml_api_ro instead, the app option can be removed.
