import sys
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
for lab, f in [
    ("fy2024", dict(fiscal_year=[2024])),
    ("fy2023+2024", dict(fiscal_year=[2023, 2024])),
    ("payee", dict(payee="county")),
]:
    fl = dict(B)
    fl.update(cast(dict[str, Any], f))
    sql, p = m.build_query(fl, None, 100, cols)
    print("=====", lab)
    print(sql)
    print({k: v for k, v in p.items()})
    for prep in (False, True):
        for mode in ("auto", "force_custom_plan", "force_generic_plan"):
            c.execute("set plan_cache_mode=" + mode)
            for _i in range(7):
                plan = [
                    r["QUERY PLAN"] for r in c.execute("EXPLAIN (ANALYZE, BUFFERS) " + sql, p, prepare=prep).fetchall()
                ]
            scans = [ln.strip()[:150] for ln in plan if "Scan" in ln or "Rows Removed" in ln]
            print(f" prepare={prep} {mode} exec={plan[-1].strip()}", scans)
    c.execute("deallocate all")
print(c.execute("select indexdef from pg_indexes where schemaname='gold' order by 1").fetchall())
