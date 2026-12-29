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
opts = "ORDER BY (transaction_date IS NULL), transaction_date DESC, transaction_id DESC"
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
    for label, s in [
        ("plain", sql),
        (
            "fy prefix",
            sql.replace(
                opts, "ORDER BY fiscal_year, (transaction_date IS NULL), transaction_date DESC, transaction_id DESC"
            ),
        ),
    ]:
        plan = [r[0] for r in conn.execute("explain (analyze) " + s, params).fetchall()]
        conn.rollback()
        print(fy, label, [ln.strip()[:60] for ln in plan if "Scan" in ln], plan[-1])
