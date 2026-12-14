# Municipal Ledger dbt project (dbt-postgres), round 2, box only

Draft by ML Analytics Engineering, Dec 13 2026. Follows `../poc-plan.md`. Gold contract: `CONTRACT_NOTES.md`.
`profiles.yml.example` defaults to ml_transform @ 127.0.0.1:5433 (platform Postgres 16).

## Layout
```
macros/    generate_schema_name, helpers (incl. ml_silver_payee_hash), dq_payee_privacy.sql -> symlink to dq/macros
seeds/     government_unit_seed.csv
seeds/dq/  symlinks to dq/seeds (government_entity_list, known_vendor_list, payee_privacy_override, sensitive_context_keywords)
seeds/proposed_for_dq/  proposed_payee_lexicon.csv, proposed_source_payee_class_map.csv (NOT DQ-approved)
models/staging/  bronze sources (+ reference.counties), stg_ramsey__payments, stg_county2__payments (disabled),
                 int_payments_unioned, int_source_lines_deduped
models/silver/   government_unit, source_document, payee_alias, int_payee_classification, payee (+payee_hash),
                 fund, department, account, transaction (all record types)
models/gold/     transaction_public (table), payment_public (deprecated view)
tests/     grain, masking contract, payroll masking, no hash in gold, silver<->gold reconciliation,
           future-date fail + year-end warn
```

## Payee classification
`silver.int_payee_classification` runs DQ's rules in DQ's order, using DQ's seeds and normalize macro.
The lead's additions only apply where DQ leaves an alias unknown, so they never undo a DQ privacy decision
(override, sensitive context, individual pattern):
1. source-redacted names and the placeholders Payroll / Journal Entry stay unknown;
2. Ramsey `supplier_classification` map (Government, Non-Profit, *Business Enterprise);
3. proposed org/government lexicon, including card-descriptor prefixes (Amazon, Menards, ...);
4. repeat vendor: >= 3 rows across >= 2 departments, not person-like.
Later step, not built: match against MN Secretary of State business entities.

## transaction_type / payroll_component (Ramsey)
- transaction_type comes from payment_method: Payroll -> payroll, Journal Entry -> journal_entry, else payment.
  Ramsey has no refund/transfer flag.
- payroll_component comes from account_name: salary and allowance accounts -> gross (230 rows);
  PERA, FICA, Paid Family and Medical Leave -> employer_contribution (436 rows).
- Ramsey payroll rows have supplier `Payroll`, so there are no employee names.

## 12/31 finding
All 47 rows dated 2026-12-31 are `Journal Entry`, fiscal period 12 (all other rows are period 11).
45 share journal number 0001855399 and post to Administrative Overhead. They were posted Oct 30 / Nov 19.
That fits period-12 year-end journal entries, but nothing labels them "accrual".
They are flagged `future_year_end_period_entry` and covered by a warn test. Any other future date fails.

## Verified
Postgres 16.16 (postgres:16-alpine container on the box, port 55416), Ramsey 5,000-row sample:
`dbt build` 102 nodes: 101 pass, 1 warn (the 47 year-end rows), 0 errors.
`dbt parse` passes. Negative checks confirmed the masking and reconciliation tests fail on leaked or deleted rows.

## Open questions
1. DQ to approve or edit `seeds/proposed_for_dq/*`.
2. DQ sensitive-context keyword CLIENT matches account names; it masks some vendors (e.g. PCE HOLDINGS LLC).
3. Payroll gross rows: should the placeholder `Payroll` be shown instead of `Private individual`? It names no employee.
4. Symlinks to dq/ won't survive a plain copy into the repo; copy the files or make dq/ a dbt package.
