"""Ramsey County "Expenditures Data" (Socrata 4htu-nawa) -> bronze.ramsey_expenditures.

Bronze/raw layer: every source row and column is kept as-is (all text, via the SODA v2 JSON API).
The pipeline adds source_document_id, ingested_at and is_complete_fy_load; dlt adds _dlt_load_id / _dlt_id.
Nothing is filtered out (payroll, journal entries, procurement card, ... all land in bronze).

Destination (ADR 0001): Postgres is the default operational destination, written as `ml_ingest`
with credentials from env DESTINATION__POSTGRES__CREDENTIALS__*. DuckDB stays available for local
development with `--destination duckdb` (needs the optional `dlt[duckdb]` extra).

Load strategy (lead decision, Dec 13 2026):
  * monthly: reload the whole current and prior fiscal year (filter on fiscal_year).
    Each fiscal year is loaded by its own pipeline run, so it gets its own _dlt_load_id.
  * --check-closed: for each closed fiscal year (older than the prior FY), compare the API's
    count(*) and sum(amount) with the latest complete load of that FY in bronze; reload only
    the years that differ. --all-fys compares every FY, including current and prior.
  * --backfill: every fiscal year (needs --allow-full).
Bronze is append-only: reloads append, never merge or dedupe. Silver keeps, for each
fiscal_year, only the rows of that FY's latest COMPLETE load (see README).

is_complete_fy_load is true only for a whole-FY load (no --limit) whose extract finished. Rows are
staged with is_complete_fy_load = false and flipped to true only after the last page of the FY has
been fetched, so an extract that fails midway can never leave rows marked complete.

Usage (from the repository root):
    uv run python ingestion/pipelines/ramsey_payments.py --allow-full                 # monthly, current + prior FY
    uv run python ingestion/pipelines/ramsey_payments.py --check-closed --allow-full  # closed FYs, reload differences
    uv run python ingestion/pipelines/ramsey_payments.py --check-closed --dry-run     # compare only, never reload
    uv run python ingestion/pipelines/ramsey_payments.py --fiscal-year 2025 --limit 2000   # bounded sample of one FY
    uv run python ingestion/pipelines/ramsey_payments.py --backfill --allow-full      # all fiscal years
    uv run python ingestion/pipelines/ramsey_payments.py --destination duckdb --limit 100  # local dev sample
"""

from __future__ import annotations

import argparse
import fcntl
import os
import sys
import time
from collections.abc import Iterator, Sequence
from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any, TextIO

import dlt
import requests

DOMAIN = "data.ramseycountymn.gov"
DATASET_ID = "4htu-nawa"  # used as source_document_id
API_URL = f"https://{DOMAIN}/resource/{DATASET_ID}.json"  # API only; never scrape the HTML pages
USER_AGENT = "MunicipalLedger-PoC (+https://municipalledger.org)"
APP_TOKEN_ENV = "RAMSEY_SOCRATA_APP_TOKEN"  # optional Socrata app token

# All 41 source columns, forced to text so bronze keeps values exactly as the API returns them.
SOURCE_COLUMNS: tuple[str, ...] = tuple(
    "payment_date,fiscal_year,fiscal_period,business_unit,transaction_number,transaction_line,"
    "budget_reference,category,fund_code,fund_type,fund_name,service_team,department_code,"
    "department_name,division_name,unit_name,program_code,program_name,project_id,project_grant_name,"
    "account_code,account_name,supplier_id,supplier_name,invoice_id,description,amount,entry_type,"
    "payment_id,payment_method,payment_number,payment_status,procurement_eligible,cert_supplier,"
    "cert_classification,cert_description,woman_owned,minority_owned,ethnicity,primary_key,"
    "supplier_classification".split(",")
)
# is_complete_fy_load: True only when the run loaded the whole fiscal year (no --limit) and the extract finished.
EXTRA_COLUMNS: dict[str, Any] = {
    "source_document_id": {"data_type": "text"},
    "ingested_at": {"data_type": "timestamp"},
    "is_complete_fy_load": {"data_type": "bool"},
}
COLUMNS: dict[str, Any] = {c: {"data_type": "text"} for c in SOURCE_COLUMNS} | EXTRA_COLUMNS
PAGE_SIZE = 1000
SLEEP_SECONDS = 1.5
MAX_ATTEMPTS = 4
TABLE = "bronze.ramsey_expenditures"
DESTINATIONS = ("postgres", "duckdb")
DEFAULT_DESTINATION = "postgres"  # ADR 0001: Postgres is the operational destination

ROOT = Path(__file__).resolve().parent.parent  # ingestion/

Row = dict[str, Any]
Params = dict[str, str | int]


def make_session() -> requests.Session:
    s = requests.Session()
    s.headers["User-Agent"] = USER_AGENT
    token = os.environ.get(APP_TOKEN_ENV)
    if token:
        s.headers["X-App-Token"] = token
    return s


