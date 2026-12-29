import json
import statistics
import sys
import time
from typing import Any

import httpx
import psycopg

sys.path.insert(0, "smoke")
sys.path.insert(0, ".")
import app.main as m
from creds import load_dsn

base = "http://127.0.0.1:8000/v1/transactions"
dsn, pw = load_dsn()
out: dict[str, Any] = {"filters": [], "latency": []}
cl = httpx.Client(timeout=300)


def api_count(params):
    n = 0
    cur = None
    pages = 0
    while True:
        p = list(params) + [("limit", 1000)] + ([("cursor", cur)] if cur else [])
        r = cl.get(base, params=p)
        assert r.status_code == 200, r.text
        j = r.json()
        n += len(j["data"])
        pages += 1
        cur = j["pagination"]["next_cursor"]
        if not j["pagination"]["has_more"] or not cur:
            return n, pages


with psycopg.connect(dsn) as c:

    def sql(s, a=None):
        row = c.execute(s, a).fetchone()
        assert row is not None
        return row[0]

    checks = [
        (
            "fiscal_year=2024",
            [("fiscal_year", 2024)],
            "select count(*) from gold.transaction_public where fiscal_year = 2024",
        ),
        (
            "fiscal_year=2024&fiscal_year=2025",
            [("fiscal_year", 2024), ("fiscal_year", 2025)],
            "select count(*) from gold.transaction_public where fiscal_year in (2024, 2025)",
        ),
        (
            "transaction_type=payroll",
            [("transaction_type", "payroll")],
            "select count(*) from gold.transaction_public where transaction_type = 'payroll'",
        ),
        (
            "transaction_type=journal_entry",
            [("transaction_type", "journal_entry")],
            "select count(*) from gold.transaction_public where transaction_type = 'journal_entry'",
        ),
        (
            "transaction_type=payroll&transaction_type=journal_entry",
            [("transaction_type", "payroll"), ("transaction_type", "journal_entry")],
            "select count(*) from gold.transaction_public where transaction_type in ('payroll','journal_entry')",
        ),
        (
            "payee=county",
            [("payee", "county")],
            "select count(*) from gold.transaction_public where not <MASK> and payee_name ilike '%county%'",
        ),
        (
            "payee=paving",
            [("payee", "paving")],
            "select count(*) from gold.transaction_public where not <MASK> and payee_name ilike '%paving%'",
        ),
        (
            "payee=Payroll (aggregate rows)",
            [("payee", "Payroll")],
            "select count(*) from gold.transaction_public where not <MASK> and payee_name ilike '%payroll%'",
        ),
    ]
    cols = {
        r[0]
        for r in c.execute(
            "select column_name from information_schema.columns where table_schema='gold' and table_name='transaction_public'"
        )
    }
    mask = m.masked_sql(cols).replace("%(masked_name)s", "'Private individual'")
    for label, params, q in checks:
        exp = sql(q.replace("<MASK>", mask))
        got, pages = api_count(params)
        out["filters"].append(dict(query=label, api_count=got, sql_count=exp, match=got == exp, pages=pages))
        print(out["filters"][-1], flush=True)
    # invalid type
    r = cl.get(base, params={"transaction_type": "salary"})
    out["invalid_type_status"] = r.status_code
    # deep cursor: row at offset 1,500,000 in keyset order
    deep_row = c.execute(
        "select transaction_date, transaction_id from gold.transaction_public order by (transaction_date is null), transaction_date desc, transaction_id desc offset 1500000 limit 1"
    ).fetchone()
    assert deep_row is not None
    d, tid = deep_row

fp_none = m._fingerprint(
    {
        "government_unit": None,
        "date_from": None,
        "date_to": None,
        "amount_min": None,
        "amount_max": None,
        "payee": None,
        "fund": None,
        "department": None,
        "transaction_type": None,
        "fiscal_year": None,
    }
)
deep = m.encode_cursor(d, tid, fp_none)

queries: list[Any] = [
    ("first page, unfiltered (limit=100)", {"limit": 100}),
    ("fiscal_year=2024 (limit=100)", {"limit": 100, "fiscal_year": 2024}),
    ("transaction_type=payroll (limit=100)", {"limit": 100, "transaction_type": "payroll"}),
    ("payee=county (limit=100)", {"limit": 100, "payee": "county"}),
    (
        "government_unit + date range (limit=100)",
        {"limit": 100, "government_unit": "mn-ramsey-county", "date_from": "2024-01-01", "date_to": "2024-03-31"},
    ),
    ("amount range 10000..50000 (limit=100)", {"limit": 100, "amount_min": "10000", "amount_max": "50000"}),
    ("deep cursor page, after row 1,500,000 (limit=100)", {"limit": 100, "cursor": deep}),
]
N = 60
for label, params in queries:
    for _ in range(3):
        cl.get(base, params=params)
    ts = []
    status = set()
    for _ in range(N):
        t = time.perf_counter()
        r = cl.get(base, params=params)
        ts.append((time.perf_counter() - t) * 1000)
        status.add(r.status_code)
    ts.sort()

    def pct(p, ts=ts):
        return ts[min(len(ts) - 1, int(round(p * (len(ts) - 1))))]

    row = dict(
        query=label,
        n=N,
        p50_ms=round(statistics.median(ts), 1),
        p95_ms=round(pct(0.95), 1),
        max_ms=round(ts[-1], 1),
        statuses=sorted(status),
        rows=len(r.json().get("data", [])),
    )
    out["latency"].append(row)
    print(row, flush=True)
json.dump(out, open("smoke/filters_latency_result.json", "w"), indent=1)
