"""How much does TrustChain's result depend on a perfect human reviewer?

In the main evaluation the reviewer (and the random quality-control audit) pulls the original documents and sees
the applicant's true values. Here a share of reviews goes wrong instead: the reviewer believes the applicant's own
application form (a plausible but false document is accepted). A wrong review then also teaches TrustChain the wrong
lesson about which source to trust. The frozen engine is used unchanged; only the simulated reviewer changes.

Also computed from the same runs: the review cost at which TrustChain's profit falls to the typical pipeline's.

    python scripts/run_reviewer_errors.py
"""

import dataclasses
import hashlib
import json
import statistics
import sys
import time
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

from run_sealed import SEEDS, code_fingerprint  # noqa: E402
from trustchain.data import Scenario, load_loans, replay, split_loans  # noqa: E402
from trustchain.engine import load_config  # noqa: E402
from trustchain.metrics import summarize  # noqa: E402
from trustchain.model import RiskModel  # noqa: E402
from trustchain.simulate import TrustChainRun, _unit  # noqa: E402

OUT = ROOT / "results" / "reviewer_errors.json"
ERROR_RATES = [0.0, 0.1, 0.25, 0.5]
DRAWS = SEEDS[:10]


def fooled(app, rate, seed):
    """With probability `rate`, the reviewer and auditor believe the applicant's own form for this application."""
    u = int(hashlib.sha256(f"{seed}:{app.applicant_id}:review".encode()).hexdigest()[:8], 16) / 0xFFFFFFFF
    if u >= rate:
        return app
    claimed = dict(app.truth)
    claimed.update({k: v for k, v in app.sources.get("application_form", {}).items() if k != "amount"})
    return dataclasses.replace(app, truth=claimed)


def main():
    sealed = json.loads((ROOT / "results" / "sealed.json").read_text())
    fingerprint, _ = code_fingerprint()
    if fingerprint != sealed["engine_fingerprint_sha256"]:
        sys.exit("The engine changed since the sealed run; this check must use the frozen engine.")
    typical = {r["seed"]: r["fixed"] for r in sealed["per_seed"]}
    config = load_config("credit")
    econ = config["economics"]
    loans = load_loans()
    rows, t0 = [], time.time()
    for seed in DRAWS:
        scen = Scenario(seed=seed)
        train, calib, pool = split_loans(loans, seed=seed)
        model = RiskModel(seed=seed).fit(train)
        apps = list(replay(pool, scen))
        row = {"seed": seed, "typical": {k: typical[seed][k] for k in ("approved_default_rate", "profit")}}
        for rate in ERROR_RATES:
            tc = TrustChainRun("TrustChain", config, model, calib, learn=True)
            by_month = defaultdict(list)
            for app in apps:
                by_month[app.month].append(fooled(app, rate, seed))
            for m in range(1, scen.months + 1):
                tc.step(m, by_month[m])
            s = summarize(tc, config, scen.shock_from)[0]
            reviews = sum(1 for r in tc.rows if r["decided_by"] == "human")
            audits = sum(1 for r in tc.rows if r["decision"] != "REFER" and _unit(r["applicant_id"], "qc") < tc.qc_rate)
            row[str(rate)] = {"approved_default_rate": s["approved_default_rate"], "profit": s["profit"],
                              "refer_rate": s["refer_rate"], "final_approve_rate": s["final_approve_rate"],
                              "reviews": reviews, "audits": audits,
                              # review cost at which this run's profit would fall to the typical pipeline's
                              "break_even_review_cost": round(econ["review_cost"] + (s["profit"] - row["typical"]["profit"])
                                                              / max(reviews + audits, 1), 1)}
        rows.append(row)
        print("seed", seed, {k: (v["approved_default_rate"], v["profit"]) for k, v in row.items() if k not in ("seed",)},
              f"{time.time() - t0:.0f}s", flush=True)

    summary = {}
    for rate in ERROR_RATES:
        k = str(rate)
        summary[k] = {
            "defaults_among_approved": round(statistics.mean(r[k]["approved_default_rate"] for r in rows), 4),
            "profit": round(statistics.mean(r[k]["profit"] for r in rows), 1),
            "draws_fewer_defaults_than_typical": sum(r[k]["approved_default_rate"] < r["typical"]["approved_default_rate"] for r in rows),
            "draws_more_profit_than_typical": sum(r[k]["profit"] > r["typical"]["profit"] for r in rows),
            "approval_rate": round(statistics.mean(r[k]["final_approve_rate"] for r in rows), 4),
            "break_even_review_cost_median": statistics.median(r[k]["break_even_review_cost"] for r in rows)}
    summary["typical"] = {"defaults_among_approved": round(statistics.mean(r["typical"]["approved_default_rate"] for r in rows), 4),
                          "profit": round(statistics.mean(r["typical"]["profit"] for r in rows), 1)}
    out = {"what": "TrustChain with a reviewer who is sometimes fooled (frozen engine, first 10 sealed draws)",
           "engine_fingerprint_sha256": fingerprint, "seeds": DRAWS, "error_rates": ERROR_RATES,
           "review_cost": econ["review_cost"], "summary": summary, "per_seed": rows}
    OUT.write_text(json.dumps(out, indent=2))
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
