import sys

import psycopg

sys.path.insert(0, "..")
from creds import load_dsn

dsn, pw = load_dsn()
conn = psycopg.connect(dsn, options="-c default_transaction_read_only=on")
opts = "ORDER BY (transaction_date IS NULL), transaction_date DESC, transaction_id DESC"
for fy in (2017, 2020, 2024, 2026):
    for label, order in [
        ("plain", opts),
        ("fy prefix", "ORDER BY fiscal_year, (transaction_date IS NULL), transaction_date DESC, transaction_id DESC"),
    ]:
        q = f"select transaction_id, transaction_date from gold.transaction_public where fiscal_year = %s {order} limit 101"
        plan = [r[0] for r in conn.execute("explain (analyze) " + q, (fy,)).fetchall()]
        conn.rollback()
        print(fy, label, [ln.strip()[:70] for ln in plan if "Scan" in ln], plan[-1])
# deep cursor within fy
q = f"select transaction_id from gold.transaction_public where fiscal_year = 2017 and (transaction_date is null) = false and (transaction_date, transaction_id) < ('2017-03-01'::date, 'zzzz') {opts} limit 101"
plan = [r[0] for r in conn.execute("explain (analyze) " + q).fetchall()]
print("cursor plain", [ln.strip()[:90] for ln in plan if "Scan" in ln], plan[-1])
q = q.replace(opts, "ORDER BY fiscal_year, (transaction_date IS NULL), transaction_date DESC, transaction_id DESC")
plan = [r[0] for r in conn.execute("explain (analyze) " + q).fetchall()]
print("cursor fy prefix", [ln.strip()[:90] for ln in plan if "Scan" in ln or "Cond" in ln], plan[-1])
