"""Offline tests for ingestion/pipelines/ramsey_payments.py (RC-02).

No network: every Socrata call is served by an in-memory fake (``requests.Session.get`` is patched),
and a socket guard fails any test that tries to open a non-local connection.

Destination: Postgres, the operational default (ADR 0001). Connection settings come from
DESTINATION__POSTGRES__CREDENTIALS__* or the libpq PG* variables (CI sets PGHOST/PGPORT/...).
Without a reachable Postgres the module is skipped. Each test uses its own dlt state directory
and drops the ``bronze`` schema before and after.
"""

from __future__ import annotations

import os
import socket
import subprocess
import sys
from collections.abc import Iterator
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT))

from ingestion.pipelines import ramsey_payments as rp  # noqa: E402

CURRENT_FY = date.today().year


def _pg_settings() -> dict[str, str] | None:
    env = os.environ
    if env.get("DESTINATION__POSTGRES__CREDENTIALS"):
        return {}
    if all(env.get(f"DESTINATION__POSTGRES__CREDENTIALS__{k}") for k in ("HOST", "USERNAME", "DATABASE")):
        return {}
    if env.get("PGHOST") and env.get("PGUSER") and env.get("PGDATABASE"):
        mapping = {
            "HOST": env["PGHOST"],
            "PORT": env.get("PGPORT", "5432"),
            "USERNAME": env["PGUSER"],
            "PASSWORD": env.get("PGPASSWORD", ""),
            "DATABASE": env["PGDATABASE"],
        }
        return {f"DESTINATION__POSTGRES__CREDENTIALS__{k}": v for k, v in mapping.items()}
    return None


def _pg_connect() -> Any:
    import psycopg2

    env = os.environ
    if env.get("DESTINATION__POSTGRES__CREDENTIALS"):
        return psycopg2.connect(env["DESTINATION__POSTGRES__CREDENTIALS"])
    if env.get("DESTINATION__POSTGRES__CREDENTIALS__HOST"):
        return psycopg2.connect(
            host=env["DESTINATION__POSTGRES__CREDENTIALS__HOST"],
            port=env.get("DESTINATION__POSTGRES__CREDENTIALS__PORT", "5432"),
            user=env.get("DESTINATION__POSTGRES__CREDENTIALS__USERNAME"),
            password=env.get("DESTINATION__POSTGRES__CREDENTIALS__PASSWORD"),
            dbname=env.get("DESTINATION__POSTGRES__CREDENTIALS__DATABASE"),
        )
    return psycopg2.connect("")  # libpq PG* variables


@pytest.fixture(scope="module")
def pg_available() -> Iterator[None]:
    settings = _pg_settings()
    if settings is None:
        pytest.skip("no Postgres configured for Ramsey ingestion tests")
    saved = {k: os.environ.get(k) for k in settings}
    os.environ.update(settings)
    try:
        conn = _pg_connect()
        conn.close()
    except Exception as exc:  # pragma: no cover - environment dependent
        pytest.skip(f"Postgres not reachable: {type(exc).__name__}")
    yield
    for k, v in saved.items():
        if v is None:
            os.environ.pop(k, None)
        else:
            os.environ[k] = v


def _drop_bronze() -> None:
    conn = _pg_connect()
    conn.autocommit = True
    with conn.cursor() as cur:
        cur.execute("DROP SCHEMA IF EXISTS bronze CASCADE")
    conn.close()


def sql(query: str) -> list[tuple[Any, ...]]:
    conn = _pg_connect()
    try:
        with conn.cursor() as cur:
            cur.execute(query)
            return list(cur.fetchall())
    finally:
        conn.close()


class FakeResponse:
    def __init__(self, data: Any, status_code: int = 200) -> None:
        self._data = data
        self.status_code = status_code

    def json(self) -> Any:
        return self._data

    def raise_for_status(self) -> None:
        if self.status_code >= 400:
            raise rp.requests.HTTPError(f"HTTP {self.status_code}")


