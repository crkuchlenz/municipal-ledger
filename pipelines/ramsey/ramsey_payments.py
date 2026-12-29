"""Ramsey County "Expenditures Data" (Socrata 4htu-nawa) -> bronze.ramsey_expenditures.

Bronze/raw layer: source columns are kept as-is (all text, via SODA v2 JSON);
we only add source_document_id and ingested_at. dlt adds _dlt_load_id / _dlt_id.

Usage (from /workspace/municipal-ledger/ingestion):
    .venv/bin/python pipelines/ramsey_payments.py                 # sample: latest 5,000 rows
    .venv/bin/python pipelines/ramsey_payments.py --limit 0       # everything (paged)
    .venv/bin/python pipelines/ramsey_payments.py --fiscal-year 2025
    .venv/bin/python pipelines/ramsey_payments.py --incremental   # only rows with payment_date > last seen
"""

from __future__ import annotations

import argparse
import os
import time
from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import dlt
import requests

DOMAIN = "data.ramseycountymn.gov"
DATASET_ID = "4htu-nawa"  # used as source_document_id
API_URL = f"https://{DOMAIN}/resource/{DATASET_ID}.json"
USER_AGENT = "MunicipalLedger-ingestion/0.1 (nonprofit PoC; https://municipalledger.org)"

# All 41 source columns, forced to text so bronze keeps values exactly as the API returns them
# (payment_date stays the source string instead of becoming a timestamp).
SOURCE_COLUMNS = (
    "payment_date,fiscal_year,fiscal_period,business_unit,transaction_number,transaction_line,"
    "budget_reference,category,fund_code,fund_type,fund_name,service_team,department_code,"
    "department_name,division_name,unit_name,program_code,program_name,project_id,project_grant_name,"
    "account_code,account_name,supplier_id,supplier_name,invoice_id,description,amount,entry_type,"
    "payment_id,payment_method,payment_number,payment_status,procurement_eligible,cert_supplier,"
    "cert_classification,cert_description,woman_owned,minority_owned,ethnicity,primary_key,"
    "supplier_classification"
).split(",")
TEXT_COLUMNS: dict[str, Any] = {c: {"data_type": "text"} for c in SOURCE_COLUMNS}
PAGE_SIZE = 1000
SLEEP_SECONDS = 1.5  # robots.txt asks Crawl-delay: 1

ROOT = Path(__file__).resolve().parent.parent


def _get(session: requests.Session, params: dict) -> list[dict]:
    for attempt in range(4):
        resp = session.get(API_URL, params=params, timeout=60)
        if resp.status_code == 429 or resp.status_code >= 500:
            time.sleep(5 * (attempt + 1))
            continue
        resp.raise_for_status()
        return resp.json()
    resp.raise_for_status()
    return []


@dlt.resource(
    name="ramsey_expenditures",
    write_disposition="append",  # bronze is append-only
    primary_key="primary_key",
    columns=TEXT_COLUMNS,
)
def ramsey_expenditures(
    limit: int = 5000,
    fiscal_year: int | None = None,
    payment_date=None,
) -> Iterator[list[dict]]:
    # Incremental cursor kept in dlt resource state (persisted with the pipeline).
    state = dlt.current.resource_state()
    last_seen = state.get("max_payment_date") if payment_date else None
    newest = last_seen
    session = requests.Session()
    session.headers["User-Agent"] = USER_AGENT
    ingested_at = datetime.now(UTC).isoformat()

    where = []
    if fiscal_year:
        where.append(f"fiscal_year={fiscal_year}")
    if last_seen:
        where.append(f"payment_date > '{last_seen}'")

    offset, fetched = 0, 0
    while True:
        page = PAGE_SIZE if not limit else min(PAGE_SIZE, limit - fetched)
        if page <= 0:
            break
        params = {
            "$order": "payment_date DESC, primary_key",
            "$limit": page,
            "$offset": offset,
        }
        if where:
            params["$where"] = " AND ".join(where)
        rows = _get(session, params)
        for row in rows:
            for col in SOURCE_COLUMNS:
                row.setdefault(col, None)  # SODA omits null fields; keep every source column
            row["source_document_id"] = DATASET_ID
            row["ingested_at"] = ingested_at
        if rows:
            if payment_date:
                page_max = max(r["payment_date"] for r in rows if r.get("payment_date"))
                newest = max(newest, page_max) if newest else page_max
            yield rows
        fetched += len(rows)
        offset += len(rows)
        if len(rows) < page:
            break
        time.sleep(SLEEP_SECONDS)
    if payment_date and newest:
        state["max_payment_date"] = newest


def build_pipeline(destination: str = "duckdb") -> dlt.Pipeline:
    # Keep local state/db files inside the ingestion folder.
    os.environ.setdefault("DLT_DATA_DIR", str(ROOT / ".dlt_data"))
    dest = dlt.destinations.duckdb(str(ROOT / "ml_poc.duckdb")) if destination == "duckdb" else destination
    return dlt.pipeline(pipeline_name="ramsey_bronze", destination=dest, dataset_name="bronze")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--limit", type=int, default=5000, help="max rows (0 = no limit)")
    ap.add_argument("--fiscal-year", type=int)
    ap.add_argument("--incremental", action="store_true", help="only rows newer than the last loaded payment_date")
    ap.add_argument("--destination", default="duckdb", help="duckdb (default) or postgres")
    args = ap.parse_args()

    info = build_pipeline(args.destination).run(
        ramsey_expenditures(limit=args.limit, fiscal_year=args.fiscal_year, payment_date=args.incremental)
    )
    print(info)


if __name__ == "__main__":
    main()
