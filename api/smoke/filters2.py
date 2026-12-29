import json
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
errors: list[dict[str, Any]] = []


def walk(params, max_pages=None):
    n = 0
    cur = None
    pages = 0
    ids = set()
    masked = 0
    while True:
        p = list(params) + [("limit", 1000)] + ([("cursor", cur)] if cur else [])
        r = cl.get(base, params=p)
        if r.status_code != 200:
            errors.append(dict(params=params, page=pages + 1, status=r.status_code, body=r.text[:200]))
            return dict(rows=n, pages=pages, failed=True)
        j = r.json()
        pages += 1
        for x in j["data"]:
            ids.add(x["transaction_id"])
            masked += bool(x["is_masked"])
        n += len(j["data"])
        cur = j["pagination"]["next_cursor"]
        if not j["pagination"]["has_more"] or not cur:
            return dict(rows=n, pages=pages, distinct=len(ids), masked=masked, complete=True)
        if max_pages and pages >= max_pages:
            return dict(rows=n, pages=pages, distinct=len(ids), masked=masked, complete=False)


out = []
with psycopg.connect(dsn) as c:
    cols = {
        r[0]
        for r in c.execute(
            "select column_name from information_schema.columns where table_schema='gold' and table_name='transaction_public'"
        )
    }
    mask = m.masked_sql(cols).replace("%(masked_name)s", "'Private individual'")

    def sql(s):
        row = c.execute(s).fetchone()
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
            "transaction_type=payment",
            [("transaction_type", "payment")],
            "select count(*) from gold.transaction_public where transaction_type = 'payment'",
        ),
        (
            "transaction_type=payroll&transaction_type=journal_entry",
            [("transaction_type", "payroll"), ("transaction_type", "journal_entry")],
            "select count(*) from gold.transaction_public where transaction_type in ('payroll','journal_entry')",
        ),
        (
            "payee=county",
            [("payee", "county")],
            f"select count(*) from gold.transaction_public where not {mask} and payee_name ilike '%county%'",
        ),
        (
            "payee=paving",
            [("payee", "paving")],
            f"select count(*) from gold.transaction_public where not {mask} and payee_name ilike '%paving%'",
        ),
        (
            "payee=Payroll",
            [("payee", "Payroll")],
            f"select count(*) from gold.transaction_public where not {mask} and payee_name ilike '%payroll%'",
        ),
    ]
    for label, params, q in checks:
        exp = sql(q)
        t = time.perf_counter()
        w = walk(params, None if exp <= 300000 else 20)
        row = dict(query=label, sql_count=exp, **w, seconds=round(time.perf_counter() - t, 1))
        if w.get("complete"):
            row["match"] = w["rows"] == exp and w["distinct"] == w["rows"]
        else:
            row["match"] = (not w.get("failed")) and w["rows"] == min(exp, 20000) and w["distinct"] == w["rows"]
            row["note"] = "first 20 pages checked; total verified by SQL count"
        out.append(row)
        print(row, flush=True)
    r = cl.get(base, params={"transaction_type": "salary"})
    print("invalid transaction_type status", r.status_code)
    print("masked total", sql("select count(*) from gold.transaction_public where is_masked"))
json.dump(dict(filters=out, errors=errors), open("smoke/filters2_result.json", "w"), indent=1)
print("errors", errors)
