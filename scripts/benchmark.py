"""Speed benchmark: how fast the engine decides, on one CPU core.

    python scripts/benchmark.py
"""

import json
import statistics
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import numpy as np  # noqa: E402

from trustchain import store  # noqa: E402
from trustchain.data import Scenario, load_loans, make_sources, render_documents, split_loans  # noqa: E402
from trustchain.engine import decide  # noqa: E402
from trustchain.ledger import Ledger  # noqa: E402


def main(n=2000):
    state = store.live_state()
    _, _, pool = split_loans(load_loans(), seed=11)
    rng = np.random.default_rng(11)
    apps = []
    for i, row in enumerate(pool.sample(n, replace=True, random_state=11).to_dict("records")):
        src, _ = make_sources(row, rng)
        apps.append({"applicant_id": f"B{i:05d}", "documents": render_documents(f"B{i:05d}", src)})
    for a in apps[:50]:   # warm-up
        decide(a, state, explain=False)
    led, times = Ledger(), []
    t0 = time.perf_counter()
    for a in apps:
        t = time.perf_counter()
        tr = decide(a, state, explain=False)
        led.append("decision", 1, {"applicant_id": tr["applicant_id"], "decision": tr["decision"]})
        times.append((time.perf_counter() - t) * 1000)
    total = time.perf_counter() - t0
    v0 = time.perf_counter(); ok = led.verify()["valid"]; vt = time.perf_counter() - v0
    ex = []
    for a in apps[:100]:   # with the per-factor explanation (top risk factors), as the web app shows it
        t = time.perf_counter(); decide(a, state, explain=True); ex.append((time.perf_counter() - t) * 1000)
    out = {"decisions": n, "cpu_cores": 1, "decisions_per_second": round(n / total, 1),
           "ms_per_decision_p50": round(statistics.median(times), 2),
           "ms_per_decision_p95": round(sorted(times)[int(0.95 * n)], 2),
           "ms_per_decision_with_explanation_p50": round(statistics.median(ex), 2),
           "ledger_verify_ms_per_1000_entries": round(vt / n * 1000 * 1000, 2), "ledger_valid": ok,
           "note": "Engine only (structured documents, full trace and ledger entry per decision; the explanation of top risk factors is timed separately). "
                   "The LLM reader adds about 3.6 s per application on Groq; it is I/O-bound and runs in parallel across requests."}
    (ROOT / "results" / "benchmark.json").write_text(json.dumps(out, indent=2))
    print(json.dumps(out, indent=1))


if __name__ == "__main__":
    main(int(sys.argv[1]) if len(sys.argv) > 1 else 2000)
