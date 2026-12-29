"""Parquet export round trip: gate, snapshot, types, masking, manifest, SHA-256 and atomic swap."""

import datetime as dt
import hashlib
import json
import os
from decimal import Decimal
from pathlib import Path

import export_parquet as ex
import psycopg
import pyarrow as pa
import pyarrow.parquet as pq
import pytest
from app import masking
from psycopg.rows import dict_row

DSN = os.environ.get("ML_API_DSN", "postgresql://ml_api_ro:local-test-only@127.0.0.1:55433/ml_api_test")
ADMIN_DSN = os.environ.get("ML_API_ADMIN_DSN", "postgresql://postgres@127.0.0.1:55433/ml_api_test")
CONTRACT = ex.load_contract()
PARQUET_COLUMNS = ex.parquet_columns(CONTRACT)

EXTRA_ROWS = [
    # id, date, fy, name, payee_type, is_masked, payee_id, alias, address, amount, type, component, sensitive, description
    (
        "x01",
        "2025-06-01",
        2025,
        "Garnish Leak",
        "individual",
        False,
        "p-g",
        "a-g",
        "9 St",
        Decimal("-123.45"),
        "payroll",
        "garnishment",
        False,
        "Garnishment",
    ),
    (
        "x02",
        "2025-06-02",
        2025,
        "Other Leak",
        "organization",
        False,
        "p-o",
        "a-o",
        None,
        Decimal("10.10"),
        "payroll",
        "other",
        False,
        "Other component",
    ),
    (
        "x03",
        None,
        None,
        "No Year Vendor",
        "organization",
        False,
        "p-n",
        "a-n",
        None,
        Decimal("0.01"),
        "payment",
        None,
        False,
        "No fiscal year",
    ),
    (
        "x04",
        "2025-06-03",
        2025,
        "Big Vendor",
        "organization",
        False,
        "p-b",
        "a-b",
        None,
        Decimal("999999999999.99"),
        "payment",
        None,
        True,
        "should be nulled",
    ),
]


@pytest.fixture(autouse=True)
def _dsn(monkeypatch):
    monkeypatch.setenv("ML_API_DSN", DSN)


@pytest.fixture()
def extra_rows():
    with psycopg.connect(ADMIN_DSN, autocommit=True) as conn:
        for tid, d, fy, name, ptype, masked, pid, alias, addr, amount, ttype, comp, sens, desc in EXTRA_ROWS:
            conn.execute(
                "INSERT INTO gold.transaction_public (transaction_id, government_unit_id, government_unit_name, "
                "government_unit_type, transaction_date, fiscal_year, payee_name, payee_type, is_masked, payee_id, "
                "payee_alias_id, payee_address, amount, currency, description, transaction_type, payroll_component, "
                "is_sensitive_context, source_document_id) VALUES (%s, 'mn-ramsey-county', 'Ramsey County', 'county', "
                "%s, %s, %s, %s, %s, %s, %s, %s, %s, 'USD', %s, %s, %s, %s, '4htu-nawa')",
                (tid, d, fy, name, ptype, masked, pid, alias, addr, amount, desc, ttype, comp, sens),
            )
    yield
    with psycopg.connect(ADMIN_DSN, autocommit=True) as conn:
        conn.execute("DELETE FROM gold.transaction_public WHERE transaction_id LIKE 'x%'")


def gold_expectations():
    with psycopg.connect(ADMIN_DSN, row_factory=dict_row) as conn:
        rows = conn.execute("SELECT * FROM gold.transaction_public").fetchall()
    by_fy: dict[int | None, dict] = {}
    for r in rows:
        b = by_fy.setdefault(r["fiscal_year"], {"rows": 0, "sum": Decimal("0.00")})
        b["rows"] += 1
        if r["amount"] is not None:
            b["sum"] += r["amount"]
    return rows, by_fy


def write_status(path: Path, **overrides) -> Path:
    _, by_fy = gold_expectations()
    fys = sorted({fy for fy in by_fy if fy is not None})
    status = {
        "schema": "ml-build-status-v1",
        "status": "verified",
        "dbt_build": {"status": "success"},
        "privacy_checks": {"status": "passed"},
        "contract_version": "1",
        "source": "gold.transaction_public",
        "load_identifiers": {"dbt_invocation_id": "test-invocation", "dlt_load_ids": ["1700000000.0"]},
        "fiscal_years": [{"fiscal_year": fy, "complete": True} for fy in fys],
        "gold": {
            "row_count": sum(b["rows"] for b in by_fy.values()),
            "amount_sum": f"{sum((b['sum'] for b in by_fy.values()), Decimal('0.00')):.2f}",
        },
    }
    status.update(overrides)
    path.write_text(json.dumps(status))
    return path


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def run_cli(*args: str) -> int:
    return ex.main(list(args))


