import re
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
sel = m.select_columns(cols)
order = "ORDER BY (transaction_date IS NULL), transaction_date DESC, transaction_id DESC"
torder = "ORDER BY (t.transaction_date IS NULL), t.transaction_date DESC, t.transaction_id DESC"
P = {"masked_name": "Private individual"}
cands = {
    "deferred_keys": "SELECT "
    + ", ".join("t." + x.strip() if re.fullmatch(r"[a-z_]+", x.strip()) else x for x in sel.split(", "))
    + " FROM gold.transaction_public t JOIN (SELECT transaction_date, transaction_id FROM gold.transaction_public WHERE fiscal_year = 2024 "
    + order
    + " LIMIT 101) k ON t.transaction_date = k.transaction_date AND t.transaction_id = k.transaction_id AND t.fiscal_year = 2024 "
    + torder,
    "deferred_ctid": "SELECT "
    + sel
    + " FROM gold.transaction_public WHERE ctid = ANY(ARRAY(SELECT ctid FROM gold.transaction_public WHERE fiscal_year = 2024 "
    + order
    + " LIMIT 101)) "
    + order,
    "deferred_ctid_lateral": "SELECT "
    + sel
    + " FROM (SELECT ctid AS c FROM gold.transaction_public WHERE fiscal_year = 2024 "
    + order
    + " LIMIT 101) k JOIN LATERAL (SELECT * FROM gold.transaction_public t WHERE t.ctid = k.c OFFSET 0) s ON true "
    + order,
    "offset0": "SELECT "
    + sel
    + " FROM (SELECT * FROM gold.transaction_public WHERE fiscal_year = 2024 OFFSET 0) s "
    + order
    + " LIMIT 101",
    "order_fy_prefix": "SELECT "
    + sel
    + " FROM gold.transaction_public WHERE fiscal_year = 2024 ORDER BY fiscal_year, (transaction_date IS NULL), transaction_date DESC, transaction_id DESC LIMIT 101",
}
for k, q in cands.items():
    try:
        plan = [r["QUERY PLAN"] for r in c.execute("EXPLAIN (ANALYZE, BUFFERS) " + q, P).fetchall()]
        n = len(c.execute(q, P).fetchall())
        print("==", k, plan[-1].strip(), "rows", n)
        [print("   ", ln.strip()[:170]) for ln in plan if "Scan" in ln or "Sort " in ln]
    except Exception as e:
        print("==", k, "ERR", str(e)[:300])
