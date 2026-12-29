# Municipal Ledger dbt project (dbt-postgres), round 4, box only

Draft by ML Analytics Engineering, Dec 13 2026. Follows `../poc-plan.md`. Gold contract: `CONTRACT_NOTES.md`.
`profiles.yml.example` defaults to ml_transform @ 127.0.0.1:5433 (platform Postgres 16).

## Layout
```
macros/    generate_schema_name, helpers (incl. ml_silver_payee_hash),
           dq_payee_privacy.sql (vendored copy of dq/macros/payee_privacy.sql)
seeds/     government_unit_seed.csv
seeds/dq/  vendored copies of dq/seeds: government_entity_list, known_vendor_list, payee_privacy_override,
           sensitive_context_keywords, payee_lexicon, source_payee_class_map (see seeds/dq/README.md)
archive/round3_proposed_for_dq/  our round 2-3 proposals, superseded by DQ's approved seeds and macro
models/staging/  bronze sources (+ reference.counties), stg_ramsey__payments, stg_county2__payments (disabled),
                 int_payments_unioned, int_source_lines_deduped
models/silver/   government_unit, source_document, payee_alias, int_payee_classification (vendored DQ logic),
                 payee (+payee_hash), fund, department, account, transaction (all record types)
models/gold/     transaction_public (table). gold.payment_public was removed Dec 14 2026 (lead decision); clients use gold.transaction_public
tests/     grain, masking contract, payroll masking, aggregate payee_type, sensitive-context description,
           source-redacted masked, no hash in gold, silver<->gold reconciliation, future-date fail + year-end warn
tests/dq/  vendored DQ tests (sensitive context x5, payroll literal/non-gross, masked label, non-org masked),
           adapted names: payment_public -> transaction_public, pay_component -> payroll_component
```
No symlinks: DQ files are vendored copies. Re-copy from `dq/` when DQ changes them.

## Payee classification (DQ-approved, Dec 13 2026)
`silver.int_payee_classification` is DQ's classifier, with column mapping only (DQ `raw_name` = our `payee_raw`).
First match wins:
0 override; 0b source-redacted ("...(redacted") -> unknown; 0c placeholders Payroll / Journal Entry -> unknown;
1 government list/keywords; 2 known vendor list; 3 org suffix/keyword; 4 person-like pattern
("GBR, INC" is not person-like); 5 source supplier class map (guarded, Other/N/A -> unknown);
6 DQ lexicon (70 terms); 7 default unknown (masked).
The repeat-vendor rule was rejected by DQ and removed.

## Sensitive context (hybrid grain, DQ-approved)
- Row level: `is_sensitive_context`; gold nulls `description` on every such row (699).
- Alias level: `alias_in_sensitive_context` (alias appears on any sensitive row; 1,265 rows).
  Person-like/unknown such aliases are masked on ALL their rows. Org/government stay named everywhere.

## Payroll
- transaction_type comes from payment_method: Payroll -> payroll, Journal Entry -> journal_entry, else payment.
- payroll_component comes from account_name: salary and allowance accounts -> gross (230 rows);
  PERA, FICA, Paid Family and Medical Leave -> employer_contribution (436 rows).
- Ramsey payroll rows have supplier `Payroll`: payee_name `Payroll`, payee_type `aggregate`, is_masked = false.
  Employee-level payroll needs a separate source.

## 12/31 finding
All 47 rows dated 2026-12-31 are `Journal Entry`, fiscal period 12. Flagged `future_year_end_period_entry`,
warn test. Any other future date fails.

## Verified
Postgres 16.16 (container ml-ae-pg16, port 55416), Ramsey 5,000-row sample, round 4:
`dbt build` 119 nodes: 118 pass, 1 warn (the 47 year-end rows), 0 errors. `dbt parse` passes.
