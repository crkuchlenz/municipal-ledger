"""Keyset predicate across the dated/undated boundary, scalar vs UNION ALL filters, 57014 retry."""

from typing import Any

import app.main as main
import psycopg
import pytest
from test_api import ALL, DSN, make_client

COLS = {
    "transaction_type",
    "payroll_component",
    "payee_type",
    "payee_address",
    "invoice_number",
    "is_sensitive_context",
}


def walk(c, limit, params=None):
    seen, cursor, pages = [], None, 0
    while True:
        p = list(params) if isinstance(params, list) else list((params or {}).items())
        p.append(("limit", limit))
        if cursor:
            p.append(("cursor", cursor))
        r = c.get("/v1/transactions", params=p)
        assert r.status_code == 200, r.text
        j = r.json()
        seen += [x["transaction_id"] for x in j["data"]]
        cursor = j["pagination"]["next_cursor"]
        pages += 1
        if not j["pagination"]["has_more"] or not cursor:
            return seen
        assert pages < 60


@pytest.fixture()
def c():
    with make_client(DSN) as client:
        yield client


@pytest.mark.parametrize("limit", [1, 2, 3, 4])
def test_walk_including_null_dates_no_gaps_or_duplicates(c, limit):
    seen = walk(c, limit)
    assert seen == ALL
    assert len(set(seen)) == len(seen)


def test_page_boundary_from_last_dated_to_first_undated(c):
    # t11 is the last dated row; t10, t09 are undated.
    i = ALL.index("t11")
    for limit in (1, 2, 3):
        # walk until we've consumed everything up to t11, then check the next page starts at t10
        cursor: str | None = None
        got: list[str] = []
        while len(got) <= i:
            p: dict[str, Any] = {"limit": limit}
            if cursor:
                p["cursor"] = cursor
            j = c.get("/v1/transactions", params=p).json()
            got += [x["transaction_id"] for x in j["data"]]
            cursor = j["pagination"]["next_cursor"]
        if got[i] == "t11" and len(got) == i + 1:
            j = c.get("/v1/transactions", params={"limit": limit, "cursor": cursor}).json()
            assert j["data"][0]["transaction_id"] == "t10", (limit, got)
            assert j["data"][0]["transaction_date"] is None


def test_cursor_on_undated_row(c):
    # page of size 1 starting at t10 -> next is t09
    seen, cursor = [], None
    while True:
        p = {"limit": 1}
        if cursor:
            p["cursor"] = cursor
        j = c.get("/v1/transactions", params=p).json()
        seen += [x["transaction_id"] for x in j["data"]]
        cursor = j["pagination"]["next_cursor"]
        if seen[-1] == "t10":
            break
    j = c.get("/v1/transactions", params={"limit": 1, "cursor": cursor}).json()
    assert [x["transaction_id"] for x in j["data"]] == ["t09"]


def test_dated_cursor_predicate_includes_undated_group():
    sql, params = main.build_query({}, (__import__("datetime").date(2026, 3, 1), "t24"), 10, COLS)
    assert "(transaction_date IS NULL) = true" in sql
    assert "UNION ALL" in sql
    sql, _ = main.build_query({}, (None, "t10"), 10, COLS)
    assert "(transaction_date IS NULL) = true" in sql and "transaction_id < %(c_id)s" in sql
    assert "UNION ALL" not in sql


def test_single_value_filters_use_scalar_equality():
    sql, params = main.build_query({"fiscal_year": [2024], "transaction_type": ["payroll"]}, None, 10, COLS)
    assert "fiscal_year = %(fiscal_year)s" in sql and "transaction_type = %(transaction_type)s" in sql
    assert "= ANY(%(fiscal_years)s)" not in sql and "= ANY(%(types)s)" not in sql


def test_multi_value_filter_uses_union_all():
    sql, params = main.build_query({"transaction_type": ["payroll", "journal_entry"]}, None, 10, COLS)
    assert sql.count("UNION ALL") == 1
    assert "transaction_type = %(split_0)s" in sql and "transaction_type = %(split_1)s" in sql
    sql, params = main.build_query({"fiscal_year": [2024, 2025, 2026]}, None, 10, COLS)
    assert sql.count("UNION ALL") == 2 and "fiscal_year = %(split_2)s" in sql


def test_both_multi_value_fallback_splits_on_type():
    sql, params = main.build_query(
        {"fiscal_year": [2024, 2025], "transaction_type": ["payroll", "payment"]}, None, 10, COLS
    )
    assert sql.count("UNION ALL") == 1
    assert "transaction_type = %(split_0)s" in sql
    assert "fiscal_year = ANY(%(fiscal_years)s)" in sql


