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
sql, params = m.build_query(B, None, 100, cols)
print(sql[sql.index(" FROM ") :])
for r in conn.execute("explain (analyze) " + sql, params).fetchall():
    print(r[0])
conn.rollback()
# how far into keyset order is the 101st FY2024 row?
print(
    conn.execute("""select count(*) from gold.transaction_public t where (t.transaction_date, t.transaction_id) >=
  (select transaction_date, transaction_id from gold.transaction_public where fiscal_year = 2024
   order by (transaction_date is null), transaction_date desc, transaction_id desc offset 100 limit 1)""").fetchone()
)
print(
    conn.execute(
        "select fiscal_year, min(transaction_date), max(transaction_date) from gold.transaction_public group by 1 order by 1"
    ).fetchall()
)
