---
title: "Source - Ramsey County Expenditures"
date: 2026-12-28
tags: [municipal-ledger, lineage, source, ramsey]
updated: 2026-12-28
source: ingestion/README.md; ingestion/research/ramsey_backfill_reconcile.md; dbt/reports/ramsey_full_backfill_round4.md
---

# Source: Ramsey County Expenditures

Back to [Data Lineage Overview](<Data%20Lineage%20Overview.md>). Next: [Extraction](<Extraction.md>).

## Dataset
| Item | Value |
|---|---|
| Name | "Expenditures Data", Ramsey County open data portal (Socrata) |
| Dataset id | `4htu-nawa` (stored as `source_document_id` on every bronze row) |
| Page | https://data.ramseycountymn.gov/County-Administration/Expenditures-Data/4htu-nawa |
| API | Socrata SODA v2, `https://data.ramseycountymn.gov/resource/4htu-nawa.json` (also `.csv`). No key needed. |
| History | "January 2017 - present"; payment dates 2017-01-01 to 2026-12-31; FY2017 to FY2026 |
| Rows | 2,214,235 (dataset total, confirmed by the Dec 14 backfill reconcile) |
| Cadence | "Monthly" (Finance). Data last updated 2026-12-09, about 10:57 PM CT (checked Dec 13). |
| License | Public Domain (dataset metadata) |
| Fiscal year | Ramsey's fiscal year equals the calendar year |

The table covers all expenditure transactions, not only vendor payments: payments, payroll, journal entries and procurement-card lines.

## Fields
All 41 source columns land in bronze as text, exactly as the API returns them:

`payment_date, fiscal_year, fiscal_period, business_unit, transaction_number, transaction_line, budget_reference, category, fund_code, fund_type, fund_name, service_team, department_code, department_name, division_name, unit_name, program_code, program_name, project_id, project_grant_name, account_code, account_name, supplier_id, supplier_name, invoice_id, description, amount, entry_type, payment_id, payment_method, payment_number, payment_status, procurement_eligible, cert_supplier, cert_classification, cert_description, woman_owned, minority_owned, ethnicity, primary_key, supplier_classification`

Fields that matter downstream:

| Source column | Use in silver / gold |
|---|---|
| `primary_key` | `source_row_ref`, e.g. `RC-0001855399-2026-12-31-0-103`; part of `transaction_id` |
| `supplier_name` | payee (`payee_raw`) |
| `supplier_id`, `supplier_classification` | payee source id and class (class map in classification) |
| `payment_method` | drives `transaction_type`: `Payroll`, `Journal Entry`, otherwise payment |
| `account_name` | drives `payroll_component` on payroll rows |
| `payment_number` | `check_number` in gold |
| `invoice_id` | `invoice_number` in gold; empty in every row |
| `entry_type` | empty in every row |
| `payment_date`, `fiscal_year`, `fiscal_period` | dates and periods |
| fund, department, account code and name | always published |

Ramsey publishes no payee address, so `payee_address` is NULL for Ramsey.

## Volume per fiscal year
From the Dec 14, 2026 04:35 CT reconcile of Postgres bronze against the API (`ingestion/research/ramsey_backfill_reconcile.md`). All 10 FYs match on count and sum.

| FY | Rows | Sum of amount |
|---|---|---|
| 2017 | 205,951 | 657,210,034.89 |
| 2018 | 216,646 | 683,800,173.25 |
| 2019 | 225,009 | 743,049,305.85 |
| 2020 | 224,135 | 841,312,737.05 |
| 2021 | 216,676 | 834,217,493.39 |
| 2022 | 239,096 | 836,993,669.87 |
| 2023 | 223,493 | 858,280,924.99 |
| 2024 | 225,395 | 971,266,923.05 |
| 2025 | 233,340 | 1,009,136,978.52 |
| 2026 | 204,494 | 962,111,083.77 |
| **Total** | **2,214,235** | |

FY2026 is the current fiscal year and still accumulating.

## Known quirks
- **Source-redacted payees:** 238,022 rows carry a payee label ending in "(redacted)", e.g. "<account description> (redacted)". Always masked. Some redacted labels are tagged Government or Non-Profit in `supplier_classification`, so the class map is guarded against them.
- **"Payroll":** every payroll row (636,587) has `supplier_name` = `Payroll`. No employee is named. Shown as `Payroll`, `payee_type = aggregate`, unmasked.
- **"Employee":** 16,186 reimbursement rows have `supplier_name` = `Employee` (payment method Reimbursement). Shown as `Employee`, `aggregate`, unmasked, description NULL.
- **12/31 period-end rows:** 47 rows are dated 2026-12-31, a future date at build time. All are journal entries in fiscal period 12. They are flagged `future_year_end_period_entry` and raise a warn test; any other future date fails.
- **Negative amounts:** 120,967 rows. Ramsey has no refund or transfer flag, so negatives stay `payment` and are flagged `negative_amount`.
- **Empty columns:** `invoice_id` and `entry_type` are empty in every row, so `invoice_number` is always NULL for Ramsey.
- **SODA omits null fields** from JSON rows. The pipeline fills every missing source column with NULL so all 41 columns exist.
- **Late-dated and future rows** made a `payment_date` incremental cursor unreliable. It was removed in favour of whole-FY reloads (Ramsey Load Strategy).
- Clean data otherwise: 0 unparseable amounts, 0 unparseable dates, 0 NULL payee, fiscal_year, fund, department or account; no row's date year differs from its `fiscal_year`.

## Access and robots.txt
- The site's robots.txt has `Crawl-delay: 1` and a literal `Disallow: /` for `User-agent: *` (looks like a Socrata default).
- Lead decision (Dec 13, 2026): the `/resource/` API is meant for programs and is treated as allowed. The `Disallow: /` is read as covering crawling of the site's HTML pages, which the pipeline never fetches. The pipeline calls only the API.
- An earlier box research note called this an open question; `ingestion/README.md` records the lead decision above.
- Politeness: pages of 1,000 rows, 1.5 s between pages, User-Agent `MunicipalLedger-PoC (+https://municipalledger.org)`.
- Optional Socrata app token from env `RAMSEY_SOCRATA_APP_TOKEN`, sent as `X-App-Token` when set.

## Landing in bronze
- Loader: `ingestion/pipelines/ramsey_payments.py`, documented in `ingestion/README.md`; details on [Extraction](<Extraction.md>).
- Target: `bronze.ramsey_expenditures` in Postgres 16 (default destination per ADR 0001), written by dlt as `ml_ingest`. DuckDB is kept only for local development (`--destination duckdb`).
- Every bronze row carries `source_document_id` = `4htu-nawa`, `ingested_at`, `is_complete_fy_load`, `_dlt_load_id` and `_dlt_id`. `is_complete_fy_load` is true only for a whole-FY load whose extract finished.
