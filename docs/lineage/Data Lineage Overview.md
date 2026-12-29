---
title: "Data Lineage Overview"
date: 2026-12-28
tags: [municipal-ledger, lineage, pipelines, index]
updated: 2026-12-14
source: /workspace/municipal-ledger/{ingestion,dbt,dq,api,platform}
---

# Data Lineage Overview

Where Municipal Ledger's transaction data comes from, how it is extracted, and how it is transformed before the API serves it. The only transaction source loaded so far is Ramsey County's open-data expenditures dataset. Everything below runs on the shared box's Postgres 16 test database; nothing has been applied to Charles's machine or published.

## Pages
- [Source - Ramsey County Expenditures](<Source%20-%20Ramsey%20County%20Expenditures.md>): dataset, fields, volume per fiscal year, cadence, license, quirks, robots.txt
- [Extraction](<Extraction.md>): dlt pipeline, fiscal-year reload strategy, reconciliation, run commands, failure handling
- [Transformation](<Transformation.md>): silver and gold dbt models, load rule, classification, payroll components, gold contract, tests, indexes, swap
- [Privacy and Masking](<Privacy%20and%20Masking.md>): masking rules with statute basis, and decisions still open
- [Other Sources and County Coverage](<Other%20Sources%20and%20County%20Coverage.md>): reference layer, county access survey, counties researched, county #2 status

Related notes in Charles's separate Obsidian vault: Architecture, Database Roles and Schemas, Pipelines Overview, Ramsey County Ingestion, Silver and Gold (dbt), Payee Privacy and Masking, API Demo, County Access Survey, Counties.

## End-to-end flow

```mermaid
flowchart LR
    SRC["Ramsey County open data<br/>Socrata 4htu-nawa<br/>/resource/4htu-nawa.json"]
    DLT["dlt pipeline ramsey_bronze<br/>pipelines/ramsey_payments.py<br/>role ml_ingest"]
    BR[("bronze.ramsey_expenditures<br/>append-only, all text<br/>_dlt_load_id, is_complete_fy_load")]
    STG["staging (views in silver)<br/>stg_ramsey__payments<br/>int_payments_unioned<br/>int_fy_load_selected<br/>int_source_lines_deduped"]
    SIL[("silver<br/>transaction + dimensions<br/>payee classification<br/>raw names, payee_hash")]
    GOLD[("gold.transaction_public<br/>masked, API contract<br/>6 API indexes")]
    API["FastAPI<br/>GET /v1/transactions<br/>role ml_api_ro"]
    REF[("reference<br/>counties, county_access_survey<br/>role ml_reference_loader")]
    SEEDS["dbt seeds<br/>government_unit_seed<br/>DQ classification lists"]

    SRC -->|"SODA API, pages of 1,000"| DLT
    DLT -->|"append per FY load"| BR
    BR --> STG --> SIL
    SEEDS --> SIL
    SIL -->|"masking, all rows kept"| GOLD
    GOLD -->|"read only"| API
    REF -.->|"lookup, readable by ml_transform"| SIL
```

| Step | Input | Output | Tool / owner |
|---|---|---|---|
| Extract and load | Socrata SODA v2 API | `bronze.ramsey_expenditures` | dlt, ML Ingestion. See [Extraction](<Extraction.md>) |
| Stage and select loads | bronze | `silver.int_fy_load_selected` (latest complete load per FY) | dbt, ML Analytics Engineering |
| Canonical model | selected loads + DQ seeds | `silver.transaction` and dimensions | dbt + DQ rules. See [Transformation](<Transformation.md>) |
| Mask and publish | silver | `gold.transaction_public` | dbt, rules from ML Data Quality & Governance. See [Privacy and Masking](<Privacy%20and%20Masking.md>) |
| Serve | gold | `GET /v1/transactions` | FastAPI, ML API |

## Current state (full Ramsey backfill)
- **Rows:** 2,214,235 for FY2017 to FY2026, with exact row and amount parity from bronze (latest complete load per FY) through silver to gold.
- **Masked share in gold:** 36.08% (798,794 rows). It was 36.84% (815,760) before the Dec 14 rule changes.
- **transaction_type mix:**

| transaction_type | rows | % of rows | amount |
|---|---|---|---|
| payment | 1,206,513 | 54.49% | 3,319,203,322.41 |
| payroll | 636,587 | 28.75% | 3,788,414,332.99 |
| journal_entry | 371,135 | 16.76% | 1,289,761,669.23 |

No transfer, refund or other rows in Ramsey.

- **Latest platform build recorded:** `dbt build --threads 1`, 129 pass, 1 warn (the 47 year-end journal entries dated 2026-12-31), 0 errors, 822 s (`dbt/reports/gold_indexes_and_swap.md`, 08:26 CT update).
- **API smoke test:** paged all 2,214,235 rows with 0 duplicates; 0 privacy violations on masked rows; every measured query under 60 ms p95 after the indexes (`api/SMOKE_RESULTS_2026-12-14.md`).

## Schemas and roles
Database `municipal_ledger`, Postgres 16 (`postgres:16-alpine`) in Docker Compose, published on `127.0.0.1:5433` only. See Database Roles and Schemas.

| Schema | Contents | Written by |
|---|---|---|
| `bronze` | raw landed data, append-only by convention | `ml_ingest` |
| `silver` | staging views, canonical tables, DQ seeds, raw payee names and salted `payee_hash` | `ml_transform` |
| `gold` | `gold.transaction_public`, masked, API-facing | `ml_transform` |
| `reference` | lookup data: `counties`, `county_access_survey` | `ml_reference_loader` |
| `reference_staging` | dlt merge staging for the reference pipelines | `ml_reference_loader` |
| `extensions` | `pg_trgm` (admin-owned) | admin only |

| Login role | Group (NOLOGIN) | Rights | Used by |
|---|---|---|---|
| `ml_ingest` | `ml_grp_ingest` | bronze read/write | dlt Ramsey loads (`DESTINATION__POSTGRES__CREDENTIALS__*`) |
| `ml_transform` | `ml_grp_transform` | read bronze and reference, write silver and gold | dbt (`ML_PG_USER`, `ML_PG_PASSWORD`) |
| `ml_api_ro` | `ml_grp_api_ro` | read gold only | API (`ML_API_DSN`) |
| `ml_reference_loader` | `ml_grp_reference_loader` | write reference and reference_staging only | `mn_counties`, `county_access_survey` (pipeline-scoped keys) |

- No pipeline uses the admin role. PUBLIC is revoked on the database and on schema `public`.
- `ml_api_ro` role settings: `search_path = gold`, `jit = off`, `idle_in_transaction_session_timeout = 5s`, `random_page_cost = 1.1`.
- Secrets live only in `platform/.env` (git-ignored). This vault names env keys only.
- Applying this platform to Charles's machine is drafted in `platform/MACHINE_RUNBOOK.md` and waits for his OK.

## Principles that shape the lineage
- Completeness: every transaction from every account is kept through gold. Masking hides identity fields and never drops rows (Completeness - All Transaction Types in Gold).
- Bronze keeps history: reloads append, and silver decides which load counts (Bronze Append-Only by Convention, Ramsey Load Strategy).
- Raw names and the salted payee hash stay in bronze and silver, which `ml_api_ro` cannot read.
