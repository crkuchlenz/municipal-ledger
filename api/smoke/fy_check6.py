import sys

import psycopg

sys.path.insert(0, "..")
import app.main as m
from creds import load_dsn

dsn, pw = load_dsn()
conn = psycopg.connect(dsn, options="-c default_transaction_read_only=on")
print(
    conn.execute(
        "select conname, pg_get_constraintdef(oid) from pg_constraint where conrelid = 'gold.transaction_public'::regclass"
    ).fetchall()
)
print(
    conn.execute(
        "select pg_size_pretty(pg_relation_size('gold.transaction_public')), reltuples from pg_class where oid='gold.transaction_public'::regclass"
    ).fetchall()
)
cols = {
    r[0]
    for r in conn.execute(
        "select column_name from information_schema.columns where table_schema='gold' and table_name='transaction_public'"
    )
}
opts = "ORDER BY (transaction_date IS NULL), transaction_date DESC, transaction_id DESC"
for fy in (2017, 2024):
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
    q = f"{sel} FROM gold.transaction_public WHERE transaction_id = ANY(ARRAY(SELECT transaction_id FROM gold.transaction_public {where} {opts} LIMIT %(fetch)s)) {opts}"
    plan = [r[0] for r in conn.execute("explain (analyze) " + q, params).fetchall()]
    conn.rollback()
    print(fy, [ln.strip()[:70] for ln in plan if "Scan" in ln], plan[-1])
