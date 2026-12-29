import json
import statistics
import sys
import time
from typing import Any, cast

import httpx
import psycopg
from psycopg.rows import dict_row

sys.path.insert(0, "smoke")
sys.path.insert(0, ".")
from datetime import date
from decimal import Decimal

import app.main as m
from creds import load_dsn

base = "http://127.0.0.1:8000/v1/transactions"
dsn, pw = load_dsn()
cl = httpx.Client(timeout=300)
conn = psycopg.connect(
    dsn,
    row_factory=dict_row,
    autocommit=True,
    options="-c default_transaction_read_only=on -c statement_timeout=15000 -c random_page_cost=1.1",
)
cols = {
    r["column_name"]
    for r in conn.execute(
        "select column_name from information_schema.columns where table_schema='gold' and table_name='transaction_public'"
    ).fetchall()
}
deep_row = conn.execute(
    "select transaction_date, transaction_id from gold.transaction_public order by (transaction_date is null), transaction_date desc, transaction_id desc offset 1500000 limit 1"
).fetchone()
assert deep_row is not None
d, tid = deep_row.values()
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
B: dict[str, Any] = dict(
    government_unit=None,
    date_from=None,
    date_to=None,
    amount_min=None,
    amount_max=None,
    payee=None,
    fund=None,
    department=None,
    transaction_type=None,
    fiscal_year=None,
)
queries: list[Any] = [
    ("first page, unfiltered (limit=100)", {"limit": 100}, {}, None),
    ("fiscal_year=2024 (limit=100)", {"limit": 100, "fiscal_year": 2024}, {"fiscal_year": [2024]}, None),
    (
        "transaction_type=payroll (limit=100)",
        {"limit": 100, "transaction_type": "payroll"},
        {"transaction_type": ["payroll"]},
        None,
    ),
    ("payee=county (limit=100)", {"limit": 100, "payee": "county"}, {"payee": "county"}, None),
    (
        "government_unit + date range (limit=100)",
        {"limit": 100, "government_unit": "mn-ramsey-county", "date_from": "2024-01-01", "date_to": "2024-03-31"},
        {"government_unit": ["mn-ramsey-county"], "date_from": date(2024, 1, 1), "date_to": date(2024, 3, 31)},
        None,
    ),
    (
        "amount range 10000..50000 (limit=100)",
        {"limit": 100, "amount_min": "10000", "amount_max": "50000"},
        {"amount_min": Decimal("10000"), "amount_max": Decimal("50000")},
        None,
    ),
    ("deep cursor page, after row 1,500,000 (limit=100)", {"limit": 100, "cursor": deep}, {}, (d, tid)),
    (
        "transaction_type=payroll & journal_entry (limit=100)",
        [("limit", 100), ("transaction_type", "payroll"), ("transaction_type", "journal_entry")],
        {"transaction_type": ["payroll", "journal_entry"]},
        None,
    ),
    (
        "fiscal_year=2023 & 2024 (limit=100)",
        [("limit", 100), ("fiscal_year", 2023), ("fiscal_year", 2024)],
        {"fiscal_year": [2023, 2024]},
        None,
    ),
]
N = 60
out = []
for label, params, f, cur in queries:
    for _ in range(3):
        cl.get(base, params=params)
    ts = []
    statuses: dict[int, int] = {}
    for _ in range(N):
        t = time.perf_counter()
        r = cl.get(base, params=params)
        ts.append((time.perf_counter() - t) * 1000)
        statuses[r.status_code] = statuses.get(r.status_code, 0) + 1
    ts.sort()

    def pct(p, ts=ts):
        return ts[min(len(ts) - 1, int(round(p * (len(ts) - 1))))]

    filters = dict(B)
    filters.update(cast(dict[str, Any], f))
    sql, qparams = m.build_query(filters, cur, 100, cols)
    plan = [x["QUERY PLAN"] for x in conn.execute("EXPLAIN (ANALYZE, BUFFERS) " + sql, qparams).fetchall()]
    conn.rollback()
    scans = sorted({ln.split(" using ")[1].split(" ")[0] for ln in plan if "Scan using" in ln})
    kinds = sorted({k for k in ("Index Only Scan", "Index Scan", "Seq Scan", "Bitmap") if any(k in ln for ln in plan)})
    row = dict(
        query=label,
        n=N,
        p50_ms=round(statistics.median(ts), 1),
        p95_ms=round(pct(0.95), 1),
        max_ms=round(ts[-1], 1),
        statuses=statuses,
        plan=kinds,
        indexes=scans,
        sort_nodes=sum(1 for ln in plan if "Sort " in ln and "Sort Key" not in ln),
        exec_ms=float(plan[-1].split(":")[1].split("ms")[0]),
    )
    out.append(row)
    print(row, flush=True)
    open("smoke/explain_after.txt", "a").write("===== " + label + "\n" + "\n".join(plan) + "\n")
json.dump(out, open("smoke/latency_after_result.json", "w"), indent=1)
