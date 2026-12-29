import sys
from datetime import date
from decimal import Decimal
from typing import Any, cast

import psycopg
from psycopg.rows import dict_row

sys.path.insert(0, "smoke")
sys.path.insert(0, ".")
import app.main as m
from creds import load_dsn

dsn, _ = load_dsn()
c = psycopg.connect(
    dsn, autocommit=True, row_factory=dict_row, options="-c default_transaction_read_only=on -c statement_timeout=15000"
)
cols = {
    r["column_name"]
    for r in c.execute(
        "select column_name from information_schema.columns where table_schema='gold' and table_name='transaction_public'"
    ).fetchall()
}
deep_row = c.execute(
    "select transaction_date, transaction_id from gold.transaction_public order by (transaction_date is null), transaction_date desc, transaction_id desc offset 1500000 limit 1"
).fetchone()
assert deep_row is not None
d, tid = deep_row.values()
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
qs = [
    ("first", {}, None),
    ("fy2024", {"fiscal_year": [2024]}, None),
    ("fy2017", {"fiscal_year": [2017]}, None),
    ("fy2026", {"fiscal_year": [2026]}, None),
    ("fy2023+2024", {"fiscal_year": [2023, 2024]}, None),
    ("fy+type multi", {"fiscal_year": [2023, 2024], "transaction_type": ["payroll", "journal_entry"]}, None),
    ("payroll", {"transaction_type": ["payroll"]}, None),
    ("payroll+je", {"transaction_type": ["payroll", "journal_entry"]}, None),
    ("payee", {"payee": "county"}, None),
    (
        "unit+dates",
        {"government_unit": ["mn-ramsey-county"], "date_from": date(2024, 1, 1), "date_to": date(2024, 3, 31)},
        None,
    ),
    ("amount", {"amount_min": Decimal("10000"), "amount_max": Decimal("50000")}, None),
    ("deep", {}, (d, tid)),
    ("fy2024+deep", {"fiscal_year": [2024]}, (d, tid)),
]
for _rpc in ("4",):
    c.execute("set effective_cache_size='4GB'")
    print("ecs 1GB")
    for lab, f, cur in qs:
        fl = dict(B)
        fl.update(cast(dict[str, Any], f))
        sql, p = m.build_query(fl, cur, 100, cols)
        out = []
        for prep in (False, True):
            best = None
            for _i in range(7 if prep else 2):
                plan = [r["QUERY PLAN"] for r in c.execute("EXPLAIN (ANALYZE) " + sql, p, prepare=prep).fetchall()]
            scans = sorted(
                {ln.split(" using ")[1].split(" ")[0] for ln in plan if " using " in ln and "Scan" in ln}
                | {k for k in ("Seq Scan", "Sort  ", "Bitmap") if any(k in ln for ln in plan)}
            )
            out.append(("prep" if prep else "plain", plan[-1].split(":")[1].strip(), scans))
        ps = c.execute("select generic_plans, custom_plans from pg_prepared_statements").fetchall()
        print(lab, out, ps)
        c.execute("deallocate all")
