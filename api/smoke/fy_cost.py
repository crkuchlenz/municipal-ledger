import sys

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
    fiscal_year=[2024],
)
sql, p = m.build_query(B, None, 100, cols)


def show(tag):
    plan = [r["QUERY PLAN"] for r in c.execute("EXPLAIN " + sql, p).fetchall()]
    print(tag)
    [print("   ", ln[:200]) for ln in plan[:4]]


show("default")
for s in [
    "set random_page_cost=1.1",
    "set cpu_tuple_cost=0.03",
    "set effective_cache_size='8GB'",
    "set seq_page_cost=1",
]:
    c.execute(s)
    show(s)
c.execute("reset all")
# full plan of the inner ctid pick
q = "SELECT ctid FROM gold.transaction_public WHERE fiscal_year = 2024 ORDER BY (transaction_date IS NULL), transaction_date DESC, transaction_id DESC LIMIT 101"
[print(r["QUERY PLAN"][:200]) for r in c.execute("EXPLAIN " + q).fetchall()]
print(
    c.execute(
        "select current_setting('random_page_cost') rpc, current_setting('effective_cache_size') ecs, pg_relation_size('gold.transaction_public') sz, (select reltuples from pg_class where oid='gold.transaction_public'::regclass) rt"
    ).fetchone()
)
print(
    c.execute(
        "select attname, avg_width, correlation from pg_stats where schemaname='gold' and tablename='transaction_public' and attname in ('transaction_date','fiscal_year','transaction_id')"
    ).fetchall()
)
