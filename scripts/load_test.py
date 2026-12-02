"""Load test of the running API: many users checking applications at the same time.

    uvicorn trustchain.api:app --port 8770 --workers 4     (in another terminal)
    python scripts/load_test.py http://127.0.0.1:8770 200 16

Uses the built-in example applications (recorded LLM readings), so it measures the service,
not the LLM provider.
"""

import json
import statistics
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parent.parent


def main(base, n, users):
    samples = httpx.get(f"{base}/api/check/samples", timeout=60).json()
    bodies = [{"form": s["form"], "documents": s["documents"], "applicant_id": s["applicant_id"]} for s in samples]
    client = httpx.Client(timeout=60)

    def one(i):
        t = time.perf_counter()
        r = client.post(f"{base}/api/check", json=bodies[i % len(bodies)])
        return (time.perf_counter() - t) * 1000, r.status_code

    one(0)
    t0 = time.perf_counter()
    with ThreadPoolExecutor(max_workers=users) as pool:
        res = list(pool.map(one, range(n)))
    total = time.perf_counter() - t0
    ms = sorted(r[0] for r in res)
    out = {"requests": n, "concurrent_users": users, "ok": sum(r[1] == 200 for r in res),
           "requests_per_second": round(n / total, 1), "latency_ms_p50": round(statistics.median(ms), 1),
           "latency_ms_p95": round(ms[int(0.95 * n) - 1], 1),
           "cpu_cores": __import__("os").cpu_count(), "endpoint": "POST /api/check (full pipeline: guard, recorded LLM reading, engine, recourse search, ledger)"}
    (ROOT / "results" / "loadtest.json").write_text(json.dumps(out, indent=2))
    print(json.dumps(out, indent=1))


if __name__ == "__main__":
    main(sys.argv[1], int(sys.argv[2]), int(sys.argv[3]))
