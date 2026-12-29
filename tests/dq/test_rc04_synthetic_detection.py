"""RC-04 synthetic detection tests.

Proves that four injected defects are each detected by the staged RC-04 checks, while a clean
synthetic baseline passes:

1. deleted row            -> dbt/tests/reconcile_ramsey_bronze_silver_gold.sql fails
2. changed amount         -> dbt/tests/reconcile_ramsey_bronze_silver_gold.sql fails
3. unmasked individual    -> masking tests in dbt/tests/dq/ fail
4. stale load             -> dbt source freshness on bronze.ramsey_expenditures warns (>35 days)
                             or errors (>45 days)

The tests build a small synthetic Ramsey-shaped dataset with dbt in a throwaway Postgres database
(default: ml_dq_check). They never connect to the platform database municipal_ledger.
All payees are synthetic labels. Each defect is undone by rebuilding from the synthetic bronze.

Environment:
  RC04_PROJECT_DIR  dbt project with the RC-04 files overlaid (built by the fixture if unset)
  RC04_PG_HOST, RC04_PG_PORT, RC04_PG_USER, RC04_PG_PASSWORD, RC04_PG_DB
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import psycopg
import pytest

HERE = Path(__file__).resolve()
REPO_ROOT = HERE.parents[2]
BASE_PROJECT = REPO_ROOT / "dbt"
SCRATCH = REPO_ROOT / ".pytest_cache" / "rc04_pytest_project"
DBT = Path(shutil.which("dbt") or (REPO_ROOT / ".venv" / "bin" / "dbt"))

PG: dict[str, Any] = {
    "host": os.environ.get("RC04_PG_HOST", os.environ.get("PGHOST", "127.0.0.1")),
    "port": int(os.environ.get("RC04_PG_PORT", os.environ.get("PGPORT", os.environ.get("ML_PG_PORT", "55434")))),
    "user": os.environ.get("RC04_PG_USER", os.environ.get("PGUSER", "mldq")),
    "password": os.environ.get(
        "RC04_PG_PASSWORD",
        os.environ.get("PGPASSWORD", os.environ.get("ML_PG_PASSWORD", "scratch")),
    ),
    "dbname": os.environ.get("RC04_PG_DB", "ml_dq_check"),
}

BRONZE_COLUMNS = [
    "payment_date",
    "fiscal_year",
    "fiscal_period",
    "business_unit",
    "transaction_number",
    "transaction_line",
    "budget_reference",
    "category",
    "fund_code",
    "fund_type",
    "fund_name",
    "service_team",
    "department_code",
    "department_name",
    "division_name",
    "unit_name",
    "program_code",
    "program_name",
    "project_id",
    "project_grant_name",
    "account_code",
    "account_name",
    "supplier_id",
    "supplier_name",
    "invoice_id",
    "description",
    "amount",
    "entry_type",
    "payment_id",
    "payment_method",
    "payment_number",
    "payment_status",
    "procurement_eligible",
    "cert_supplier",
    "cert_classification",
    "cert_description",
    "woman_owned",
    "minority_owned",
    "ethnicity",
    "primary_key",
    "supplier_classification",
]

RECONCILE = "reconcile_ramsey_bronze_silver_gold"
MASKING_TESTS = [
    "dq.assert_gold_masks_non_org_payees",
    "dq.assert_gold_masked_label_consistent",
    "assert_gold_masked_rows_follow_contract",
]


def connect():
    if PG["dbname"] == "municipal_ledger":
        raise RuntimeError("Refusing to run synthetic tests against the platform database.")
    return psycopg.connect(
        host=PG["host"],
        port=PG["port"],
        user=PG["user"],
        password=PG["password"],
        dbname=PG["dbname"],
    )


def prepare_project() -> Path:
    """Copy the repository dbt project into a scratch directory."""
    env_dir = os.environ.get("RC04_PROJECT_DIR")
    if env_dir:
        return Path(env_dir)
    if SCRATCH.exists():
        shutil.rmtree(SCRATCH)
    shutil.copytree(
        BASE_PROJECT,
        SCRATCH,
        ignore=shutil.ignore_patterns("target", "logs", "dbt_packages", "profiles.yml"),
    )
    (SCRATCH / "profiles.yml").write_text(
        "municipal_ledger:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
        "      type: postgres\n"
        f"      host: {PG['host']}\n"
        f"      port: {PG['port']}\n"
        f"      user: {PG['user']}\n"
        f"      password: {PG['password']}\n"
        f"      dbname: {PG['dbname']}\n"
        "      schema: silver\n"
        "      threads: 1\n"
    )
    return SCRATCH


def run_dbt(project: Path, *args: str) -> subprocess.CompletedProcess[str]:
    cmd = [
        str(DBT),
        *args,
        "--project-dir",
        str(project),
        "--profiles-dir",
        str(project),
        "--threads",
        "1",
    ]
    return subprocess.run(cmd, capture_output=True, text=True, cwd=project, check=False)


def run_results(project: Path) -> dict[str, tuple[str, int | None]]:
    data = json.loads((project / "target" / "run_results.json").read_text())
    out: dict[str, tuple[str, int | None]] = {}
    for r in data["results"]:
        out[r["unique_id"]] = (r["status"], r.get("failures"))
    return out


def matching(results: dict[str, tuple[str, int | None]], name: str) -> list[tuple[str, int | None]]:
    return [v for k, v in results.items() if k.startswith("test.") and name in k.split(".")[2]]


def bronze_row(
    key: str,
    fy: str,
    load_id: str,
    complete: bool,
    supplier: str,
    amount: str,
    method: str = "Check",
    account: str = "OFFICE SUPPLIES",
) -> tuple:
    values = dict.fromkeys(BRONZE_COLUMNS)
    values.update(
        payment_date=f"{fy}-06-15T00:00:00.000",
        fiscal_year=fy,
        fiscal_period="6",
        fund_code="100",
        fund_name="GENERAL FUND",
        department_code="10",
        department_name="SYNTHETIC DEPARTMENT",
        account_code="5000",
        account_name=account,
        supplier_name=supplier,
        amount=amount,
        payment_method=method,
        payment_number="CHK" + key[-4:],
        payment_status="Paid",
        primary_key=key,
    )
    return tuple(values[c] for c in BRONZE_COLUMNS) + (
        "4htu-nawa",
        complete,
        load_id,
        "dlt-" + key,
    )


def load_fixture() -> None:
    conn = connect()
    cur = conn.cursor()
    for schema in ("bronze", "silver", "gold", "reference"):
        cur.execute(f"drop schema if exists {schema} cascade")
        cur.execute(f"create schema {schema}")
    cur.execute(
        "create table bronze.ramsey_expenditures ("
        + ", ".join(f"{c} text" for c in BRONZE_COLUMNS)
        + ", source_document_id text, ingested_at timestamp, is_complete_fy_load boolean,"
        " _dlt_load_id text, _dlt_id text)"
    )
    for role in ("ml_grp_api_ro", "ml_api_ro"):
        cur.execute(
            "do $$ begin if not exists (select 1 from pg_roles where rolname = "
            f"'{role}') then create role {role} nologin; end if; end $$"
        )
    rows = [
        # FY2025: superseded complete load L1, selected complete load L2, ignored sample load L3.
        bronze_row("SYN-2501", "2025", "L1", True, "SYNTHETIC VENDOR LLC", "100.00"),
        bronze_row("SYN-2502", "2025", "L1", True, "SYNTHETIC PERSON ALPHA", "50.00"),
        bronze_row("SYN-2599", "2025", "L1", True, "SYNTHETIC VENDOR LLC", "7.00"),
        bronze_row("SYN-2501", "2025", "L2", True, "SYNTHETIC VENDOR LLC", "110.00"),
        bronze_row("SYN-2502", "2025", "L2", True, "SYNTHETIC PERSON ALPHA", "55.00"),
        bronze_row(
            "SYN-2503",
            "2025",
            "L2",
            True,
            "Payroll",
            "1000.00",
            "Payroll",
            "SALARIES PERMANENT",
        ),
        bronze_row(
            "SYN-2504",
            "2025",
            "L2",
            True,
            "Payroll",
            "-200.00",
            "Payroll",
            "DEFERRED COMPENSATION",
        ),
        bronze_row("SYN-2505", "2025", "L2", True, "Employee", "25.00"),
        bronze_row("SYN-2506", "2025", "L2", True, "JOURNAL ENTRY", "-10.00", "Journal Entry"),
        bronze_row("SYN-2507", "2025", "L2", True, "CITY OF SYNTHETIC", "300.00"),
        bronze_row("SYN-2501", "2025", "L3", False, "SYNTHETIC VENDOR LLC", "999.00"),
        # FY2024: one complete load.
        bronze_row("SYN-2401", "2024", "L4", True, "SYNTHETIC SUPPLY INC", "42.50"),
        bronze_row("SYN-2402", "2024", "L4", True, "SYNTHETIC PERSON BETA", "-12.25"),
    ]
    cols = BRONZE_COLUMNS + [
        "source_document_id",
        "is_complete_fy_load",
        "_dlt_load_id",
        "_dlt_id",
    ]
    cur.executemany(
        f"insert into bronze.ramsey_expenditures ({', '.join(cols)}, ingested_at)"
        f" values ({', '.join(['%s'] * len(cols))}, now() - interval '2 days')",
        rows,
    )
    conn.commit()
    conn.close()


def rebuild(project: Path) -> None:
    res = run_dbt(project, "build")
    assert res.returncode == 0, res.stdout[-4000:] + res.stderr[-2000:]


def _ensure_database() -> None:
    admin = psycopg.connect(
        host=PG["host"],
        port=PG["port"],
        user=PG["user"],
        password=PG["password"],
        dbname="postgres",
        autocommit=True,
    )
    try:
        with admin.cursor() as cur:
            cur.execute("select 1 from pg_database where datname = %s", (PG["dbname"],))
            if cur.fetchone() is None:
                cur.execute(f'create database "{PG["dbname"]}"')
    finally:
        admin.close()


@pytest.fixture(scope="session")
def project() -> Iterator[Path]:
    try:
        _ensure_database()
        conn = connect()
        conn.close()
    except Exception as exc:  # pragma: no cover - environment dependent
        pytest.skip(f"RC-04 scratch Postgres not reachable: {type(exc).__name__}")
    if not DBT.exists():
        pytest.skip("dbt executable not found")
    proj = prepare_project()
    load_fixture()
    rebuild(proj)
    yield proj


def execute(sql: str, params: tuple = ()) -> None:
    conn = connect()
    try:
        with conn.cursor() as cur:
            cur.execute(sql, params)
        conn.commit()
    finally:
        conn.close()


def failing_tests(project: Path, select: list[str] | None = None) -> dict[str, tuple[str, int | None]]:
    # Use build so tests run before on-run-end drops the retired gold.payment_public view.
    args = ["build"]
    if select:
        args += ["--select", *select]
    run_dbt(project, *args)
    return {k: v for k, v in run_results(project).items() if v[0] in ("fail", "error")}


def freshness_status(project: Path) -> str:
    run_dbt(project, "source", "freshness")
    data = json.loads((project / "target" / "sources.json").read_text())
    for r in data["results"]:
        if r["unique_id"].endswith("ramsey_expenditures"):
            return r["status"]
    raise AssertionError("freshness result missing")


def test_clean_baseline_passes(project: Path) -> None:
    bad = failing_tests(project)
    assert bad == {}, bad
    assert freshness_status(project) == "pass"


def test_deleted_row_detected_by_reconciliation(project: Path) -> None:
    execute(
        "delete from gold.transaction_public where transaction_id ="
        " (select transaction_id from silver.transaction where source_row_ref = 'SYN-2507')"
    )
    try:
        bad = failing_tests(project, [RECONCILE])
        hits = matching(bad, RECONCILE)
        assert hits and hits[0][0] == "fail", bad
    finally:
        rebuild(project)


def test_changed_amount_detected_by_reconciliation(project: Path) -> None:
    execute(
        "update gold.transaction_public set amount = amount + 0.01 where transaction_id ="
        " (select transaction_id from silver.transaction where source_row_ref = 'SYN-2501'"
        " and fiscal_year = 2025)"
    )
    try:
        bad = failing_tests(project, [RECONCILE])
        hits = matching(bad, RECONCILE)
        assert hits and hits[0][0] == "fail", bad
    finally:
        rebuild(project)


def test_unmasked_individual_detected_by_masking_tests(project: Path) -> None:
    execute(
        "update gold.transaction_public g set is_masked = false, payee_name = t.payee_raw"
        " from silver.transaction t where t.transaction_id = g.transaction_id"
        " and t.source_row_ref = 'SYN-2502' and g.fiscal_year = 2025"
    )
    try:
        bad = failing_tests(project, MASKING_TESTS)
        caught = [name for name in MASKING_TESTS if any(v[0] == "fail" for v in matching(bad, name.split(".")[-1]))]
        assert caught, bad
    finally:
        rebuild(project)


def set_load_age(days: int) -> None:
    execute(
        "update bronze.ramsey_expenditures set ingested_at = now() - make_interval(days => %s)",
        (days,),
    )


def test_stale_load_warns_after_35_days(project: Path) -> None:
    try:
        set_load_age(36)
        assert freshness_status(project) == "warn"
    finally:
        set_load_age(2)


def test_stale_load_errors_after_45_days(project: Path) -> None:
    try:
        set_load_age(46)
        assert freshness_status(project) == "error"
    finally:
        set_load_age(2)


def test_sample_load_does_not_refresh_freshness(project: Path) -> None:
    """A recent sample load must not hide a stale complete load."""
    try:
        set_load_age(50)
        execute(
            "insert into bronze.ramsey_expenditures (primary_key, fiscal_year, amount, payment_date,"
            " supplier_name, payment_method, source_document_id, ingested_at, is_complete_fy_load,"
            " _dlt_load_id, _dlt_id) values ('SYN-SAMPLE', '2025', '1.00', '2025-06-15T00:00:00.000',"
            " 'SYNTHETIC VENDOR LLC', 'Check', '4htu-nawa', now(), false, 'L9', 'dlt-sample')"
        )
        assert freshness_status(project) == "error"
    finally:
        execute("delete from bronze.ramsey_expenditures where primary_key = 'SYN-SAMPLE'")
        set_load_age(2)