class FakeSocrata:
    """Serves /resource/4htu-nawa.json from in-memory rows, honouring $where/$limit/$offset and totals."""

    def __init__(self) -> None:
        self.data: dict[int, list[dict[str, Any]]] = {}
        self.fail_at_offset: dict[int, BaseException] = {}
        self.fail_offsets: dict[int, int] = {}
        self.transient: list[Any] = []  # exceptions or status codes raised/returned before succeeding
        self.calls: list[dict[str, Any]] = []
        self.headers_seen: list[dict[str, str]] = []

    def get(self, session: Any, url: str, params: dict[str, Any] | None = None, timeout: Any = None) -> FakeResponse:
        params = dict(params or {})
        assert url == rp.API_URL, url
        self.calls.append(params)
        self.headers_seen.append(dict(session.headers))
        if self.transient:
            item = self.transient.pop(0)
            if isinstance(item, BaseException):
                raise item
            return FakeResponse({"error": True}, int(item))
        if "$group" in params:
            out = []
            for fy in sorted(self.data):
                rows = self.data[fy]
                total = sum((Decimal(r["amount"]) for r in rows), Decimal("0"))
                out.append({"fiscal_year": str(fy), "n": str(len(rows)), "total": str(total)})
            return FakeResponse(out)
        fy = int(str(params["$where"]).split("=")[1])
        offset, limit = int(params["$offset"]), int(params["$limit"])
        if fy in self.fail_at_offset and offset >= self.fail_offsets.get(fy, 0):
            raise self.fail_at_offset[fy]
        rows = sorted(self.data.get(fy, []), key=lambda r: r["primary_key"])
        return FakeResponse([dict(r) for r in rows[offset : offset + limit]])


def make_rows(fy: int, keys: list[str], amount: str = "10.00") -> list[dict[str, Any]]:
    return [{"primary_key": k, "fiscal_year": str(fy), "amount": amount, "supplier_name": "Vendor"} for k in keys]


@pytest.fixture
def api(monkeypatch: pytest.MonkeyPatch, tmp_path: Path, pg_available: None) -> Iterator[FakeSocrata]:
    fake = FakeSocrata()
    monkeypatch.setattr(
        rp.requests.Session,
        "get",
        lambda self, url, params=None, timeout=None: fake.get(self, url, params, timeout),
    )
    monkeypatch.setattr(rp.time, "sleep", lambda s: None)
    monkeypatch.setattr(rp, "PAGE_SIZE", 2)
    monkeypatch.setattr(rp, "ROOT", tmp_path)  # lock file and dlt data dir inside tmp
    monkeypatch.setenv("DLT_DATA_DIR", str(tmp_path / ".dlt_data"))
    monkeypatch.delenv(rp.APP_TOKEN_ENV, raising=False)
    _drop_bronze()
    yield fake
    _drop_bronze()


@pytest.fixture(autouse=True)
def no_external_network(monkeypatch: pytest.MonkeyPatch) -> None:
    real_connect = socket.socket.connect

    def guarded(self: socket.socket, address: Any) -> Any:
        if isinstance(address, tuple) and address[0] not in ("127.0.0.1", "::1", "localhost"):
            raise AssertionError(f"network access blocked in tests: {address}")
        return real_connect(self, address)

    monkeypatch.setattr(socket.socket, "connect", guarded)


def pipeline(tmp_path: Path) -> Any:
    return rp.build_pipeline("postgres", pipelines_dir=str(tmp_path / "state"))


def run_main(*argv: str) -> None:
    """Run the CLI body without the process-wide lock (the lock is tested separately)."""
    rp.run(rp.parse_args(list(argv)))


# Silver selection rule (mirrors silver.int_fy_load_selected, ADR 0001):
# per FY keep the latest complete load (ingested_at, then _dlt_load_id); if the FY has no complete
# load, keep the latest row per primary_key and flag fy_load_complete = false.
SILVER_SQL = """
with complete as (
    select cast(fiscal_year as integer) fy, _dlt_load_id,
           row_number() over (partition by cast(fiscal_year as integer)
                              order by max(ingested_at) desc, _dlt_load_id desc) rn
    from bronze.ramsey_expenditures
    where is_complete_fy_load
    group by 1, 2
),
latest_complete as (select fy, _dlt_load_id from complete where rn = 1),
from_complete as (
    select cast(t.fiscal_year as integer) fy, t.primary_key, t.amount, t._dlt_load_id, true fy_load_complete
    from bronze.ramsey_expenditures t
    join latest_complete l on cast(t.fiscal_year as integer) = l.fy and t._dlt_load_id = l._dlt_load_id
),
fallback as (
    select fy, primary_key, amount, _dlt_load_id, false fy_load_complete from (
        select cast(t.fiscal_year as integer) fy, t.primary_key, t.amount, t._dlt_load_id,
               row_number() over (partition by cast(t.fiscal_year as integer), t.primary_key
                                  order by t.ingested_at desc, t._dlt_load_id desc) rn
        from bronze.ramsey_expenditures t
        where cast(t.fiscal_year as integer) not in (select fy from latest_complete)
    ) s where rn = 1
)
select fy, primary_key, amount, _dlt_load_id, fy_load_complete from from_complete
union all
select fy, primary_key, amount, _dlt_load_id, fy_load_complete from fallback
order by 1, 2
"""


