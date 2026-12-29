import json
import time
from typing import Any

import httpx

base = "http://127.0.0.1:8000/v1/transactions"
seen = set()
n = 0
masked = 0
pages = 0
viol: dict[str, int] = {}
examples: list[Any] = []
agg = 0
sens_desc = 0
cursor = None
t0 = time.perf_counter()
with httpx.Client(timeout=120) as cl:
    while True:
        p = {"limit": 1000}
        if cursor:
            p["cursor"] = cursor
        r = cl.get(base, params=p)
        if r.status_code != 200:
            print("HTTP", r.status_code, r.text[:200])
            break
        j = r.json()
        pages += 1
        for x in j["data"]:
            n += 1
            seen.add(x["transaction_id"])
            if x["payee_type"] == "aggregate":
                agg += 1
            if x.get("is_sensitive_context") and x["description"] is not None:
                sens_desc += 1
            if x["is_masked"]:
                masked += 1
                bad = []
                if x["payee_name"] != "Private individual":
                    bad.append("payee_name")
                for f in ("description", "payee_address", "payee_id"):
                    if x[f] is not None:
                        bad.append(f)
                for k in x:
                    if k not in ("transaction_id",) and (
                        k.endswith("_id")
                        and k not in ("payee_id", "source_document_id")
                        or "alias" in k
                        or "hash" in k
                        or "public" in k
                    ):
                        bad.append("key:" + k)
                for b in bad:
                    viol[b] = viol.get(b, 0) + 1
                if bad and len(examples) < 5:
                    examples.append((x["transaction_id"], bad))
        cursor = j["pagination"]["next_cursor"]
        if not j["pagination"]["has_more"] or not cursor:
            break
elapsed = time.perf_counter() - t0
res = dict(
    rows=n,
    distinct_ids=len(seen),
    duplicates=n - len(seen),
    pages=pages,
    masked_rows_checked=masked,
    violations=viol,
    examples=examples,
    aggregate_rows=agg,
    sensitive_rows_with_description=sens_desc,
    seconds=round(elapsed, 1),
)
print(json.dumps(res, indent=1))
json.dump(res, open("smoke/paginate_result.json", "w"), indent=1)