# ------------------------------------------------------------ gate
@pytest.mark.parametrize(
    "overrides",
    [
        {"status": "failed"},
        {"status": None},
        {"dbt_build": {"status": "error"}},
        {"privacy_checks": "failed"},
        {"contract_version": "2"},
        {"fiscal_years": [{"fiscal_year": 2026, "complete": False}]},
        {"fiscal_years": []},
    ],
)
def test_gate_rejects(tmp_path, overrides):
    status = write_status(tmp_path / "status.json", **overrides)
    out = tmp_path / "ramsey"
    with pytest.raises(ex.GateRejected):
        ex.export(DSN, status, out)
    assert not out.exists()
    assert run_cli("--build-status", str(status), "--output", str(out)) == ex.EXIT_GATE_REJECTED
    assert not out.exists()


def test_gate_missing_or_invalid_file(tmp_path):
    with pytest.raises(ex.GateRejected):
        ex.check_build_status(tmp_path / "nope.json", CONTRACT)
    bad = tmp_path / "bad.json"
    bad.write_text("{not json")
    with pytest.raises(ex.GateRejected):
        ex.check_build_status(bad, CONTRACT)


def test_gate_accepts_verified_and_alias_flag(tmp_path, monkeypatch, extra_rows):
    status = write_status(tmp_path / "status.json", status="passed")
    monkeypatch.setenv("ML_API_DSN", DSN)
    out = tmp_path / "ramsey"
    assert run_cli("--build-manifest", str(status), "--output", str(out)) == ex.EXIT_OK
    assert (out / "manifest.json").is_file()


def test_gate_requires_dsn(tmp_path, monkeypatch):
    status = write_status(tmp_path / "status.json")
    monkeypatch.delenv("ML_API_DSN", raising=False)
    assert run_cli("--build-status", str(status), "--output", str(tmp_path / "ramsey")) == ex.EXIT_FAILED


# ------------------------------------------------------------ round trip
def test_round_trip_types_counts_sums_and_checksums(tmp_path, extra_rows):
    status = write_status(tmp_path / "status.json")
    out = tmp_path / "ramsey"
    manifest = ex.export(DSN, status, out, now=dt.datetime(2026, 12, 29, 3, 0, tzinfo=dt.UTC))
    rows, by_fy = gold_expectations()

    on_disk = json.loads((out / "manifest.json").read_text())
    assert on_disk == manifest
    assert manifest["contract_version"] == "1"
    assert manifest["source"] == "gold.transaction_public"
    assert manifest["exported_at"] == "2026-12-29T03:00:00Z"
    assert manifest["load_identifiers"]["dbt_invocation_id"] == "test-invocation"
    assert manifest["snapshot"]["isolation"] == "repeatable read"
    assert manifest["row_count"] == len(rows)
    assert manifest["omitted_columns"] == ["payee_alias_id"]
    assert manifest["columns"] == PARQUET_COLUMNS and len(PARQUET_COLUMNS) == 32

    parts = {p["fiscal_year"]: p for p in manifest["partitions"]}
    assert set(parts) == set(by_fy)
    assert None in parts and parts[None]["path"].startswith("fiscal_year=__null__/")
    total = Decimal("0.00")
    for fy, p in parts.items():
        path = out / p["path"]
        assert path.is_file()
        assert sha256(path) == p["sha256"]
        assert p["row_count"] == by_fy[fy]["rows"]
        assert p["amount_sum"] == f"{by_fy[fy]['sum']:.2f}"
        table = pq.read_table(path)
        schema = table.schema
        assert schema.field("amount").type == pa.decimal128(14, 2)
        assert schema.field("transaction_date").type == pa.date32()
        assert schema.field("fiscal_year").type == pa.int32()
        assert schema.field("fiscal_period").type == pa.int32()
        assert schema.field("is_masked").type == pa.bool_()
        assert schema.field("dq_flags").type == pa.list_(pa.string())
        assert schema.names == PARQUET_COLUMNS
        assert "payee_alias_id" not in schema.names and "payee_is_masked" not in schema.names
        for row in table.to_pylist():
            assert row["amount"] is None or isinstance(row["amount"], Decimal)
            assert row["transaction_date"] is None or isinstance(row["transaction_date"], dt.date)
        total += by_fy[fy]["sum"]
    assert manifest["amount_sum"] == f"{total:.2f}"
    assert parts[2025]["amount_sum"] == f"{by_fy[2025]['sum']:.2f}"
    assert ex.verify_published(out) == manifest
    assert run_cli("--build-status", str(status), "--output", str(out), "--verify-only") == ex.EXIT_OK
    # no temp dirs left behind
    assert sorted(p.name for p in tmp_path.iterdir()) == ["ramsey", "status.json"]


