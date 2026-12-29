import sys

import psycopg

sys.path.insert(0, "smoke")
from creds import load_dsn

dsn, _ = load_dsn()
c = psycopg.connect(dsn, autocommit=True)
print("usage extensions:", c.execute("select has_schema_privilege('ml_api_ro','extensions','USAGE')").fetchone())
print(
    "gin ilike fns:",
    c.execute(
        "select p.proname, has_function_privilege('ml_api_ro', p.oid, 'EXECUTE') from pg_proc p join pg_namespace n on n.oid=p.pronamespace where n.nspname='extensions' and p.proname in ('gin_extract_query_trgm','gin_trgm_consistent','gin_extract_value_trgm')"
    ).fetchall(),
)
print(
    "settings:",
    c.execute(
        "select name, setting, source from pg_settings where name in ('random_page_cost','effective_cache_size','jit')"
    ).fetchall(),
)
try:
    c.execute("set enable_seqscan=off")
    print(
        [
            r[0]
            for r in c.execute(
                "explain select transaction_id from gold.transaction_public where payee_name ilike '%county%' limit 101"
            ).fetchall()
        ]
    )
except Exception as e:
    print("trigram probe error:", type(e).__name__, str(e).splitlines()[0])