def silver() -> list[tuple[Any, ...]]:
    return sql(SILVER_SQL)


def loads() -> list[tuple[Any, ...]]:
    return sql(
        "select _dlt_load_id, cast(fiscal_year as integer), count(*), bool_and(coalesce(is_complete_fy_load, false)) "
        "from bronze.ramsey_expenditures group by 1, 2 order by 1"
    )


def test_source_columns_contract() -> None:
    assert len(rp.SOURCE_COLUMNS) == 41
    assert len(set(rp.SOURCE_COLUMNS)) == 41
    assert set(rp.EXTRA_COLUMNS) == {"source_document_id", "ingested_at", "is_complete_fy_load"}
    assert rp.PAGE_SIZE == 1000
    assert rp.SLEEP_SECONDS == 1.5
    assert rp.USER_AGENT == "MunicipalLedger-PoC (+https://municipalledger.org)"
    assert rp.parse_args([]).destination == "postgres"


def test_headers_user_agent_and_optional_app_token(
    api: FakeSocrata, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    api.data[2020] = make_rows(2020, ["a"])
    rp.load_fy(pipeline(tmp_path), 2020, 0)
    assert api.headers_seen[0]["User-Agent"] == rp.USER_AGENT
    assert "X-App-Token" not in api.headers_seen[0]
    monkeypatch.setenv(rp.APP_TOKEN_ENV, "dummy-token-for-test")
    rp.load_fy(pipeline(tmp_path), 2020, 0)
    assert api.headers_seen[-1]["X-App-Token"] == "dummy-token-for-test"


def test_all_41_columns_land_as_text_and_missing_fields_are_null(api: FakeSocrata, tmp_path: Path) -> None:
    api.data[2020] = make_rows(2020, ["a"])  # only 4 source fields present, as SODA omits nulls
    rp.load_fy(pipeline(tmp_path), 2020, 0)
    cols = dict(
        sql(
            "select column_name, data_type from information_schema.columns "
            "where table_schema = 'bronze' and table_name = 'ramsey_expenditures'"
        )
    )
    for c in rp.SOURCE_COLUMNS:
        assert cols[c] in ("character varying", "text"), (c, cols[c])
    assert cols["is_complete_fy_load"] == "boolean"
    assert {"source_document_id", "ingested_at", "_dlt_load_id", "_dlt_id"} <= set(cols)
    row = sql("select source_document_id, invoice_id, ingested_at is not null from bronze.ramsey_expenditures")
    assert row == [("4htu-nawa", None, True)]


def test_corrections_and_deletions_across_reloads(api: FakeSocrata, tmp_path: Path) -> None:
    p = pipeline(tmp_path)
    # First full load: a, b, c
    api.data[2020] = make_rows(2020, ["a", "b", "c"], amount="10.00")
    rp.load_fy(p, 2020, 0)
    # Source correction: b amount changes. Deletion: c disappears. New row: d.
    api.data[2020] = make_rows(2020, ["a", "d"], amount="10.00") + make_rows(2020, ["b"], amount="12.50")
    rp.load_fy(p, 2020, 0)

    history = loads()
    assert len(history) == 2, history  # append-only: both loads kept
    assert history[0][0] != history[1][0]  # distinct _dlt_load_id per reload
    assert [h[2] for h in history] == [3, 3]
    assert all(h[3] for h in history)  # both are complete full-year loads
    assert sql("select count(*) from bronze.ramsey_expenditures") == [(6,)]

    rows = silver()
    latest = history[1][0]
    assert [(r[1], r[2]) for r in rows] == [("a", "10.00"), ("b", "12.50"), ("d", "10.00")]  # c dropped, b corrected
    assert {r[3] for r in rows} == {latest}
    assert all(r[4] is True for r in rows)


def test_identical_reload_appends_history_but_silver_is_unchanged(api: FakeSocrata, tmp_path: Path) -> None:
    p = pipeline(tmp_path)
    api.data[2021] = make_rows(2021, ["a", "b", "c"])
    rp.load_fy(p, 2021, 0)
    before = [(r[0], r[1], r[2]) for r in silver()]
    rp.load_fy(p, 2021, 0)
    assert sql("select count(*) from bronze.ramsey_expenditures") == [(6,)]
    assert len({h[0] for h in loads()}) == 2
    assert [(r[0], r[1], r[2]) for r in silver()] == before


def test_interrupted_load_leaves_no_rows_and_no_complete_load(api: FakeSocrata, tmp_path: Path) -> None:
    p = pipeline(tmp_path)
    api.data[2020] = make_rows(2020, ["a", "b", "c"])
    rp.load_fy(p, 2020, 0)
    good = loads()

    # Reload fails on the second page (network error that persists past all retries).
    api.data[2020] = make_rows(2020, ["a", "b", "c", "d", "e"])
    api.fail_offsets[2020] = 2
    api.fail_at_offset[2020] = rp.requests.ConnectionError("connection dropped")
    with pytest.raises(Exception):  # noqa: B017 - dlt wraps the extraction error
        rp.load_fy(p, 2020, 0)

    assert loads() == good  # nothing from the interrupted extract landed
    assert sql("select count(*) from bronze.ramsey_expenditures where not is_complete_fy_load") == [(0,)]

    # A later successful reload is not polluted by the abandoned extract.
    api.fail_at_offset.clear()
    rp.load_fy(p, 2020, 0)
    after = loads()
    assert len(after) == 2
    assert sorted(r[1] for r in silver()) == ["a", "b", "c", "d", "e"]


def test_interrupted_first_load_creates_no_complete_load(api: FakeSocrata, tmp_path: Path) -> None:
    p = pipeline(tmp_path)
    api.data[2019] = make_rows(2019, ["a", "b", "c", "d"])
    api.fail_offsets[2019] = 2
    api.fail_at_offset[2019] = rp.requests.Timeout("read timed out")
    with pytest.raises(Exception):  # noqa: B017
        rp.load_fy(p, 2019, 0)
    tables = sql(
        "select count(*) from information_schema.tables "
        "where table_schema='bronze' and table_name='ramsey_expenditures'"
    )
    if tables != [(0,)]:
        assert sql("select count(*) from bronze.ramsey_expenditures") == [(0,)]
    assert rp.bronze_fy_totals(p) == {}


def test_limit_sample_is_marked_incomplete(api: FakeSocrata, tmp_path: Path) -> None:
    api.data[2025] = make_rows(2025, ["a", "b", "c", "d", "e"])
    run_main("--fiscal-year", "2025", "--limit", "3", "--destination", "postgres")
    rows = sql("select count(*), bool_or(is_complete_fy_load) from bronze.ramsey_expenditures")
    assert rows == [(3, False)]
    assert rp.bronze_fy_totals(pipeline(tmp_path)) == {}


def test_fy_with_only_samples_is_missing_for_check_closed_and_silver_falls_back(
    api: FakeSocrata, capsys: pytest.CaptureFixture[str]
) -> None:
    api.data[2020] = make_rows(2020, ["a", "b", "c"])
    api.data[CURRENT_FY] = make_rows(CURRENT_FY, ["z"])
    run_main("--fiscal-year", "2020", "--limit", "2", "--destination", "postgres")
    run_main("--fiscal-year", "2020", "--limit", "3", "--destination", "postgres")
    capsys.readouterr()

    run_main("--check-closed", "--dry-run", "--destination", "postgres")
    out = capsys.readouterr().out
    line = next(ln for ln in out.splitlines() if ln.strip().startswith("2020 "))
    assert "MISSING" in line
    assert "differing: [2020]" in out

    rows = silver()
    assert [(r[1], r[4]) for r in rows] == [("a", False), ("b", False), ("c", False)]  # fy_load_complete = false


def test_only_complete_full_year_loads_set_flag(api: FakeSocrata) -> None:
    api.data[2022] = make_rows(2022, ["a", "b", "c", "d"])
    run_main("--fiscal-year", "2022", "--limit", "2", "--destination", "postgres")  # sample
    run_main("--fiscal-year", "2022", "--allow-full", "--destination", "postgres")  # complete
    run_main("--fiscal-year", "2022", "--limit", "4", "--destination", "postgres")  # sample covering every row
    flags = sql("select is_complete_fy_load, count(*) from bronze.ramsey_expenditures group by 1 order by 1")
    assert flags == [(False, 6), (True, 4)]
    complete_loads = sql("select distinct _dlt_load_id from bronze.ramsey_expenditures where is_complete_fy_load")
    assert len(complete_loads) == 1
    # silver picks the complete load, not the later sample
    assert {r[3] for r in silver()} == {complete_loads[0][0]}


def test_whole_fy_load_requires_allow_full(api: FakeSocrata) -> None:
    api.data[CURRENT_FY] = make_rows(CURRENT_FY, ["a"])
    with pytest.raises(SystemExit, match="--allow-full"):
        run_main("--destination", "postgres")
    with pytest.raises(SystemExit, match="--allow-full"):
        run_main("--backfill", "--destination", "postgres")
    assert api.calls == []


def test_monthly_default_loads_current_and_prior_fy(api: FakeSocrata) -> None:
    api.data[CURRENT_FY - 1] = make_rows(CURRENT_FY - 1, ["p1"])
    api.data[CURRENT_FY] = make_rows(CURRENT_FY, ["c1", "c2"])
    run_main("--allow-full", "--destination", "postgres")
    assert sorted((h[1], h[2], h[3]) for h in loads()) == [(CURRENT_FY - 1, 1, True), (CURRENT_FY, 2, True)]
    assert len({h[0] for h in loads()}) == 2  # one load id per FY


def test_run_lock_blocks_second_run(api: FakeSocrata, tmp_path: Path) -> None:
    api.data[2025] = make_rows(2025, ["a"])
    holder = rp.acquire_lock(tmp_path / ".ramsey_payments.lock")
    try:
        env = dict(os.environ, PYTHONPATH=str(REPO_ROOT))
        proc = subprocess.run(
            [
                sys.executable,
                "-c",
                "from pathlib import Path; from ingestion.pipelines import ramsey_payments as rp; "
                f"rp.ROOT = Path({str(tmp_path)!r}); rp.main(['--fiscal-year', '2025', '--limit', '1'])",
            ],
            env=env,
            capture_output=True,
            text=True,
            timeout=120,
        )
    finally:
        holder.close()
    assert proc.returncode != 0
    assert "holds the lock" in (proc.stderr + proc.stdout)
    assert api.calls == []


@pytest.mark.parametrize(
    "failure",
    [
        rp.requests.ConnectionError("reset"),
        rp.requests.Timeout("timed out"),
        429,
        503,
    ],
)
def test_retry_on_transient_errors(api: FakeSocrata, tmp_path: Path, failure: Any) -> None:
    api.data[2020] = make_rows(2020, ["a", "b"])
    api.transient = [failure, failure]
    rp.load_fy(pipeline(tmp_path), 2020, 0)
    assert sql("select count(*), bool_and(is_complete_fy_load) from bronze.ramsey_expenditures") == [(2, True)]
    assert len(api.transient) == 0 and len(api.calls) >= 3  # both failures were retried, then the load succeeded


def test_retry_gives_up_after_max_attempts(api: FakeSocrata, tmp_path: Path) -> None:
    api.data[2020] = make_rows(2020, ["a"])
    api.transient = [rp.requests.Timeout("t")] * rp.MAX_ATTEMPTS
    with pytest.raises(Exception):  # noqa: B017
        rp.load_fy(pipeline(tmp_path), 2020, 0)
    assert len(api.calls) == rp.MAX_ATTEMPTS


def test_check_closed_dry_run_match_and_mismatch(
    api: FakeSocrata, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    p = pipeline(tmp_path)
    closed = CURRENT_FY - 2
    api.data[closed] = make_rows(closed, ["a", "b"], amount="5.00")
    api.data[CURRENT_FY] = make_rows(CURRENT_FY, ["z"])
    rp.load_fy(p, closed, 0)
    capsys.readouterr()

    run_main("--check-closed", "--dry-run", "--destination", "postgres")
    out = capsys.readouterr().out
    assert "match" in next(ln for ln in out.splitlines() if ln.strip().startswith(f"{closed} "))
    assert "all match, nothing to reload" in out

    # Source adds a row: count and sum differ.
    api.data[closed] = make_rows(closed, ["a", "b", "c"], amount="5.00")
    run_main("--check-closed", "--dry-run", "--destination", "postgres")
    out = capsys.readouterr().out
    assert "DIFF" in next(ln for ln in out.splitlines() if ln.strip().startswith(f"{closed} "))
    assert f"differing: [{closed}] (dry run: not reloaded)" in out
    assert len(loads()) == 1  # dry run never reloads

    # Without --allow-full, --check-closed falls back to a dry run.
    run_main("--check-closed", "--destination", "postgres")
    out = capsys.readouterr().out
    assert "running as --dry-run" in out
    assert len(loads()) == 1

    # With --allow-full the differing FY is reloaded as a new complete load.
    run_main("--check-closed", "--allow-full", "--destination", "postgres")
    history = loads()
    assert len(history) == 2 and history[1][2] == 3 and history[1][3]
    assert rp.bronze_fy_totals(p)[closed][1:] == (3, Decimal("15.00"))


def test_duckdb_destination_is_available_for_local_dev() -> None:
    assert "duckdb" in rp.DESTINATIONS
    assert rp.parse_args(["--destination", "duckdb"]).destination == "duckdb"
    with pytest.raises(SystemExit):
        rp.parse_args(["--destination", "sqlite"])
