"""Resilience: one retry on temporary DB errors, 503 gold_rebuilding / database_unavailable
with Retry-After, missing gold table, request ids, and log redaction."""

import logging
import os

import app.main as main
import psycopg
import pytest
from fastapi.testclient import TestClient

DSN = os.environ.get("ML_API_DSN", "postgresql://ml_api_ro:local-test-only@127.0.0.1:55433/ml_api_test")
PASSWORD = "local-test-only"
PAYEE_PROBE = "Zzyzx Secret Payee Name"


def client():
    os.environ["ML_API_DSN"] = DSN
    main.app.state.cols = None
    return TestClient(main.app, raise_server_exceptions=False)


@pytest.fixture(autouse=True)
def no_sleep(monkeypatch):
    monkeypatch.setattr(main.time, "sleep", lambda s: None)


class SerializationFailure(psycopg.errors.SerializationFailure):
    pass


def fail_n_times(monkeypatch, n, exc_factory):
    """Make the pool's query fail the first n times with exc_factory(), then work."""
    real = psycopg.Connection.execute
    state = {"left": n, "calls": 0}

    def wrapper(self, query, params=None, **kw):
        if isinstance(query, str) and "FROM gold.transaction_public" in query and "information_schema" not in query:
            state["calls"] += 1
            if state["left"] > 0:
                state["left"] -= 1
                raise exc_factory()
        return real(self, query, params, **kw)

    monkeypatch.setattr(psycopg.Connection, "execute", wrapper)
    return state


def test_temporary_error_succeeds_on_retry(monkeypatch):
    state = fail_n_times(monkeypatch, 1, lambda: SerializationFailure("simulated"))
    with client() as c:
        r = c.get("/v1/transactions", params={"limit": 3})
    assert r.status_code == 200, r.text
    assert len(r.json()["data"]) == 3
    assert state["calls"] == 2
    assert r.headers.get("X-Request-Id")


def test_connection_failure_succeeds_on_retry(monkeypatch):
    state = fail_n_times(monkeypatch, 1, lambda: psycopg.OperationalError("connection failed"))
    with client() as c:
        r = c.get("/v1/transactions")
    assert r.status_code == 200
    assert state["calls"] == 2


def test_persistent_temporary_error_returns_503_with_retry_after(monkeypatch):
    state = fail_n_times(monkeypatch, 99, lambda: psycopg.OperationalError("connection failed"))
    with client() as c:
        r = c.get("/v1/transactions")
    assert r.status_code == 503
    assert r.json()["error"]["code"] == "database_unavailable"
    assert r.headers["Retry-After"] == "30"
    assert r.json()["error"]["request_id"] == r.headers["X-Request-Id"]
    assert state["calls"] == 2  # original + one retry, no more


def test_persistent_undefined_table_returns_gold_rebuilding(monkeypatch):
    fail_n_times(monkeypatch, 99, lambda: psycopg.errors.UndefinedTable("relation does not exist"))
    with client() as c:
        r = c.get("/v1/transactions")
    assert r.status_code == 503
    assert r.json()["error"]["code"] == "gold_rebuilding"
    assert r.headers["Retry-After"] == "30"


def test_query_bug_is_not_retried(monkeypatch):
    state = fail_n_times(monkeypatch, 99, lambda: psycopg.errors.UndefinedColumn("column x does not exist"))
    with client() as c:
        r = c.get("/v1/transactions")
    assert r.status_code == 500
    assert state["calls"] == 1
    assert "Retry-After" not in r.headers


def test_validation_error_is_not_retried():
    with client() as c:
        r = c.get("/v1/transactions", params={"limit": 0})
    assert r.status_code == 422
    assert r.headers.get("X-Request-Id")


def test_missing_gold_table_returns_gold_rebuilding():
    import subprocess

    su = ["psql", "-h", "127.0.0.1", "-p", "55433", "-U", "box", "-v", "ON_ERROR_STOP=1", "-q"]
    subprocess.run(
        su
        + [
            "-d",
            "postgres",
            "-c",
            "DROP DATABASE IF EXISTS ml_api_nogold",
            "-c",
            "CREATE DATABASE ml_api_nogold TEMPLATE ml_api_test",
        ],
        check=True,
    )
    subprocess.run(su + ["-d", "ml_api_nogold", "-c", "DROP TABLE gold.transaction_public"], check=True)
    try:
        os.environ["ML_API_DSN"] = "postgresql://ml_api_ro:local-test-only@127.0.0.1:55433/ml_api_nogold"
        main.app.state.cols = None
        with TestClient(main.app, raise_server_exceptions=False) as c:
            r = c.get("/v1/transactions")
        assert r.status_code == 503, r.text
        assert r.json()["error"]["code"] == "gold_rebuilding"
        assert r.headers["Retry-After"] == "30"
    finally:
        subprocess.run(su + ["-d", "postgres", "-c", "DROP DATABASE IF EXISTS ml_api_nogold"], check=True)


def test_logs_never_contain_dsn_password_or_payee(monkeypatch, caplog):
    caplog.set_level(logging.DEBUG)
    with client() as c:
        ok = c.get("/v1/transactions", params={"payee": PAYEE_PROBE})
        assert ok.status_code == 200
    fail_n_times(
        monkeypatch,
        99,
        lambda: psycopg.OperationalError(f"connection to server failed: {DSN} password={PASSWORD} payee={PAYEE_PROBE}"),
    )
    with client() as c:
        bad = c.get("/v1/transactions", params={"payee": PAYEE_PROBE})
    assert bad.status_code == 503
    # Server-side records only; httpx is the test client and logs the URL it sends.
    server = [r for r in caplog.records if not r.name.startswith(("httpx", "httpcore", "asyncio"))]
    text = "\n".join(r.getMessage() for r in server)
    assert "db_error" in text and "OperationalError" in text
    # uvicorn access log: query string stripped
    rec = logging.LogRecord(
        "uvicorn.access",
        logging.INFO,
        __file__,
        1,
        '%s - "%s %s HTTP/%s" %d',
        ("127.0.0.1:1", "GET", "/v1/transactions?payee=" + PAYEE_PROBE.replace(" ", "+"), "1.1", 200),
        None,
    )
    for f in logging.getLogger("uvicorn.access").filters:
        if isinstance(f, main.StripQueryString):
            f.filter(rec)
    assert PAYEE_PROBE.split()[0] not in rec.getMessage() and "/v1/transactions" in rec.getMessage()
    for secret in (PASSWORD, PAYEE_PROBE, "Zzyzx", DSN, "postgresql://", "local-test-only"):
        assert secret not in text, secret
        assert secret not in bad.text
