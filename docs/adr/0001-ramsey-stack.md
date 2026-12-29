---
title: "ADR 0001: Ramsey County data stack"
date: 2026-12-28
tags: [municipal-ledger, adr, architecture, ramsey]
---

# ADR 0001: Ramsey County data stack

- **Status:** Draft for review. Charles agreed to the architecture on Dec 28, 2026.
- **Owner:** Municipal Ledger Data
- **Backlog:** [Ramsey County build backlog](../backlog/ramsey-county.md), card RC-01
- **Lineage:** [Data Lineage Overview](<../lineage/Data%20Lineage%20Overview.md>)

## Context

Municipal Ledger needs an auditable pipeline that makes Ramsey County financial transactions available while protecting private individuals. The Ramsey County Socrata dataset "Expenditures Data" (`4htu-nawa`) is public domain and updated monthly. The Dec 14, 2026 backfill on a box test database loaded 2,214,235 rows for FY2017–FY2026, totaling $8,397,379,324.63. Nothing has been loaded on Charles's Linux Mint desktop, crkuchlenz-mint, and nothing has been published.

## Decision

```mermaid
flowchart LR
    S["Ramsey Socrata API<br/>4htu-nawa"] --> D["Python 3.12 + dlt"]
    D --> B[("Postgres 16 bronze")]
    B -->|dbt| SI[("silver")]
    SI -->|dbt| G[("gold.transaction_public")]
    G --> P["Parquet export"]
    P --> E["Static Evidence.dev site"]
    G --> A["Local read-only API"]
```

1. **Runtime and storage.** Use Python 3.12 managed with uv and pre-commit. Run one Postgres 16 database in Docker Compose on crkuchlenz-mint, defined in `platform/docker-compose.yml` and bound to `127.0.0.1:5433`.
2. **Ingestion.** dlt appends raw source rows to `bronze.ramsey_expenditures`. Each month, reload the current and prior fiscal year filtered on `fiscal_year`. `--check-closed` compares closed years on count and sum and reloads differences. Bronze retains history; silver and gold are idempotent for an unchanged source.
3. **Transformation.** dbt builds bronze, silver and gold layers. Silver keeps the latest complete load per fiscal year. If a year has none, it falls back to the latest row per `primary_key` with `fy_load_complete = false`.
4. **Public data contract.** `gold.transaction_public` is the only public table. Every transaction is retained. Private individuals and unknown payees are masked; payroll rules follow Minn. Stat. 13.43 and the [privacy rules](<../lineage/Privacy%20and%20Masking.md>).
5. **Access control.** `ml_ingest` writes bronze, `ml_transform` reads bronze and reference and writes silver and gold, `ml_api_ro` reads gold only, and `ml_reference_loader` maintains reference data.
6. **Serving.** Export verified gold to Parquet with a checksum manifest. Build the dashboard as a static Evidence.dev site. Keep the existing local API at `GET /v1/transactions`. Choose between Grok Build and Cloudflare Pages later.
7. **Quality gates.** Require ruff, sqlfluff (Postgres dialect, dbt templater), mypy, pytest, dbt build, exact reconciliation between layers, freshness checks, privacy review and PR review.
8. **Operations.** Keep secrets in gitignored `.env` files. Store `pg_dump` backups outside the repository and test restores. Use GitHub Actions once the private repository exists.

## Alternatives

| Alternative | Why not now |
|---|---|
| Iceberg with Trino or DuckDB as the primary lakehouse | More operational work than one county needs. Revisit in a later phase; keep the existing layer contracts. |
| `payment_date` incremental cursor | Misses late corrections and mishandles future-dated period entries. Whole fiscal-year reloads capture corrections and deletions. |
| Cloud warehouse or AWS | Adds cost and operating complexity. The current plan has no AWS spend. |
| Keep the existing Chart.js dashboard or run a hosted server dashboard | The Chart.js draft remains a design reference. A static Evidence.dev site generates the public pages from Parquet and does not need public database access. |

## Consequences

- The full stack runs locally at no cloud cost, and public consumers never connect to Postgres.
- Append-only reloads increase disk use. The Dec 14 full gold table and its indexes used about 1.6 GB. Monitor disk space and include all retained history in backups.
- A single desktop is the system of record, so tested backups and restores are required. Copying backups off the desktop needs Charles's approval.
- Moving Compose into `platform/` must preserve the existing Postgres volume by fixing the Compose project name.
- County #2, licensing, dashboard hosting and three masking questions remain open; see the [decision list](../backlog/ramsey-county.md#decisions-for-charles).

## Guardrails

No data requests to governments, no spending, and no public data or deployment without Charles's explicit OK. Changes on crkuchlenz-mint require his sequential approvals.
