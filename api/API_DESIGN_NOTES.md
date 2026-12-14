# API design notes: GET /v1/transactions (updated Dec 13 2026, ~9:55 PM CT)

## Contract
`dbt/models/gold/payment_public.sql` (ML Analytics Engineering) is the column contract, per ML Data.
Differences are listed in `dbt/CONTRACT_NOTES.md`. The API now follows it:

| Item | API |
|---|---|
| transaction_id, government_unit_id, payee_id, source_document_id | strings (cursor carries transaction_id as text) |
| mask flag | reads `is_masked`; the temporary `payee_is_masked` alias is not read |
| masked label | `Private individual` |
| fiscal_year, payee_type, ucoa_code, source_channel, source_url | returned |
| invoice_number, payee_address | returned; null on masked rows |
| payee_alias_id | never returned (no linkage key) |
| amount | nullable |

## Null amounts (decision)
- Returned normally when no amount filter is given, with `amount: null`.
- `amount_min` / `amount_max` exclude rows with a null amount (SQL comparisons with NULL are not true).
- Ordering and the cursor use only `(transaction_date, transaction_id)`, so null amounts do not affect paging.

## Masking rules (API second layer)
Masked if `is_masked` is true or null, `payee_name` is null or `Private individual`, or `payee_type` is
`individual`, `unknown` or null. Masked rows: label `Private individual`; null `payee_id`, `description`,
`check_number`, `invoice_number`, `payee_address`. Payee filter skips masked rows.

## Contract vs masking rules: conflicts / open points
1. CONTRACT_NOTES says `payee_type` stays visible on masked rows as `individual` or `unknown`, but a
   suppressed organization keeps `payee_type = organization` while masked. The API passes gold's value through.
2. DQ proposes a salted `payee_public_id` visible on masked rows. The lead says no payee ids on masked rows.
   The API never returns it. Lead/DQ to decide.
3. Payroll and journal entries are being split out of gold; the API does not model them.
