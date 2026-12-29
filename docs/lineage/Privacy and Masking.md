---
title: "Privacy and Masking"
date: 2026-12-28
tags: [municipal-ledger, lineage, privacy, masking, governance]
updated: 2026-12-28
source: /workspace/municipal-ledger/dq/payee_privacy_rule.md; dq/mgdpa_privacy_checklist.md; dbt/CONTRACT_NOTES.md; dbt/models/gold/transaction_public.sql; dbt/reports/ramsey_round5_dq_rules.md
---

# Privacy and Masking

Previous: [Transformation](<Transformation.md>). Overview: [Data Lineage Overview](<Data%20Lineage%20Overview.md>). Related: Payee Privacy and Masking.

> Engineering screen, not legal advice. Classifications under the Minnesota Government Data Practices Act (Minn. Stat. ch. 13) need verification by a qualified attorney before anything is published.

Rules are owned by ML Data Quality & Governance (`dq/payee_privacy_rule.md`, `dq/mgdpa_privacy_checklist.md`) and implemented in `dbt/models/gold/transaction_public.sql`. The API applies a second masking layer on top of gold.

## Decided rules
1. **Completeness.** Every transaction from every account is kept, payroll and journal entries included. Masking hides identity fields only and never drops rows (Charles, Dec 13, 2026).
2. **Mask by default.** Private-individual payees are masked. A payee_type of individual, unknown or NULL, a missing classification row, or a suppressed payee fails closed to masked. Only confident organization and government payees are shown.
3. **Masked rows** show `payee_name = 'Private individual'` and keep `check_number` and `invoice_number` (Charles, Dec 13, 2026). `description`, `payee_address`, `payee_id` and `payee_alias_id` are NULL. No identifier of any kind is published for a masked payee.
4. **Salted hash in silver only.** `silver.payee.payee_hash` never appears in gold; `assert_gold_has_no_payee_hash` and DQ's `assert_gold_no_hash_columns` enforce it.
5. **Source-redacted labels** ("...(redacted") are always masked, even when tagged Government or Non-Profit.
6. **Payroll** (`transaction_type = 'payroll'`):
   - Gross-pay rows may show the employee name and gross pay (Minn. Stat. 13.43), only when the source names the employee. A gross row whose payee is blank, a placeholder or redacted is masked.
   - Deduction, benefit, garnishment, employer_contribution, net, other and unknown components keep their amounts with identity masked.
   - **Named gross rows** keep the employee name, gross amount and `payee_id` (our surrogate, never an SSN). `payee_alias_id`, `payee_address` and `description` are NULL. Ramsey has 0 named gross rows.
7. **Placeholders.** Literal `Payroll` (payroll rows) and literal `Employee` (non-payroll reimbursement rows) are `payee_type = aggregate`, unmasked, and keep their surrogate `payee_id` and `payee_alias_id`, which identify the single placeholder, not a person. `description` is NULL on `Employee` rows and on literal `Payroll` gross rows; address is NULL on both. `Employee` is exempt from the sensitive-alias rule.
8. **Sensitive context (hybrid grain).** A row is sensitive when its fund, department, account or description matches `sensitive_context_keywords`.
   - Row level: `description` is always NULL on sensitive rows, even when the payee is shown.
   - Alias level: a person-like or unknown alias that appears on any sensitive row is masked on all its rows.
   - Organizations and government payees stay named everywhere.
9. **Unmasked rows** (organizations, government, aggregates) carry surrogate `payee_id` and `payee_alias_id`.
10. **Overrides.** Unmasking always needs Charles's OK. A `mask` override can be applied and then reported. Removal requests: mask first, log, escalate to Charles.

Always shown: date, amount, government unit, fund, department, account.

## Statute basis (quoted in `dq/mgdpa_privacy_checklist.md`, checked on revisor.mn.gov Dec 13, 2026)
- **13.43 subd. 2(a)(1):** public personnel data includes "name; employee identification number, which must not be the employee's Social Security number; actual gross salary; ... the value and nature of employer paid fringe benefits; ..."
- **13.43 subd. 4:** "All other personnel data is private data on individuals ..."
- **13.43 subd. 5:** personnel data on undercover law enforcement officers are private.
- **13.46 subd. 2:** welfare data on individuals are private (basis for assistance keywords).
- **13.355 subd. 1:** Social Security numbers are private.

DQ notes that the statute does not name deductions or garnishments; treating them as private needs attorney confirmation.

