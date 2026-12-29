---
title: "Ramsey County build backlog"
date: 2026-12-28
tags: [municipal-ledger, backlog, ramsey]
---

# Ramsey County build backlog

Draft backlog for the Ramsey County build. Charles, Dec 28, 2026: "lets get started on the ramsey county data. create cards for each agent to participate in and perform a development workflow. Lint, run sanity checks, run data quality checks, tests, and perform best practices while developing."

**First step:** RC-01 records the agreed stack, and RC-05 prepares the local environment. Both cards are in progress on the box; their drafts stay off Mint until Charles approves the next batched commit. The initial backlog, ADR and six lineage pages were committed locally to `poc/lakehouse` as `00d200a` (earlier draft commit `88f17d8`; `main` is `776360a`). Nothing has been pushed. See the [documentation index](../README.md). The private GitHub repo `crkuchlenz/municipal-ledger` does not exist yet; convert each card into a GitHub issue, keeping its RC ID in the title, once that repo exists and Charles approves pushing.

Paths below are from the repository root. Paths marked "(new)" are proposed deliverables.

## Cards

| ID | Card | Owner | Status |
|---|---|---|---|
| RC-01 | [Architecture ADR and coordination](#rc-01-architecture-adr-and-coordination) | Municipal Ledger Data | in-progress |
| RC-02 | [Ramsey Socrata to bronze](#rc-02-ramsey-socrata-to-bronze) | ML Ingestion | todo |
| RC-03 | [dbt silver and gold models](#rc-03-dbt-silver-and-gold-models) | ML Analytics Engineering | todo |
| RC-04 | [Data quality and PII screening](#rc-04-data-quality-and-pii-screening) | ML Data Quality & Governance | todo |
| RC-05 | [Local platform, CI, backups and secrets](#rc-05-local-platform-ci-backups-and-secrets) | ML Platform & DevOps | in-progress |
| RC-06 | [Gold contract and Parquet export](#rc-06-gold-contract-and-parquet-export) | ML API | todo |
| RC-07 | [Evidence.dev dashboard](#rc-07-evidencedev-dashboard) | ML Analytics Engineering | parked |

## Guardrails

- Draft and propose only. Send no data requests to governments, MGDPA requests or other email. Spend nothing. No AWS spend.
- Publish no data, dashboard or exports, and deploy nothing public, without Charles's explicit OK in chat. Hosting the dashboard, including preview hosting, counts as publishing.
- Changes on crkuchlenz-mint need Charles's approval. One agent at a time, one change at a time, sequentially. Batch the related commands of one change into a single approval request, and stop if an approval is denied. Only Charles's own words count as approval.
- The GitHub repo stays private. Gitignore `.env` and other secrets before any commit. Never print or record secret values.
- Every transaction from every account is represented, including payments, payroll and journal entries. Masking hides identity fields only and never drops rows.

## Baseline

The box test database holds the full backfill. Mint has not been loaded yet.

| Item | Dec 14, 2026 box baseline |
|---|---|
| Source | Ramsey County Socrata "Expenditures Data", `4htu-nawa`, `/resource/4htu-nawa.json`; public domain, updated monthly |
| Bronze | `bronze.ramsey_expenditures`: 2,214,235 rows, FY2017–FY2026, $8,397,379,324.63, reconciled to the API |
| Gold | `gold.transaction_public` is the only public table: 1,206,513 payment, 636,587 payroll, 371,135 journal_entry; 36.08% masked (798,794 rows) |

Use these numbers as a reference. A new load must reconcile to the source and to the selected bronze loads of that run; the county may have updated the dataset since Dec 14.

## Data source provenance

Access only the Socrata JSON API, in pages of 1,000 rows with 1.5 seconds between pages, and identify the client with the Municipal Ledger User-Agent. The API is treated as allowed despite `robots.txt` `Disallow: /`, per the existing lead decision; the pipeline does not crawl site pages.

The six existing lineage pages are linked below. ML Ingestion owns the provenance section and updates the source and extraction pages after each change to extraction; ML Analytics Engineering and ML Data Quality & Governance update the others.

- [Data Lineage Overview](<../lineage/Data%20Lineage%20Overview.md>): end-to-end flow, owners and roles.
- [Source: Ramsey County Expenditures](<../lineage/Source%20-%20Ramsey%20County%20Expenditures.md>): dataset URL, public-domain license, 41 fields, monthly cadence and quirks.
- [Extraction](../lineage/Extraction.md): dlt loads, fiscal-year reloads and recovery.
- [Transformation](../lineage/Transformation.md): silver and gold models.
- [Privacy and Masking](<../lineage/Privacy%20and%20Masking.md>): MGDPA masking rules.
- [Other Sources and County Coverage](<../lineage/Other%20Sources%20and%20County%20Coverage.md>): reference data and other counties.

Each load must remain traceable from gold to `source_document_id` (`4htu-nawa`), the source `primary_key`, `_dlt_load_id` and `ingested_at`, without exposing restricted fields publicly.

## Repo landing map

Sources are relative to the shared box working area, `/workspace/municipal-ledger/`. Targets are relative to the repository root. The box snapshot of the existing repository has no top-level `platform/`, `ingestion/`, `dbt/`, `dq/`, `api/` or `dashboard/` directory. Existing `pipelines/`, `lib/`, `tests/` and `docs/` files stay where they are. The owner listed below makes the initial landing; later changes follow normal PR review.

| Box source | Repository target | Owner | Landing rule |
|---|---|---|---|
| `platform/` | `platform/` | RC-05 | Land `docker-compose.yml`, `db/init/`, `README.md`, `MACHINE_RUNBOOK.md`, `.env.example` and `dlt-destination.patch.md` under the same names. Retire the existing root `docker-compose.yml` during the approved migration, and update `platform/MACHINE_RUNBOOK.md` for `platform/`. Keep historical `platform/GIT_PROPOSAL.md` on the box. |
| `platform/.gitignore.additions`, `platform/.env.example` | `.gitignore`, `.env.example`, `platform/.env.example` | RC-05 | Merge into the existing root files; keep all example values blank. Proposed single secrets file: root `.env`. Never copy `platform/.env`. |
| `platform/patches/county_access_survey_source.patch` | `pipelines/county_access_survey/source.py` | RC-05 | Apply to the existing reference pipeline in a separate change. |
| `ingestion/pipelines/ramsey_payments.py`, `ingestion/README.md` | `ingestion/pipelines/ramsey_payments.py`, `ingestion/README.md` | RC-02 | Keep separate from existing root `pipelines/`. New tests: `tests/test_ramsey_payments.py`. Leave research data, DuckDB files, dlt state and run locks on the box. |
| `dbt/` | `dbt/` | RC-03 | Land `dbt_project.yml`, `profiles.yml.example`, `README.md`, `CONTRACT_NOTES.md`, `models/`, `macros/`, `seeds/` and `tests/` under the same names. Leave `reports/`, `archive/`, `vendored_dq/` and `logs/` on the box. |
| `dq/` | `dq/`; executable copies in `dbt/seeds/dq/`, `dbt/tests/dq/`, `dbt/macros/dq_payee_privacy.sql` | RC-04 | Land `payee_privacy_rule.md`, `mgdpa_privacy_checklist.md`, `README.md`, `seed_sources.md`, `seeds_review.md`, `seeds/` and `grants_check.sql` under `dq/`. Port retained DQ tests to `dbt/tests/dq/` using current names. Leave legacy DQ models and scratch checks on the box. RC-03 lands `dbt/` first; RC-04 owns subsequent DQ edits, coordinated through separate PRs. New review: `docs/dq/ramsey-pii-review.md`. |
| `api/` | `api/` | RC-06 | Land `app/`, `openapi.yaml`, `README.md`, `API_DESIGN_NOTES.md`, `SMOKE_RESULTS_2026-12-14.md`, `requirements.txt`, `requirements-dev.txt`, `.gitignore` and `tests/` under the same names. Leave `smoke/` and `.pgtest/` on the box. Add `export_parquet.py`, `gold_contract_v1.json` and `tests/test_export_parquet.py` under `api/`. |
| `dashboard/` | `dashboard/` | RC-07 | Land `index.html`, `build_aggregates.py`, `verify.py`, `assets/` and `tools/` under the same names as the reference draft. Build the new site in `dashboard/evidence/`. Leave generated `data/` and `screenshots/` on the box. |
| `backlog/` | `docs/backlog/ramsey-county.md`, `docs/adr/0001-ramsey-stack.md`, `docs/lineage/` | RC-01 | Committed in `00d200a`; add `docs/README.md`. RC-02 updates the source and extraction pages; RC-03 updates Transformation; RC-04 updates Privacy and Masking. RC-05 adds `docs/runbooks/postgres-backups.md` without replacing existing runbooks. |
| New shared tooling | Root `pyproject.toml`, `uv.lock`, `.sqlfluff`, `.pre-commit-config.yaml`, `.github/` | RC-05 | Other cards request dependency and CI changes through RC-05. Keep existing `pytest.ini` until RC-05 consolidates it into `pyproject.toml`. |
| Generated data | `data/exports/ramsey/`; `~/ml-backups/` outside the repository | RC-06, RC-05 | Gitignored exports and local backups. Leave existing `data/mgdpa_requests/` and `data/reference/` contents unchanged. |

RC-05 should run both `tests/` and `api/tests/` in CI. API tests import `app.main`, so run them from `api/` or add `api/` to the pytest import path. Never land databases, raw data, run locks, logs or secrets.

## Dependency order

1. **RC-01 (ADR) and RC-05 (tooling):** review the [ADR](../adr/0001-ramsey-stack.md) and confirm the gold column contract. RC-05 sets up secrets hygiene, uv, Compose and pre-commit. Nothing on Mint happens before approval.
2. **RC-02 and early RC-04:** integrate ingestion and fix the failing test. DQ can prepare tests in parallel against the existing gold contract.
3. **RC-03, then the rest of RC-04:** build silver and gold, then run reconciliation, freshness and privacy checks.
4. **RC-06:** export Parquet from verified gold.
5. **RC-07:** build and preview the Evidence.dev dashboard locally.
6. **Mint run, after Charles's approvals:** back up the existing database, bring up `platform/`, load Ramsey, run dbt and all checks, export, and test a restore.
7. **RC-01 closes out** after all cards are reviewed. Publication is a separate decision for Charles.

Box work can proceed locally before GitHub exists. Until then, the lead reviews local diffs; add the CI results to the PR once the private repo is available.

## Shared Definition of Done

Applies to every card.

- [ ] Built on the existing drafts; one card per branch and PR, with the RC ID in the title.
- [ ] `ruff check` and `ruff format --check` pass.
- [ ] `sqlfluff lint` passes on SQL, with `dialect = postgres` and the dbt templater (`templater = dbt`).
- [ ] `mypy` passes on changed Python, within the project's configured scope.
- [ ] `pytest` passes, including the previously failing `tests/test_mgdpa_requests.py::test_render_email_replaces_placeholders`.
- [ ] `dbt build` passes with its tests. Error-level failures block; every warning is listed and explained.
- [ ] Row-count and sanity checks pass from bronze to silver to gold: exact counts and signed amount sums per fiscal year, unique keys, valid dates and amounts, and no unexplained loss.
- [ ] Freshness check runs and its result is recorded. CI uses fixtures; the full-data run uses the loaded Mint or box database.
- [ ] Data Quality reviews any change that affects gold, exports or dashboard data for PII.
- [ ] Documentation and provenance are updated for changed behavior.
- [ ] Another agent reviews the PR before merge; the default reviewer is Municipal Ledger Data. No self-approval.
- [ ] Secret scan passes; no secrets, raw data, dumps or generated exports are in git.
- [ ] The owner records commands and results on the card or PR, without secret values.

Until RC-05 lands the tooling and RC-02 fixes the existing test, record baseline failures and do not add new ones. A card is not done until the shared checks pass.

---

## RC-01 Architecture ADR and coordination

- **Owner:** Municipal Ledger Data (lead)
- **Status:** in-progress
- **Progress:** Initial backlog, ADR and lineage pages committed locally as `00d200a`. Revised ADR and documentation index are drafted on the box for review.
- **Goal:** Record the agreed stack and integrate all cards into one reviewable local Ramsey pipeline.
- **Dependencies:** None to start. Closing requires RC-02 through RC-07.

**Scope / tasks**

1. Review and finalize the draft [architecture ADR](../adr/0001-ramsey-stack.md).
2. Confirm where each existing draft lands in the repo, especially the Ramsey ingestion module and the lineage pages.
3. Sequence handoffs and resolve contract disagreements between ingestion, dbt, API and dashboard. RC-01 found that the gold dbt contract is not yet enforced, the OpenAPI payroll enum omits `garnishment` and `other`, legacy DQ tests still reference `payment_public`, and API grants cover the whole gold schema. Resolve these in RC-03, RC-04, RC-05 and RC-06 before the first Parquet export.
4. Collect Charles's decisions from the list below and record his answers.
5. Review PRs and run the final local end-to-end check.

**Deliverables**

- `docs/adr/0001-ramsey-stack.md`
- `docs/backlog/ramsey-county.md`, kept up to date
- `docs/README.md`: index linking to this backlog, the ADR and the lineage overview

**Acceptance criteria**

- [ ] The ADR matches the Dec 28 architecture: Python 3.12 and dlt, Postgres 16 on Mint, dbt, Parquet, static Evidence.dev.
- [ ] Every card has an owner, and cross-card contracts agree on table names, columns and privacy rules.
- [ ] One local end-to-end run from source to dashboard preview is recorded, with reconciliation and check results.
- [ ] Open decisions are either answered by Charles or explicitly listed as still open and blocking publication.

**Definition of Done:** The [shared Definition of Done](#shared-definition-of-done) passes; the ADR is reviewed by at least one other agent, and Charles accepts it before its status changes to accepted.

## RC-02 Ramsey Socrata to bronze

- **Owner:** ML Ingestion
- **Status:** todo
- **Goal:** Reproducibly load all Ramsey expenditures into `bronze.ramsey_expenditures` with dlt.
- **Dependencies:** RC-01 ADR review; RC-05 for uv and Compose. Can start integration and the test fix on the box immediately.

**Scope / tasks**

1. Integrate the existing Ramsey dlt pipeline at `ingestion/pipelines/ramsey_payments.py`, writing to Postgres as `ml_ingest`. Land all 41 source columns as text.
2. Keep bronze append-only. Each month, reload the whole current and prior fiscal year, filtered on `fiscal_year`, one dlt run per year.
3. Keep `--check-closed`: compare closed years with the API on count and sum, and reload only differing years. Support `--dry-run`.
4. Preserve retries, polite pacing, the run lock and the `--allow-full` guard. Update the provenance docs.
5. Fix `tests/test_mgdpa_requests.py::test_render_email_replaces_placeholders` in a separate small change. Use mocked email only; send nothing.
6. After Charles approves, run the sample and then the full load on Mint.

**Deliverables**

- `ingestion/pipelines/ramsey_payments.py` and `ingestion/README.md`
- `tests/test_ramsey_payments.py` (new)
- Fix for `tests/test_mgdpa_requests.py`, with changes to `pipelines/mgdpa_requests/` if needed
- Updated `docs/lineage/Source - Ramsey County Expenditures.md` and `docs/lineage/Extraction.md`

**Acceptance criteria**

- [ ] Two identical loads append bronze history but produce identical silver and gold rows, keys and amounts.
- [ ] Tests cover source corrections and deletions, an interrupted load, a `--limit` sample, and an FY with no complete load. Only complete full-year loads set `is_complete_fy_load = true`.
- [ ] Every fiscal year matches the API on count and exact decimal sum after loading.
- [ ] Payroll, journal entries and procurement-card lines are all loaded.
- [ ] The previously failing MGDPA rendering test passes and has not been deleted or skipped.

**Definition of Done:** The [shared Definition of Done](#shared-definition-of-done) passes; ingestion tests run offline with mocked HTTP, and the provenance docs describe the integrated paths.

## RC-03 dbt silver and gold models

- **Owner:** ML Analytics Engineering
- **Status:** todo
- **Goal:** Build the canonical silver model and the masked `gold.transaction_public` table from bronze.
- **Dependencies:** RC-02 for bronze data; RC-04 for classification and privacy rules; RC-05 for the environment.

**Scope / tasks**

1. Integrate the existing `dbt/` project. Run as `ml_transform`.
2. For each government unit, source document and fiscal year, keep the latest complete load. If a year has no complete load, keep the latest row per `primary_key` and set `fy_load_complete = false`.
3. Apply the privacy rules and seeds owned by ML Data Quality & Governance.
4. Enforce the `gold.transaction_public` dbt contract: text IDs, `numeric(14,2)` amounts, and documented columns.
5. Keep the custom `gold_table` swap: build all six indexes on the temporary table, then swap with `lock_timeout = 5s` and 3 tries.
6. Coordinate removal of the deprecated `payee_is_masked` alias with RC-06.

**Deliverables**

- `dbt/models/staging/`, `dbt/models/silver/`, `dbt/models/gold/transaction_public.sql`, `dbt/models/gold/_gold__models.yml`
- `dbt/macros/gold_table.sql`, `dbt/macros/gold_api_indexes.sql`, `dbt/seeds/`
- `dbt/CONTRACT_NOTES.md` and updated `docs/lineage/Transformation.md`

**Acceptance criteria**

- [ ] `gold.transaction_public` is the only table in gold readable by `ml_api_ro`; `gold.payment_public` stays removed.
- [ ] Gold has exactly one row for every `silver.transaction` row, with dates, signed amounts, funds, departments and accounts unchanged.
- [ ] A repeat `dbt build` on unchanged bronze yields the same gold contents.
- [ ] All six indexes exist after the swap, and `ml_api_ro` retains read access.
- [ ] The enforced contract fails the build on a column or type mismatch.

**Definition of Done:** The [shared Definition of Done](#shared-definition-of-done) passes; RC-04 and RC-06 have reviewed the gold contract.

## RC-04 Data quality and PII screening

- **Owner:** ML Data Quality & Governance
- **Status:** todo
- **Goal:** Block bad or privacy-violating data before export or dashboard use.
- **Dependencies:** Can draft tests against the existing contract now. Final verification needs RC-02 and RC-03; export and dashboard review needs RC-06 and RC-07.

**Scope / tasks**

1. Consolidate the current DQ rules into `dbt/tests/dq/`. Use dbt tests and expectation-style checks; do not carry forward older tests written for `gold.payment_public`.
2. Reconcile each fiscal year exactly on row count and signed `numeric` sum: selected bronze load → `silver.transaction` → `gold.transaction_public`. Exclude superseded and ignored sample loads from the bronze comparison, and report them separately.
3. Add sanity checks for null keys, duplicate transactions, unparseable amounts and dates, schema drift, and unexpected transaction types. Keep the warn-level test for 12/31 year-end journal entries.
4. Add freshness checks suited to a monthly source.
5. Screen payee names under the MGDPA, focusing on payments to individuals, and review samples of unmasked payment payees and Parquet and dashboard outputs.

**Masking rules to enforce**

- Private-individual payees: `payee_name = 'Private individual'`; `description`, `payee_address`, `payee_id` and `payee_alias_id` are NULL; `check_number` and `invoice_number` are kept.
- Unknown or NULL `payee_type`, missing classification, and source-redacted payees fail closed to masked. The salted payee hash stays in silver only.
- Payroll gross rows may show the employee name and gross pay under Minn. Stat. 13.43. Deductions, benefits, garnishments, employer contributions and unknown components keep their amounts and mask identity.
- Organizations and governments stay named. On sensitive-context rows, `description` is always NULL. The aggregate placeholders `Payroll` and `Employee` follow the existing rules.
- Improve the classifier rather than loosening masking. Any unmasking needs Charles's OK.

**Deliverables**

- `dbt/tests/dq/` and `dbt/seeds/dq/`
- `dbt/tests/reconcile_ramsey_bronze_silver_gold.sql` (new)
- Freshness config in `dbt/models/staging/_bronze__sources.yml`
- `dq/payee_privacy_rule.md`, `dq/mgdpa_privacy_checklist.md`, and `docs/lineage/Privacy and Masking.md`
- `docs/dq/ramsey-pii-review.md` (new): aggregate results and findings only, no raw private names

**Acceptance criteria**

- [ ] Reconciliation has zero tolerance for Ramsey: every selected bronze transaction reaches gold exactly once.
- [ ] Gold, the API, Parquet and the dashboard contain zero privacy violations.
- [ ] Synthetic tests show that a deleted row, a changed amount, an unmasked individual and a stale load are each detected.
- [ ] Freshness uses the latest complete load's `ingested_at`, plus the source's last-updated metadata. Proposed thresholds: warn after 35 days, error after 45 days. Do not use the maximum transaction date, because year-end entries can be dated in the future.
- [ ] An incomplete fiscal year is flagged and blocks production export.
- [ ] The three open masking questions remain at their current behavior until Charles decides.

**Definition of Done:** The [shared Definition of Done](#shared-definition-of-done) passes; the PII review is complete and remaining legal questions are flagged for Charles and attorney review.

## RC-05 Local platform, CI, backups and secrets

- **Owner:** ML Platform & DevOps
- **Status:** in-progress
- **Progress:** Started after local commit `00d200a`. Preparing the local platform, tooling, CI and backups on the box.
- **Goal:** Provide a reproducible, recoverable local environment on crkuchlenz-mint and automated checks.
- **Dependencies:** RC-01 for the stack. Tooling can start immediately; CI wiring for other cards integrates as those cards land.

**Scope / tasks**

1. Create one uv project for Python 3.12 with a lockfile, unifying the existing requirements and dev tools.
2. Use `platform/docker-compose.yml` for Postgres 16 on `127.0.0.1:5433`, with `platform/db/init/` creating the schemas and roles `ml_ingest`, `ml_transform`, `ml_api_ro` and `ml_reference_loader`.
3. Plan the Mint migration from the root `docker-compose.yml`. Preserve the existing `prj-municipal-ledger_pgdata` volume by setting an explicit Compose project name, and take a backup first. Init scripts do not rerun on an existing volume.
4. Add pre-commit hooks for ruff, sqlfluff and secret scanning, and a GitHub Actions workflow that runs the shared checks once the private repo exists.
5. Add a `pg_dump` custom-format backup script, plus a separate role backup, and document restore.
6. Merge `platform/.gitignore.additions` into `.gitignore` and verify that all `.env.example` values are blank placeholders.
7. Track the pending SMTP password rotation (MLD-4). Charles rotates it; the new value goes only in gitignored `.env`. Confirm the exposed value is absent from tracked files and git history.

**Deliverables**

- `pyproject.toml`, `uv.lock`, `.sqlfluff` (new)
- `platform/docker-compose.yml`, `platform/db/init/`, `platform/MACHINE_RUNBOOK.md`
- `platform/backup.sh` and `platform/restore.sh` (new), `docs/runbooks/postgres-backups.md` (new)
- `.pre-commit-config.yaml`, `.github/workflows/ci.yml`, `.github/pull_request_template.md` (new)
- `.gitignore`, `.env.example`, `platform/.env.example`

**Acceptance criteria**

- [ ] A clean `uv sync --frozen` environment runs the checks.
- [ ] Postgres listens only on `127.0.0.1:5433`, and `ml_api_ro` can read gold but not bronze or silver. Existing reference data survives migration.
- [ ] CI runs on pull requests against a disposable Postgres 16 service with synthetic fixtures. It has no deployment step and receives no production secrets.
- [ ] Backups are taken before migrations and after each monthly load. Store them in `~/ml-backups/`, outside git, with directory mode 700 and files mode 600. Proposed retention: 8 weekly and 6 monthly copies.
- [ ] A restore into a separate scratch database reproduces row counts, sums and grants.
- [ ] `.env` is gitignored, secret scans are redacted, and no secret values appear in logs or artifacts.

**Definition of Done:** The [shared Definition of Done](#shared-definition-of-done) passes; a backup and restore have been verified, and every Mint change has Charles's approval recorded.

## RC-06 Gold contract and Parquet export

- **Owner:** ML API
- **Status:** todo
- **Goal:** Provide a stable, privacy-safe Parquet export of gold for the dashboard, while keeping the local API working.
- **Dependencies:** RC-03 for the gold contract; RC-04 for passing quality and privacy checks.

**Scope / tasks**

1. Version the gold contract and keep local `GET /v1/transactions` consistent with it.
2. Write a streaming exporter that reads only `gold.transaction_public` as `ml_api_ro`, in one consistent snapshot.
3. Partition by `fiscal_year`, preserve decimal amounts and date types, and write a manifest with contract version, source, load identifiers, export time, row counts, sums and SHA-256 checksums.
4. Gate export on a successful dbt build and privacy checks. Write to a temporary directory and replace the previous export only after verification.

**Deliverables**

- `api/export_parquet.py` (new), `api/gold_contract_v1.json` (new)
- `api/tests/test_export_parquet.py` (new), `api/openapi.yaml`, `api/README.md`
- Generated output (gitignored): `data/exports/ramsey/fiscal_year=<YYYY>/*.parquet` and `data/exports/ramsey/manifest.json`

**Acceptance criteria**

- [ ] Export columns and types exactly match the versioned gold contract, with no bronze or silver fields, raw supplier IDs or `payee_hash`.
- [ ] Per-year Parquet counts and sums exactly match gold, including masked rows.
- [ ] Masked rows remain masked after a round trip through Parquet.
- [ ] A failed export or failed privacy check leaves the previous valid export intact.
- [ ] Existing API tests pass, and the API remains bound to localhost.

**Definition of Done:** The [shared Definition of Done](#shared-definition-of-done) passes; RC-03 has reviewed the contract and RC-04 has reviewed the exported data.

## RC-07 Evidence.dev dashboard

- **Owner:** ML Analytics Engineering
- **Status:** todo
- **Ownership note:** No dedicated dashboard agent is listed in the project team notes, so this defaults to ML Analytics Engineering, which owns the gold models.
- **Goal:** Build a static Evidence.dev dashboard from the RC-06 Parquet export of gold.
- **Dependencies:** RC-06 export; RC-04 privacy review; RC-05 for CI build checks.

**Scope / tasks**

1. Use the existing Chart.js draft (`dashboard/index.html`, `dashboard/build_aggregates.py`, `dashboard/verify.py`) as a reference, and build the new site separately.
2. Carry over KPI cards, spend by fiscal year and transaction type, department and fund breakdowns with a fiscal-year filter, monthly trend, top-25 payees, data tables and a "How this data works" footer.
3. Show the source, retrieval date and freshness. Explain that totals are signed net amounts including payroll and journal entries, and mark the current fiscal year as partial.
4. Commit the Node lockfile and add a static build check to CI.
5. Prepare hosting options for Grok Build or Cloudflare Pages. Choose and deploy only after Charles decides and gives explicit OK.

**Deliverables**

- `dashboard/evidence/package.json`, `dashboard/evidence/package-lock.json` (new)
- `dashboard/evidence/sources/` (new): Evidence data source reading the Parquet export
- `dashboard/evidence/pages/index.md` (new)
- `dashboard/evidence/README.md` (new): local build, refresh and privacy checks

**Acceptance criteria**

- [ ] The static build succeeds and renders locally on desktop and mobile without a connection to Postgres.
- [ ] Dashboard totals by fiscal year and transaction type match the export manifest and gold.
- [ ] The built output, including all embedded data files, contains no raw private names or restricted columns. Top-payee rankings include only organizations and governments.
- [ ] No credentials or database connection strings are in the build output.
- [ ] Nothing is hosted or published without Charles's explicit OK.

**Definition of Done:** The [shared Definition of Done](#shared-definition-of-done) passes, along with the Evidence static build and dashboard privacy checks; Charles has received a local preview.

---

## Decisions for Charles

These do not block local development. Resolve the relevant ones before any publication.

| # | Decision | Current behavior | Recommendation |
|---|---|---|---|
| 1 | **Open-source license (Charles's call).** | No license chosen. Repo stays private. | Code: **Apache-2.0**, for its explicit patent grant; MIT is a simpler alternative. Data: **CC0-1.0** or **ODC-PDDL-1.0**, since the Ramsey source is public domain. I suggest CC0-1.0, with voluntary attribution to Ramsey County. Confirm who owns the code and website before licensing. A license choice does not itself authorize making the repo or data public. |
| 2 | **Law-enforcement employee names** (Minn. Stat. 13.43 subd. 5). | Undercover officers' personnel data are private, but gold has no special handling. Ramsey currently shows `Payroll` for every payroll row. | Mask law-enforcement employee names until an attorney advises how to distinguish protected officers. |
| 3 | **Employer-paid benefit rows** (13.43 subd. 2(a)). | `employer_contribution` rows stay masked, although the statute lists the value and nature of employer-paid fringe benefits as public personnel data. | Keep masked pending attorney review. |
| 4 | **Null `check_number` on masked payroll rows.** | Masked rows keep check and invoice numbers, as Charles chose. A shared check number could link a masked deduction to a named gross-pay row; a dbt test fails if that happens. | DQ proposes setting `check_number` to NULL on masked payroll rows only. Keep amounts and all rows either way. Decide before publishing any source with named payroll. |
| 5 | **Dashboard hosting.** | Local preview only. | Decide later between Grok Build and Cloudflare Pages. Hosting still needs a separate explicit OK. |
