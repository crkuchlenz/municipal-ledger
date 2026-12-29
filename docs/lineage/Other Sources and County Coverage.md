---
title: "Other Sources and County Coverage"
date: 2026-12-28
tags: [municipal-ledger, lineage, sources, counties, reference]
updated: 2026-12-14
source: /workspace/municipal-ledger/repo-snapshot/docs/research/county_access_matrix.csv; repo-snapshot/docs/research/county-financial-transactions-access.md; repo-snapshot/docs/platform.md; ingestion/research/olmsted.txt; /workspace/ml-gov-partnerships/tracker.json; dbt/models/staging/stg_county2__payments.sql
---

# Other Sources and County Coverage

Back to [Data Lineage Overview](<Data%20Lineage%20Overview.md>). Related: Counties, County Access Survey, First Milestone - API Demo.

Ramsey is the only transaction source loaded into bronze, silver and gold so far. The other pipelines build the reference layer that helps choose the next sources.

## Reference layer
| Pipeline | Source | Output | Role |
|---|---|---|---|
| `pipelines/mn_counties` | Scrapes county names and website URLs from the mn.gov county directory | `reference.counties` (dlt `merge`, primary key `county_key`) | `ml_reference_loader` (pipeline-scoped keys `MN_COUNTIES__DESTINATION__POSTGRES__CREDENTIALS__*`) |
| `pipelines/county_access_survey` | Reads `reference.counties` and probes each county website, plus GovQA / OpenGov / OpenFinance subdomains | `docs/research/county_access_matrix.csv`; optionally `reference.county_access_survey` (`--load-postgres`) | `ml_reference_loader` (`COUNTY_ACCESS_SURVEY__...`) |

- dbt declares `reference.counties` as a source for `ml_transform`, which can read reference.
- `county_access_survey/source.py` reads `reference.counties` with the shared dlt keys; a patch to use the scoped keys is a pending follow-up (`platform/patches/county_access_survey_source.patch`).
- `silver.government_unit` comes from the dbt seed `government_unit_seed.csv`, not from reference.

## County access matrix
`repo-snapshot/docs/research/county_access_matrix.csv`: 87 counties, all with `research_status = survey_2026-06-24` (automated).

| Tier | Meaning | Count | Counties |
|---|---|---|---|
| A | OpenGov / Open Finance | 6 | Nobles, Scott, Sherburne, Steele, Washington, Winona |
| B | Dashboard | 2 | Anoka, St. Louis |
| C | GovQA | 3 | Itasca, Ramsey, Stearns |
| D | Data practices policy | 12 | Aitkin, Blue Earth, Brown, Cook, Cottonwood, Dakota, Goodhue, Hubbard, Martin, Murray, Nicollet, Otter Tail |
| E | Warrant PDFs | 7 | Chippewa, Clearwater, McLeod, Pine, Rice, Wilkin, Yellow Medicine |
| F | None detected | 57 | e.g. Becker, Beltrami, Benton, Big Stone |

- `transaction_export_known`: 18 `partial`, 69 `unknown`. `mgdpa_required`: 81 `yes`, 6 `maybe`.
- Ramsey is tagged C by the automated survey although its open data portal publishes expenditures through an API. Treat tiers as leads to verify.
- Research brief (`repo-snapshot/docs/research/county-financial-transactions-access.md`, June 24, 2026): no statewide API for county transactions; channels are portals, MGDPA requests, board warrant/claims PDFs, and OSA aggregate reports.

## Counties and cities researched for county #2
| Jurisdiction | Finding | Evidence on the box |
|---|---|---|
| Olmsted County | **PDF only.** Yearly PDF "Major Recipients of Olmsted County Expenditures": recipients of expenditures totaling $2,000 or more during 2025, with vendor legal name and annual amount. The list excludes payments to individuals receiving human service aid and payroll-related payments. | `ingestion/research/olmsted_2025_exp_over_2000.pdf`, `olmsted.txt`; partnerships tracker |
| Scott County | **Budgets only.** OpenGov transparency portal found by the June survey; ML Ingestion found budget-level data only. | partnerships tracker (`ml-gov-partnerships/tracker.json`) |
| Anoka County | **Budgets only.** OpenGov transparency portal; ML Ingestion found budget-level data only; tracker says to check for vendor-level detail. | partnerships tracker |
| Hennepin County | **No vendor-level data found.** GovQA records-request portal; ACFR PDFs and an aggregated revenue/expenditure dashboard; developer portal that is not a financial checkbook API. | research brief; partnerships tracker |
| City of St. Paul | No vendor data found, per the task brief. | No research file found on the box |
| City of Minneapolis | No vendor data found, per the task brief. | No research file found on the box |

The Olmsted PDF is an annual total per recipient, not transaction-level detail, so it would not map one-to-one onto the transaction schema without more source data.

## County #2 status
- **Not picked yet.** The vault home page lists "Pick county #2 for the First Milestone - API Demo" as open.
- `dbt/models/staging/stg_county2__payments.sql` is a disabled placeholder (`enabled=false`) with the same output contract as `stg_ramsey__payments`, reading a placeholder source `bronze.county2_payments`. For PDF sources it notes that `source_row_ref` should be page + line number.
- `int_payments_unioned` lists only `stg_ramsey__payments` until county #2 is chosen and enabled.
- The PoC plan pairs Ramsey (portal county) with one CSV/PDF county picked from the matrix.
