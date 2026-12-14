# Municipal Ledger — Platform

## Runtime

- Python 3.12+
- PostgreSQL 16 (via Docker Compose for local dev)

## Local Postgres

```bash
docker compose up -d
```

Postgres listens on `localhost:5433` with database/user/password `municipal_ledger`.

## Pipeline: MN Counties

Scrapes county names and website URLs from [mn.gov county directory](https://mn.gov/portal/government/local/counties) and loads into `reference.counties`.

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env

# Fixture-based test load
python pipelines/mn_counties/run.py --test

# Live scrape → Postgres
python pipelines/mn_counties/run.py
```

## Environment variables

See `.env.example` for `MN_PORTAL_BASE_URL`, dlt destination, and Postgres credentials.

## Pipeline: County Access Survey

Probes each county website (and GovQA/OpenGov/OpenFinance subdomains) to populate
`docs/research/county_access_matrix.csv`.

```bash
set -a && source .env && set +a

# Survey all counties from Postgres, update matrix CSV
python pipelines/county_access_survey/run.py

# Quick test (3 counties, stdout only)
python pipelines/county_access_survey/run.py --limit 3 --dry-run

# Single county; also persist to Postgres
python pipelines/county_access_survey/run.py --county-key ramsey --load-postgres

# Homepage-only (skip external subdomain probes)
python pipelines/county_access_survey/run.py --skip-external-probes
```

See `[docs/runbooks/county_access_survey.md](runbooks/county_access_survey.md)` for full options.

## Pipeline: MGDPA batch requests

Generates personalized MGDPA transaction request emails for all 87 counties and a
tracking manifest. Optional SMTP send via PrivateEmail (`--send`).

```bash
# Set MGDPA_REQUESTER_EMAIL and MGDPA_SMTP_* in .env first
python pipelines/mgdpa_requests/run.py --anonymous
python pipelines/mgdpa_requests/run.py --send-only --send --anonymous --county-key aitkin
```

See `[docs/runbooks/mgdpa_batch_requests.md](runbooks/mgdpa_batch_requests.md)`.

## Tests

```bash
pytest tests/
```

