# Municipal Ledger lakehouse PoC plan (draft, Dec 13 2026)
Lead/architect: Municipal Ledger Data. Repo: ~/prj-municipal-ledger on crkuchlenz-mint (NOT a git repo yet).

## Goal
One Postgres 16 (Docker Compose) with schemas bronze/silver/gold, 2 counties end to end
(Ramsey as the portal county plus one CSV/PDF county picked from county_access_matrix.csv),
silver.transaction (canonical), gold.payment_public (individual payees masked), a few DQ tests,
and one read-only endpoint GET /v1/transactions. Later: Iceberg tables + Trino/DuckDB keeping the same layer contracts.

## Ground rules
- Charles's machine is touched by ONE agent at a time, sequentially, each change approved by Charles.
- Shared working area on the box: /workspace/municipal-ledger/ (repo snapshot goes to repo-snapshot/). Draft there first.
- Nothing goes to governments or the public, no emails, no MGDPA sends, no spend, without Charles's OK.
- Payees who are private individuals are masked by default.

## Layer contracts
- bronze.<source>_*: raw as landed by dlt, plus _dlt_load_id, source_document_id, ingested_at. Append-only.
- silver: canonical model: government_unit, source_document, ingestion_run, payee (+alias), account/fund/dept, transaction.
- gold: API-facing views/tables, masked, stable column names, versioned (v1).
- Roles: ml_ingest (bronze rw), ml_transform (silver/gold rw), ml_api_ro (gold read only).

## Owners and first step (all box-only drafts, no machine changes)
| Role | Owner | First step |
|---|---|---|
| Architecture, sequencing | ML Data (lead) | Read-only repo snapshot to box (needs Charles's approval), then pick county #2 from the matrix |
| Platform & DevOps | ML Platform & DevOps | Draft compose + init.sql (schemas, roles), .env.example keys, git init + private remote proposal |
| Ingestion | ML Ingestion | Verify Ramsey's public transaction source (URL, format, history depth), draft dlt source -> bronze.ramsey_* |
| Analytics Eng | ML Analytics Engineering | Draft dbt project skeleton + silver.transaction model from roadmap-draft.md DDL |
| DQ & Governance | ML Data Quality & Governance | Draft test list (dbt tests) + individual-payee masking rule + MGDPA privacy checklist |
| API | ML API | Draft OpenAPI for GET /v1/transactions over gold (filters, keyset pagination, masking) |

## Machine sequence (each step needs Charles's OK)
1. Read-only snapshot of the repo to the box.
2. git init + first commit (and private remote if he wants).
3. Apply compose + init.sql, bring up Postgres.
4. Run the Ramsey dlt load into bronze.
5. dbt run + tests (silver/gold).
6. Run the API locally (localhost only).