## Current results (full Ramsey build)
- Masked share: **36.08%** of 2,214,235 rows (798,794). Before the Dec 14 changes it was 36.84% (815,760).
- Unknown payee_type: 34.76% (769,731).
- Payment rows: 35.45% masked (427,659 of 1,206,513).
- Source-redacted payees: 238,022 rows, all masked.
- Sensitive context: 355,251 rows are sensitive at row level (description nulled).
- `Employee`: 16,186 rows shown as aggregate; `Payroll`: 636,587 rows shown as aggregate.
- API smoke test: 0 privacy violations. The full-scan check covered 815,760 masked rows before the rule change; after the rebuild a SQL check and a 50-page spot check found 0.

## Pending decisions (Charles and attorney)
| Topic | Current behaviour | Status |
|---|---|---|
| Undercover law-enforcement names (13.43 subd. 5) | No special handling; gross-pay names would be shown if a source names employees | Pending Charles and attorney |
| Employer-paid fringe benefits being public (13.43 subd. 2(a)) | `employer_contribution` rows stay masked; `assert_gold_employer_contribution_masked` enforces it | Pending Charles |
| Check-number linkage on masked payroll rows (checklist C2) | Masked payroll rows keep `check_number`. In Ramsey, masked deduction rows share a check number with gross rows (29,782 of 54,480); benefit 26 of 56,119; employer_contribution 241,523 of 299,112; unknown 13,994 of 59,234. No exposure today because all gross rows are `Payroll`. `assert_gold_payroll_check_number_linkage` fails if a named gross row shares a check number with a masked non-gross payroll row. | Decide before a source with named payroll is published. DQ proposes nulling `check_number` on masked payroll rows by default; needs Charles's call since he chose to keep check numbers. |

Also flagged for attorney review in DQ's files: showing employee names on gross rows, treating garnishment lines as private, and confirming the surrogate `payee_id` cannot be tied to an SSN.

## Where data lives
| Layer | Raw payee names | Salted hash | Readers |
|---|---|---|---|
| bronze | yes | no | `ml_ingest`, `ml_transform` |
| silver | yes | yes | `ml_transform`; not `ml_api_ro` |
| gold | organization, government, placeholder names; named gross employees when present | never | `ml_api_ro` |

DQ check: `assert_api_role_has_no_silver_access`.

## RC-04 update (Dec 28, 2026, box-only staging)
- **Published table.** `gold.transaction_public` is the only public table. `gold.payment_public` is retired and removed.
  DQ tests are consolidated in `dbt/tests/dq/` against `gold.transaction_public` and `payroll_component`. The 27 legacy DQ
  tests that referenced `gold.payment_public` are retired.
- **Reconciliation.** `dbt/tests/reconcile_ramsey_bronze_silver_gold.sql` checks each fiscal year exactly (row count and signed
  numeric sum, zero tolerance) from the selected bronze load to `silver.transaction` to `gold.transaction_public`.
  Superseded and sample loads are excluded and listed by `dbt/analyses/audit_ramsey_excluded_bronze_loads.sql`.
- **Freshness.** `dbt/models/staging/_bronze__sources.yml` measures freshness from the `ingested_at` of the latest complete
  load: warn after 35 days, error after 45 days. It does not use the maximum transaction date. The source's last-updated
  metadata is not stored in bronze yet (RC-02); `warn_bronze_behind_source_metadata` warns until it is.
- **Named gross payroll.** `payee_alias_id` is NULL on named gross rows (lead confirmation relayed Dec 28, 2026).
- **C2 linkage.** `assert_gold_payroll_check_number_linkage` stays a hard failure on any violation.
- **Payee hash.** `pgcrypto` is deferred until the payee-hash decision lands (RC-03 alignment). Without a salt,
  `silver.payee.payee_hash` is NULL.

### Open masking decisions (held at current behaviour until Charles decides)
| Question | Current behaviour |
|---|---|
| Law-enforcement payroll names (Minn. Stat. 13.43 subd. 5) | No special handling |
| Employer-paid benefit rows (Minn. Stat. 13.43 subd. 2(a)) | `employer_contribution` stays masked |
| Null `check_number` on masked payroll rows once a source names employees | Masked payroll rows keep `check_number` |

Aggregate screening results: [Ramsey PII review](../dq/ramsey-pii-review.md). Legal readings need verification by a qualified attorney.

