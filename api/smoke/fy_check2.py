import sys

import psycopg

sys.path.insert(0, "..")
import app.main as m
from creds import load_dsn

dsn, pw = load_dsn()
conn = psycopg.connect(dsn, options="-c default_transaction_read_only=on")
cols = {
    r[0]
    for r in conn.execute(
        "select column_name from information_schema.columns where table_schema='gold' and table_name='transaction_public'"
    )
}
for fy in (2017, 2020, 2024, 2026):
    B = dict(
        government_unit=None,
        date_from=None,
        date_to=None,
        amount_min=None,
        amount_max=None,
        payee=None,
        fund=None,
        department=None,
        transaction_type=None,
        fiscal_year=[fy],
    )
    sql, params = m.build_query(B, None, 100, cols)
    plan = [r[0] for r in conn.execute("explain (analyze) " + sql, params).fetchall()]
    conn.rollback()
    print(fy, [ln.strip() for ln in plan if "Scan" in ln], plan[-1])
    cte = (
        "WITH x AS MATERIALIZED ("
        + sql.replace(" LIMIT %(fetch)s", "")
        + ") SELECT * FROM x ORDER BY (transaction_date IS NULL), transaction_date DESC, transaction_id DESC LIMIT %(fetch)s"
    )
    plan = [r[0] for r in conn.execute("explain (analyze) " + cte, params).fetchall()]
    conn.rollback()
    print("  cte", [ln.strip() for ln in plan if "Scan" in ln], plan[-1])
