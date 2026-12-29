---
title: "Ramsey County PII screening review (RC-04 draft)"
date: 2026-12-28
tags: [municipal-ledger, dq, privacy, ramsey]
---

# Ramsey County PII screening review (RC-04 draft)

Owner: ML Data Quality & Governance. Draft, Dec 28, 2026. Box-only staging; nothing published.
**Aggregate findings only.** This review contains no raw payee, employee or individual names, no addresses and no identifiers.

> Engineering screen, not legal advice. Classifications under the Minnesota Government Data Practices Act (Minn. Stat. ch. 13)
> need verification by a qualified attorney before anything is published.

## 1. Scope and sources
- Source: Ramsey County Socrata "Expenditures Data" (4htu-nawa), full backfill on the box test database, Dec 14, 2026.
- Published layer reviewed: `gold.transaction_public`, the only public table. `gold.payment_public` is retired.
- Figures below come from AE's recorded full-build reports (`dbt/reports/ramsey_round5_dq_rules.md`,
  `dbt/reports/ramsey_round6_payee_ids.md`), the RC-01 backlog baseline and `rc-01/contract-check.md`.
- **Not rerun for this draft.** AE's Postgres on port 5433 was not running on the box on Dec 28, 2026, so no live query was made.
  The staged tests must be run on the full build after RC-02 and RC-03 land.
- Not yet reviewed: Parquet export (RC-06) and Evidence.dev dashboard (RC-07) do not exist yet. Sample review of unmasked
  payment payees is still to do on the full build, inside the restricted database, without copying names into docs.

## 2. Volume and masked share
| Scope | Rows | Masked |
|---|---|---|
| All rows | 2,214,235 | 36.08% (798,794) |
| payment | 1,206,513 | 35.45% (427,659) |
| payroll | 636,587 | 0% shown as aggregate `Payroll` (see section 4) |
| journal_entry | 371,135 | not separately reported |

- Unknown `payee_type`: 34.76% (769,731) of all rows; 33.04% of payment rows. Unknown types fail closed to masked.
- Before the Dec 14 rule changes the masked share was 36.84% (815,760). 16,966 rows went from masked to shown; none went from shown to masked.

## 3. Breakdown by rule
| Rule | Rows | Result in gold |
|---|---|---|
| Source-redacted payee labels | 238,022 | all masked |
| Sensitive-context rows (row level) | 355,251 | description NULL |
| `Employee` placeholder (non-payroll) | 16,186 | shown as aggregate, unmasked, one constant id each; description and address NULL |
| `Employee` rows that are also sensitive-context | 12,800 | shown (placeholder exempt from the sensitive-alias rule) |
| `Payroll` placeholder (payroll) | 636,587 | shown as aggregate, unmasked, one constant id |
| Named gross payroll rows | 0 | none in Ramsey; all 167,642 gross rows are `Payroll` |
| Nonprofit lexicon/vendor additions (Dec 14) | 780 | now named (organization names) |
| Masked rows carrying any id | 0 | none |

## 4. Payroll components
| payroll_component | Rows |
|---|---|
| gross | 167,642 |
| employer_contribution | 299,112 |
| benefit | 56,119 |
| deduction | 54,480 |
| unknown | 59,234 |
| total payroll | 636,587 |

The round 5 account mapping covered 73.9% of the 226,989 rows that were unknown before it; 59,234 remain unknown and fail closed.
All Ramsey payroll rows carry the `Payroll` placeholder, so no employee is named.

## 5. Check-number linkage (C2)
Masked non-gross payroll rows that share a check number with a gross row:

| payroll_component | Sharing a check number with a gross row |
|---|---|
| deduction | 29,782 of 54,480 |
| benefit | 26 of 56,119 |
| employer_contribution | 241,523 of 299,112 |
| unknown | 13,994 of 59,234 |

No exposure today, because no gross row is named. The overlap becomes a linkage risk if a future source names employees on
gross rows. `assert_gold_payroll_check_number_linkage` fails on any such violation.

## 6. Completeness
Per-FY parity from the latest complete bronze load to silver to gold held exactly for FY2017 to FY2026: 2,214,235 rows in each
layer, with `fy_load_complete` true for every year (round 5 and round 6 reports). The new zero-tolerance test
`reconcile_ramsey_bronze_silver_gold` has been proven on synthetic data only so far.

## 7. Findings and follow-ups
1. Rerun all staged DQ tests and the reconciliation on the full build after RC-02 and RC-03.
2. Review samples of unmasked payment payees on the full build to look for individuals classified as organizations. Record counts only.
3. Review Parquet and dashboard outputs when RC-06 and RC-07 exist.
4. Provenance gaps: `silver.source_document.sha256` is always NULL; gold has no retrieval timestamp.
5. Ramsey staging maps `garnishment` and `other` to `unknown`; both stay masked (contract check item 2).
6. Small-count re-identification (unique amount + date + department) remains a review item.

## 8. Open decisions (held at current behaviour until Charles decides)
| # | Question | Current behaviour |
|---|---|---|
| 1 | Law-enforcement payroll names (Minn. Stat. 13.43 subd. 5) | No special handling |
| 2 | Employer-paid benefit rows (Minn. Stat. 13.43 subd. 2(a)) | `employer_contribution` stays masked |
| 3 | Null `check_number` on masked payroll rows once a source names employees | Masked payroll rows keep `check_number` |

RC-03 alignment: `pgcrypto` is deferred until the payee-hash decision lands.
