import sys
import time
from decimal import Decimal
from typing import Any

import psycopg
from psycopg.rows import dict_row

sys.path.insert(0, "smoke")
sys.path.insert(0, ".")
import app.main as m
from creds import load_dsn

dsn, _ = load_dsn()
c = psycopg.connect(dsn, autocommit=True, row_factory=dict_row, options="-c default_transaction_read_only=on")
print(
    c.execute(
        "select current_setting('jit') jit, current_setting('default_transaction_read_only') ro, current_setting('statement_timeout') st, current_setting('plan_cache_mode') pcm"
    ).fetchone()
)
print([r["extname"] for r in c.execute("select extname from pg_extension").fetchall()])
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
fl = dict(B)
fl.update(amount_min=Decimal("10000"), amount_max=Decimal("50000"))
sql, p = m.build_query(fl, None, 100, cols)
for i in range(8):
    t = time.perf_counter()
    c.execute(sql, p, prepare=True).fetchall()
    print("prepared exec", i, round((time.perf_counter() - t) * 1000, 1))
print(c.execute("select name, generic_plans, custom_plans from pg_prepared_statements").fetchall())
