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
for fy in (2017, 2024, 2026):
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
    sel = sql[: sql.index(" FROM ")]
    where = sql[sql.index(" WHERE ") : sql.index(" ORDER BY ")]
    for label, inner_off in [("offset 0", ""), ("offset 0 +", " OFFSET 0")]:
        q = (
            f"{sel} FROM gold.transaction_public JOIN (SELECT transaction_id AS _kid FROM gold.transaction_public {where} {opts} LIMIT %(fetch)s{inner_off}) k "
            f"ON transaction_id = k._kid {opts}"
        )
        plan = [r[0] for r in conn.execute("explain (analyze) " + q, params).fetchall()]
        conn.rollback()
        print(fy, label, [ln.strip()[:60] for ln in plan if "Scan" in ln], plan[-1])