def test_parquet_values_match_gold_after_masking(tmp_path, extra_rows):
    status = write_status(tmp_path / "status.json")
    out = tmp_path / "ramsey"
    ex.export(DSN, status, out)
    gold, _ = gold_expectations()
    exported = {}
    for f in out.rglob("*.parquet"):
        for row in pq.read_table(f).to_pylist():
            exported[row["transaction_id"]] = row
    assert set(exported) == {g["transaction_id"] for g in gold}
    for g in gold:
        e = exported[g["transaction_id"]]
        assert e["amount"] == g["amount"]
        assert e["transaction_date"] == g["transaction_date"]
        expected = masking.mask_row(g)
        assert e["is_masked"] == expected["is_masked"], g["transaction_id"]
        assert e["payee_name"] == expected["payee_name"]
        assert e["description"] == expected["description"]
        assert masking.masking_violations(e) == []
    # gold left these unmasked; the second layer masks garnishment / other payroll components
    for tid in ("x01", "x02", "t26", "t27"):
        assert exported[tid]["is_masked"] is True and exported[tid]["payee_name"] == "Private individual"
        assert exported[tid]["payee_id"] is None
    assert exported["x04"]["description"] is None  # sensitive context
    assert exported["x04"]["amount"] == Decimal("999999999999.99")
    assert exported["t16"]["payee_name"] == "Alex Payroll Gross"  # named gross payroll stays visible
    assert exported["t24"]["payee_name"] == "Payroll"


def test_masked_rows_stay_masked_after_round_trip(tmp_path):
    status = write_status(tmp_path / "status.json")
    out = tmp_path / "ramsey"
    ex.export(DSN, status, out)
    masked = 0
    for f in out.rglob("*.parquet"):
        for row in pq.read_table(f).to_pylist():
            if row["transaction_id"] in {"t02", "t03", "t08", "t12", "t15", "t17", "t23", "t26", "t27", "t28"}:
                masked += 1
                assert row["is_masked"] is True and row["payee_name"] == "Private individual"
                assert row["payee_id"] is None and row["payee_address"] is None and row["description"] is None
    assert masked == 10


# ------------------------------------------------------------ reconciliation and privacy failures
def test_build_status_totals_mismatch_blocks_export(tmp_path):
    status = write_status(tmp_path / "status.json", gold={"row_count": 1, "amount_sum": "0.00"})
    out = tmp_path / "ramsey"
    with pytest.raises(ex.ExportError, match="row count"):
        ex.export(DSN, status, out)
    assert not out.exists()


def test_unlisted_fiscal_year_blocks_export(tmp_path):
    status = write_status(tmp_path / "status.json", fiscal_years=[{"fiscal_year": 1999, "complete": True}])
    with pytest.raises(ex.ExportError, match="fiscal years not listed"):
        ex.export(DSN, status, tmp_path / "ramsey")


def test_missing_contract_column_blocks_export(tmp_path):
    status = write_status(tmp_path / "status.json")
    with psycopg.connect(ADMIN_DSN, autocommit=True) as conn:
        conn.execute("ALTER TABLE gold.transaction_public RENAME COLUMN fiscal_period TO fiscal_period_x")
    try:
        with pytest.raises(ex.ExportError, match="missing contract columns"):
            ex.export(DSN, status, tmp_path / "ramsey")
    finally:
        with psycopg.connect(ADMIN_DSN, autocommit=True) as conn:
            conn.execute("ALTER TABLE gold.transaction_public RENAME COLUMN fiscal_period_x TO fiscal_period")
    assert not (tmp_path / "ramsey").exists()


# ------------------------------------------------------------ atomic swap
def _snapshot_dir(root: Path) -> dict[str, str]:
    return {p.relative_to(root).as_posix(): sha256(p) for p in sorted(root.rglob("*")) if p.is_file()}


def test_failed_verification_keeps_previous_export(tmp_path, monkeypatch):
    status = write_status(tmp_path / "status.json")
    out = tmp_path / "ramsey"
    ex.export(DSN, status, out)
    before = _snapshot_dir(out)

    def boom(*_a, **_k):
        raise ex.ExportError("verification failed (simulated)")

    monkeypatch.setattr(ex, "verify_export", boom)
    with pytest.raises(ex.ExportError):
        ex.export(DSN, status, out)
    assert _snapshot_dir(out) == before
    assert sorted(p.name for p in tmp_path.iterdir()) == ["ramsey", "status.json"]