def test_multi_value_results_match_union_of_singles(c):
    both = walk(c, 3, [("transaction_type", "payroll"), ("transaction_type", "journal_entry")])
    a = walk(c, 100, {"transaction_type": "payroll"})
    b = walk(c, 100, {"transaction_type": "journal_entry"})
    assert set(both) == set(a) | set(b) and len(both) == len(set(both))
    fy = walk(c, 2, [("fiscal_year", 2025), ("fiscal_year", 2026)])
    assert fy == ALL  # fixture has only FY 2025 and 2026
    assert walk(c, 2, {"fiscal_year": 2025}) == ["t11"]


class QueryCanceled(psycopg.errors.QueryCanceled):
    pass


def _fail(monkeypatch, n):
    real = psycopg.Connection.execute
    state = {"left": n, "calls": 0}

    def wrapper(self, query, params=None, **kw):
        if isinstance(query, str) and "FROM gold.transaction_public" in query and "information_schema" not in query:
            state["calls"] += 1
            if state["left"] > 0:
                state["left"] -= 1
                raise QueryCanceled("canceling statement due to statement timeout")
        return real(self, query, params, **kw)

    monkeypatch.setattr(psycopg.Connection, "execute", wrapper)
    return state


@pytest.fixture(autouse=True)
def no_sleep(monkeypatch):
    monkeypatch.setattr(main.time, "sleep", lambda s: None)


def test_57014_succeeds_on_retry(monkeypatch):
    st = _fail(monkeypatch, 1)
    with make_client(DSN) as c:
        r = c.get("/v1/transactions")
    assert r.status_code == 200 and st["calls"] == 2


def test_57014_twice_returns_gold_rebuilding_after_one_retry(monkeypatch):
    st = _fail(monkeypatch, 99)
    with make_client(DSN) as c:
        r = c.get("/v1/transactions")
    assert r.status_code == 503
    assert r.json()["error"]["code"] == "gold_rebuilding"
    assert r.headers["Retry-After"] == "30"
    assert st["calls"] == 2  # exactly one retry


# ------------------------------------------------------------ transaction handling (Platform: idle_in_transaction_session_timeout=5s)
def test_pooled_connections_are_autocommit_and_idle_between_requests():
    with make_client(DSN) as c:
        assert c.get("/v1/transactions").status_code == 200
        pool = main.app.state.pool
        with pool.connection() as conn:
            assert conn.autocommit is True
            conn.execute("SELECT 1")
            assert conn.info.transaction_status == psycopg.pq.TransactionStatus.IDLE
            assert (
                conn.execute("SHOW default_transaction_read_only").fetchone()["default_transaction_read_only"] == "on"
            )
            assert conn.execute("SHOW statement_timeout").fetchone()["statement_timeout"] == "15s"
            assert conn.execute("SHOW random_page_cost").fetchone()["random_page_cost"] == "1.1"
        assert c.get("/v1/transactions", params={"payee": "office"}).status_code == 200
    with psycopg.connect("postgresql://box@127.0.0.1:55433/ml_api_test") as s:
        states = [r[0] for r in s.execute("SELECT state FROM pg_stat_activity WHERE usename = 'ml_api_ro'").fetchall()]
    assert not any(st and st.startswith("idle in transaction") for st in states), states


def test_connection_killed_between_requests_is_retried_and_discarded():
    with make_client(DSN) as c:
        assert c.get("/v1/transactions").status_code == 200
        with psycopg.connect("postgresql://box@127.0.0.1:55433/ml_api_test", autocommit=True) as s:
            s.execute(
                "SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE usename = 'ml_api_ro' AND pid <> pg_backend_pid()"
            )
        r = c.get("/v1/transactions")
        assert r.status_code == 200, r.text


def test_idle_in_transaction_timeout_is_retryable_and_rebuilding():
    exc = psycopg.errors.IdleInTransactionSessionTimeout("terminating connection due to idle-in-transaction timeout")
    assert exc.sqlstate == "25P03"
    assert main.is_retryable(exc)


def test_fixture_guard_is_first_and_rejects_other_databases():
    import pathlib
    import subprocess

    here = pathlib.Path(__file__).parent
    seed = (here / "seed_fixture.sql").read_text()
    assert seed.index("$guard$") < seed.index("DROP DATABASE IF EXISTS") < seed.index("DROP SCHEMA")
    contract = (here / "make_contract_db.sql").read_text()
    assert contract.index("$guard$") < contract.index("DROP DATABASE IF EXISTS")
    base = ["psql", "-X", "-h", "127.0.0.1", "-p", "55433", "-U", "box", "-v", "ON_ERROR_STOP=1", "-q"]
    for db in ("postgres", "ml_api_alias", "ml_api_notype"):
        r = subprocess.run(base + ["-d", db, "-f", str(here / "seed_fixture.sql")], capture_output=True, text=True)
        assert r.returncode != 0 and "may only run against ml_api_test" in r.stderr, (db, r.stderr)