def _get(session: requests.Session, params: Params) -> list[Row]:
    resp: requests.Response | None = None
    for attempt in range(MAX_ATTEMPTS):
        last = attempt == MAX_ATTEMPTS - 1
        try:
            resp = session.get(API_URL, params=params, timeout=60)
        except (requests.ConnectionError, requests.Timeout):
            # Network blips (e.g. the box pausing) drop the socket; back off and retry.
            if last:
                raise
            time.sleep(10 * (attempt + 1))
            continue
        if resp.status_code == 429 or resp.status_code >= 500:
            if last:
                break
            time.sleep(5 * (attempt + 1))
            continue
        resp.raise_for_status()
        data: list[Row] = resp.json()
        return data
    if resp is None:  # pragma: no cover - loop always sets resp or raises
        raise RuntimeError("no response from the Ramsey API")
    resp.raise_for_status()
    raise requests.HTTPError(f"Ramsey API returned HTTP {resp.status_code} after {MAX_ATTEMPTS} attempts")


def _fetch_fy(fiscal_year: int, limit: int) -> Iterator[list[Row]]:
    """Yield pages of one fiscal year (or its first `limit` rows, ordered by primary_key)."""
    session = make_session()
    offset, fetched = 0, 0
    while True:
        page = PAGE_SIZE if not limit else min(PAGE_SIZE, limit - fetched)
        if page <= 0:
            break
        rows = _get(
            session,
            {
                "$where": f"fiscal_year={fiscal_year}",
                "$order": "primary_key",
                "$limit": page,
                "$offset": offset,
            },
        )
        if rows:
            yield rows
        fetched += len(rows)
        offset += len(rows)
        if len(rows) < page:
            break
        time.sleep(SLEEP_SECONDS)


@dlt.resource(
    name="ramsey_expenditures",
    write_disposition="append",  # bronze is append-only; no merge, no dedupe
    columns=COLUMNS,
)
def ramsey_fy(fiscal_year: int, limit: int = 0) -> Iterator[list[Row]]:
    """All rows of one fiscal year (or the first `limit` rows of it, ordered by primary_key).

    A whole-FY extract (no --limit) is buffered and yielded only after its last page has been
    fetched, marked is_complete_fy_load = true. If the extract fails midway, nothing is yielded
    and dlt discards the unfinished extract, so no partial FY can land marked complete.
    A --limit sample is yielded page by page with is_complete_fy_load = false.
    """
    ingested_at = datetime.now(UTC)
    whole_fy = not limit
    buffered: list[Row] = []
    for rows in _fetch_fy(fiscal_year, limit):
        out: list[Row] = []
        for row in rows:
            for col in SOURCE_COLUMNS:
                row.setdefault(col, None)  # SODA omits null fields; keep every source column
            row["source_document_id"] = DATASET_ID
            row["ingested_at"] = ingested_at
            row["is_complete_fy_load"] = whole_fy
            out.append(row)
        if whole_fy:
            buffered.extend(out)
        else:
            yield out
    if whole_fy and buffered:
        yield buffered


def build_pipeline(destination: str = DEFAULT_DESTINATION, pipelines_dir: str | None = None) -> dlt.Pipeline:
    if destination not in DESTINATIONS:
        raise ValueError(f"unknown destination {destination!r}; choose one of {DESTINATIONS}")
    # Keep local state/db files inside the ingestion folder.
    os.environ.setdefault("DLT_DATA_DIR", str(ROOT / ".dlt_data"))
    # postgres: credentials from env DESTINATION__POSTGRES__CREDENTIALS__* (user ml_ingest) or dlt secrets.
    dest: Any = dlt.destinations.duckdb(str(ROOT / "ml_poc.duckdb")) if destination == "duckdb" else "postgres"
    kwargs: dict[str, Any] = {"pipelines_dir": pipelines_dir} if pipelines_dir else {}
    return dlt.pipeline(pipeline_name="ramsey_bronze", destination=dest, dataset_name="bronze", **kwargs)


def load_fy(pipeline: dlt.Pipeline, fy: int, limit: int) -> None:
    """One pipeline run per fiscal year => one new _dlt_load_id per fiscal year reload."""
    info = pipeline.run(ramsey_fy(fy, limit))
    loads = ", ".join(p.load_id for p in info.load_packages)
    kind = "complete FY" if not limit else f"sample, limit {limit}"
    print(f"FY {fy}: loaded ({kind}); load_id {loads}")


def api_fy_totals(session: requests.Session) -> dict[int, tuple[int, Decimal]]:
    rows = _get(
        session,
        {
            "$select": "fiscal_year,count(*) as n,sum(amount) as total",
            "$group": "fiscal_year",
            "$order": "fiscal_year",
        },
    )
    return {int(float(r["fiscal_year"])): (int(r["n"]), Decimal(r.get("total") or "0")) for r in rows}


