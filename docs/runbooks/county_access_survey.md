# County Access Survey Runbook

## Purpose

Automated probe of all 87 Minnesota county websites to populate
`docs/research/county_access_matrix.csv` with financial data access channels.

## Prerequisites

```bash
docker compose up -d
source .venv/bin/activate
pip install -r requirements.txt
set -a && source .env && set +a
```

Ensure `reference.counties` is loaded (`python pipelines/mn_counties/run.py`).

## Run full survey

```bash
python pipelines/county_access_survey/run.py
```

Runtime: ~3–5 minutes (87 counties × homepage + external portal probes).

## Common options


| Flag                                     | Effect                                                        |
| ---------------------------------------- | ------------------------------------------------------------- |
| `--limit 5`                              | Survey first N counties only                                  |
| `--county-key ramsey --county-key anoka` | Survey specific counties                                      |
| `--dry-run`                              | Print CSV to stdout; do not write matrix                      |
| `--skip-external-probes`                 | Homepage parse only (faster; misses GovQA/OpenGov subdomains) |
| `--source matrix`                        | Read county list from matrix CSV instead of Postgres          |
| `--preserve-manual`                      | Keep notes when `research_status=verified_manual`             |
| `--load-postgres`                        | Also merge results into `reference.county_access_survey`      |


## Output columns


| Column               | Description                                                                                           |
| -------------------- | ----------------------------------------------------------------------------------------------------- |
| `access_tier`        | A=OpenGov/OpenFinance, B=dashboard, C=GovQA, D=data practices policy, E=warrant PDFs, F=none detected |
| `opengov_url`        | OpenGov transparency portal                                                                           |
| `open_finance_url`   | Ramsey-style Open Finance hub                                                                         |
| `govqa_url`          | GovQA data practices portal                                                                           |
| `data_practices_url` | Published MGDPA policy or request page                                                                |
| `research_status`    | `survey_YYYY-MM-DD` on automated runs                                                                 |


## Verification

```bash
pytest tests/test_county_access_survey.py -q
python pipelines/county_access_survey/run.py --county-key ramsey --dry-run
```

Expect Ramsey: tier `A`, `open_finance_url` populated, `govqa_url` populated.

## Rollback

Matrix is overwritten in place. Restore from git if needed:

```bash
git checkout docs/research/county_access_matrix.csv
```

