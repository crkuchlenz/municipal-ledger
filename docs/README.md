---
title: "Municipal Ledger documentation"
date: 2026-12-28
tags: [municipal-ledger, docs, index]
---

# Municipal Ledger documentation

Index of the documentation in this repository. Charles's separate Obsidian vault holds related project notes.

## Ramsey County build

- [Ramsey County build backlog](backlog/ramsey-county.md): work cards, definition of done, repository landing map and decisions for Charles.
- [ADR 0001: Ramsey County data stack](adr/0001-ramsey-stack.md): architecture, access control and operations (draft for review).

## Data lineage

- [Data Lineage Overview](<lineage/Data%20Lineage%20Overview.md>): end-to-end flow, schemas, roles and current results.
- [Source - Ramsey County Expenditures](<lineage/Source%20-%20Ramsey%20County%20Expenditures.md>): dataset, fields and cadence.
- [Extraction](lineage/Extraction.md): dlt loads, fiscal-year reloads and recovery.
- [Transformation](lineage/Transformation.md): silver and gold dbt models.
- [Privacy and Masking](<lineage/Privacy%20and%20Masking.md>): MGDPA masking rules and pending decisions.
- [Other Sources and County Coverage](<lineage/Other%20Sources%20and%20County%20Coverage.md>): reference data and other counties.

## Platform and existing pipelines

- [Platform](platform.md): local Postgres, reference pipelines and tests.
- [County access survey runbook](runbooks/county_access_survey.md): surveying county transaction-data access.
- [MGDPA batch requests runbook](runbooks/mgdpa_batch_requests.md): generating and reviewing data request drafts.

## Research

- [County financial transaction access](research/county-financial-transactions-access.md): research brief on Minnesota county data access.
- [County access matrix](research/county_access_matrix.csv): access channel for each county.
- [MGDPA transaction request template](research/templates/mgdpa-transaction-request.md): template for data requests.
