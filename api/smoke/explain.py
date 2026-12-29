import sys
from typing import Any, cast

import psycopg
from psycopg.rows import dict_row

sys.path.insert(0, "smoke")
sys.path.insert(0, ".")
import app.main as m  # noqa: E402  (import after sys.path setup)
from creds import load_dsn  # noqa: E402  (import after sys.path setup)

dsn, pw = load_dsn()
conn = psycopg.connect(dsn, row_factory=dict_row, options="-c default_transaction_read_only=on")
cols = {
    r["column_name"]
    for r in conn.execute(
        "select column_name from information_schema.columns where table_schema='gold' and table_name='transaction_public'"
    ).fetchall()
}
base: dict[str, Any] = dict(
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
deep_row = conn.execute(
    "select transaction_date, transaction_id from gold.transaction_public order by (transaction_date is null), transaction_date desc, transaction_id desc offset 1500000 limit 1"
).fetchone()
assert deep_row is not None
d, tid = deep_row.values()
from decimal import Decimal  # noqa: E402  (import after sys.path setup)

cases = [
    ("first page, unfiltered", {}, None),
    ("transaction_type=payroll", {"transaction_type": ["payroll"]}, None),
    ("payee=county", {"payee": "county"}, None),
    ("deep cursor page", {}, (d, tid)),
    ("fiscal_year=2024", {"fiscal_year": [2024]}, None),
    ("amount range", {"amount_min": Decimal("10000"), "amount_max": Decimal("50000")}, None),
]
for label, f, cur in cases:
    filters = dict(base)
    filters.update(cast(dict[str, Any], f))
    sql, params = m.build_query(filters, cur, 100, cols)
    print("=====", label)
    try:
        for row in conn.execute("EXPLAIN (ANALYZE, BUFFERS) " + sql, params).fetchall():
            print(row["QUERY PLAN"])
    except Exception as e:
        print("ERR", str(e).replace(pw, "<redacted>"))
    conn.rollback()
