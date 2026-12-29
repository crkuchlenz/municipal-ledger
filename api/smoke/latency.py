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
cl = httpx.Client(timeout=300)
with psycopg.connect(dsn) as c:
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
out = []
for label, params in queries:
    for _ in range(3):
        cl.get(base, params=params)
    ts = []
    statuses: dict[int, int] = {}
    for _ in range(N):
        t = time.perf_counter()
        r = cl.get(base, params=params)
        ts.append((time.perf_counter() - t) * 1000)
        statuses[r.status_code] = statuses.get(r.status_code, 0) + 1
    ok = sorted(ts)

    def pct(p, ok=ok):
        return ok[min(len(ok) - 1, int(round(p * (len(ok) - 1))))]

    row = dict(
        query=label,
        n=N,
        p50_ms=round(statistics.median(ok), 1),
        p95_ms=round(pct(0.95), 1),
        max_ms=round(ok[-1], 1),
        statuses=statuses,
        rows=len(r.json().get("data", [])) if r.status_code == 200 else None,
    )
    out.append(row)
    print(row, flush=True)
json.dump(out, open("smoke/latency_result.json", "w"), indent=1)