def bronze_fy_totals(pipeline: dlt.Pipeline) -> dict[int, tuple[str, int, Decimal]]:
    """Per FY: (latest complete load_id, count, sum(amount)) from that load only."""
    try:
        with pipeline.sql_client() as c:
            rows = c.execute_sql(f"""
                with latest as (
                    select cast(fiscal_year as integer) fy, max(_dlt_load_id) load_id
                    from {TABLE} where is_complete_fy_load
                    group by 1)
                select l.fy, l.load_id, count(*) n, sum(cast(t.amount as decimal(18,2))) total
                from latest l
                join {TABLE} t on cast(t.fiscal_year as integer) = l.fy and t._dlt_load_id = l.load_id
                group by 1, 2 order by 1""")
    except Exception as e:  # table does not exist yet
        if "does not exist" in str(e).lower() or "not found" in str(e).lower():
            return {}
        raise
    return {int(fy): (str(lid), int(n), Decimal(total or 0)) for fy, lid, n, total in rows or []}


def check_closed(pipeline: dlt.Pipeline, closed: Sequence[int], limit: int, dry_run: bool) -> list[int]:
    """Compare closed FYs with the API; reload differing FYs unless dry_run. Returns the differing FYs."""
    api = api_fy_totals(make_session())
    ours = bronze_fy_totals(pipeline)
    print(
        f"{'FY':>6} {'api_rows':>9} {'bronze_rows':>11} {'api_sum':>16} {'bronze_sum':>16} {'bronze_load_id':>18}  status"
    )
    to_reload: list[int] = []
    for fy in closed:
        a_n, a_sum = api.get(fy, (0, Decimal(0)))
        b = ours.get(fy)
        same = b is not None and b[1] == a_n and b[2] == a_sum
        status = "match" if same else ("DIFF" if b else "MISSING")
        if not same:
            to_reload.append(fy)
        print(
            f"{fy:>6} {a_n:>9} {(b[1] if b else '-'):>11} {a_sum:>16} {(b[2] if b else '-'):>16} "
            f"{(b[0] if b else '-'):>18}  {status}"
        )
    if not to_reload:
        print("closed FYs: all match, nothing to reload")
    elif dry_run:
        print(f"closed FYs differing: {to_reload} (dry run: not reloaded)")
    else:
        print(f"closed FYs differing: {to_reload}; reloading")
        for fy in to_reload:
            load_fy(pipeline, fy, limit)
    return to_reload


def acquire_lock(lock_path: Path | None = None) -> TextIO:
    """Exclusive non-blocking lock so only one run of this pipeline executes at a time."""
    fh = open(lock_path or ROOT / ".ramsey_payments.lock", "w")  # noqa: SIM115 (held until process exit)
    try:
        fcntl.flock(fh, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        fh.close()
        sys.exit("another ramsey_payments.py run holds the lock; not starting")
    return fh


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument(
        "--fiscal-year", type=int, action="append", help="load this FY (repeatable); default: current + prior FY"
    )
    ap.add_argument(
        "--check-closed", action="store_true", help="compare closed FYs with the API and reload differences"
    )
    ap.add_argument("--dry-run", action="store_true", help="with --check-closed: compare only")
    ap.add_argument(
        "--all-fys", action="store_true", help="with --check-closed: compare every FY, including current + prior"
    )
    ap.add_argument("--backfill", action="store_true", help="load every fiscal year (needs --allow-full)")
    ap.add_argument(
        "--limit", type=int, default=0, help="max rows per FY (0 = whole FY; samples are marked incomplete)"
    )
    ap.add_argument("--allow-full", action="store_true", help="permit whole-FY loads and the all-years backfill")
    ap.add_argument(
        "--destination",
        choices=DESTINATIONS,
        default=DEFAULT_DESTINATION,
        help="postgres (default, as ml_ingest) or duckdb (local development)",
    )
    return ap.parse_args(argv)


def run(args: argparse.Namespace) -> None:
    if args.limit < 0:
        sys.exit("--limit must be >= 0")
    pipeline = build_pipeline(args.destination)
    current = date.today().year  # Ramsey fiscal year = calendar year

    if args.check_closed:
        closed = sorted(fy for fy in api_fy_totals(make_session()) if args.all_fys or fy < current - 1)
        if not args.dry_run and args.limit == 0 and not args.allow_full:
            print("note: whole-FY reloads need --allow-full; running as --dry-run")
            args.dry_run = True
        check_closed(pipeline, closed, args.limit, args.dry_run)
        return

    if args.limit == 0 and not args.allow_full:
        sys.exit("whole fiscal-year loads need --allow-full; for a bounded test pass --limit N")
    if args.backfill:
        if not args.allow_full:
            sys.exit("--backfill needs --allow-full")
        fys = sorted(api_fy_totals(make_session()))
    else:
        fys = args.fiscal_year or [current - 1, current]
    for fy in fys:
        load_fy(pipeline, fy, args.limit)


def main(argv: Sequence[str] | None = None) -> None:
    args = parse_args(argv)
    lock = acquire_lock()  # noqa: F841  (held until process exit)
    run(args)


if __name__ == "__main__":
    main()
