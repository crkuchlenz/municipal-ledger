import json
import sys
import time

import httpx

params = json.loads(sys.argv[1])
cl = httpx.Client(timeout=300)
cur = None
page = 0
n = 0
slow = []
t0 = time.perf_counter()
while True:
    p = dict(params)
    p["limit"] = 1000
    if cur:
        p["cursor"] = cur
    t = time.perf_counter()
    r = cl.get("http://127.0.0.1:8000/v1/transactions", params=p)
    dt = time.perf_counter() - t
    page += 1
    if dt > 2:
        slow.append((page, round(dt, 2)))
    if r.status_code != 200:
        print("FAIL page", page, r.status_code, r.text[:200], "after", round(time.perf_counter() - t0, 1), "s")
        break
    j = r.json()
    n += len(j["data"])
    cur = j["pagination"]["next_cursor"]
    if not j["pagination"]["has_more"] or not cur:
        print("done rows", n, "pages", page, "secs", round(time.perf_counter() - t0, 1))
        break
print("pages slower than 2s:", slow[:40], "count", len(slow))