def test_privacy_violation_keeps_previous_export(tmp_path, monkeypatch):
    status = write_status(tmp_path / "status.json")
    out = tmp_path / "ramsey"
    ex.export(DSN, status, out)
    before = _snapshot_dir(out)
    monkeypatch.setattr(ex.masking, "mask_row", lambda row: dict(row))  # guard disabled -> leak detected
    with psycopg.connect(ADMIN_DSN, autocommit=True) as conn:
        conn.execute("UPDATE gold.transaction_public SET payee_name = 'Leaky Name' WHERE transaction_id = 't03'")
    try:
        with pytest.raises(ex.PrivacyViolation):
            ex.export(DSN, status, out)
    finally:
        with psycopg.connect(ADMIN_DSN, autocommit=True) as conn:
            conn.execute("UPDATE gold.transaction_public SET payee_name = 'Jane Q Sample' WHERE transaction_id = 't03'")
    assert _snapshot_dir(out) == before


def test_successful_export_replaces_previous(tmp_path):
    status = write_status(tmp_path / "status.json")
    out = tmp_path / "ramsey"
    ex.export(DSN, status, out, now=dt.datetime(2026, 12, 1, tzinfo=dt.UTC))
    (out / "stale.txt").write_text("old")
    m2 = ex.export(DSN, status, out, now=dt.datetime(2026, 12, 2, tzinfo=dt.UTC))
    assert m2["exported_at"] == "2026-12-02T00:00:00Z"
    assert not (out / "stale.txt").exists()
    assert json.loads((out / "manifest.json").read_text())["exported_at"] == "2026-12-02T00:00:00Z"
    assert sorted(p.name for p in tmp_path.iterdir()) == ["ramsey", "status.json"]


def test_tampered_file_fails_verification(tmp_path):
    status = write_status(tmp_path / "status.json")
    out = tmp_path / "ramsey"
    manifest = ex.export(DSN, status, out)
    target = out / manifest["partitions"][0]["path"]
    target.write_bytes(target.read_bytes() + b"x")
    with pytest.raises(ex.ExportError, match="SHA-256"):
        ex.verify_published(out)


# ------------------------------------------------------------ snapshot and role limits
def test_export_uses_repeatable_read_snapshot_and_named_cursor(tmp_path, monkeypatch):
    status = write_status(tmp_path / "status.json")
    seen = {}
    real = ex.stream_gold

    def spy(conn, columns):
        seen["iso"] = conn.execute("SHOW transaction_isolation").fetchone()["transaction_isolation"]
        seen["ro"] = conn.execute("SHOW transaction_read_only").fetchone()["transaction_read_only"]
        seen["user"] = conn.execute("SELECT current_user AS u").fetchone()["u"]
        yield from real(conn, columns)

    monkeypatch.setattr(ex, "stream_gold", spy)
    ex.export(DSN, status, tmp_path / "ramsey")
    assert seen == {"iso": "repeatable read", "ro": "on", "user": "ml_api_ro"}


def test_export_completes_with_short_idle_in_transaction_timeout(tmp_path, monkeypatch):
    status = write_status(tmp_path / "status.json")
    with psycopg.connect(ADMIN_DSN, autocommit=True) as conn:
        conn.execute("ALTER ROLE ml_api_ro SET idle_in_transaction_session_timeout = '5s'")
    try:
        real_add = ex.PartitionWriter.add

        def slow_add(self, row):
            import time

            time.sleep(0.02)
            real_add(self, row)

        monkeypatch.setattr(ex.PartitionWriter, "add", slow_add)
        manifest = ex.export(DSN, status, tmp_path / "ramsey")
        assert manifest["row_count"] > 0
    finally:
        with psycopg.connect(ADMIN_DSN, autocommit=True) as conn:
            conn.execute("ALTER ROLE ml_api_ro SET idle_in_transaction_session_timeout = '5s'")


def test_api_role_reads_only_gold_transaction_public():
    with psycopg.connect(DSN, autocommit=True) as conn:
        row = conn.execute("SELECT count(*) FROM gold.transaction_public").fetchone()
        assert row is not None and row[0] > 0
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            conn.execute("SELECT 1 FROM information_schema.tables WHERE false")
            conn.execute("CREATE TABLE gold.ml_export_should_fail (x int)")
