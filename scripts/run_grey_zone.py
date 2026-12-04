"""What if the uncertain middle band went to a person instead of being rejected?

The frozen engine approves below its approval line and rejects above it. The risk-control module also computes a
second, rejection boundary (a cap on the share of good applicants among rejections), which the frozen engine does
not use. This experiment tests the option a lender would most likely try next: applications the engine would
reject, but whose risk lies in a "grey zone" just above the approval line, go to the human reviewer instead.

Two widths of grey zone are tested, on the 20 sealed draws:

* up to break-even: risk between the approval line and the 20% break-even risk;
* up to the rejection boundary: risk between the approval line and the risk-control rejection boundary.

Nothing in the engine changes. The engine's decision is taken as it is; only a REJECT that has no hard reason
(no failed REJECT rule) and falls inside the grey zone is turned into a referral, and the simulated reviewer then
decides exactly as for every other referral (sees the true values, approves below the break-even risk). Each review
costs the configured review cost. The same-approval comparison with the typical pipeline (same number approved and
the same number of human reviews) is computed as in scripts/run_same_approval.py.

    python scripts/run_grey_zone.py
"""

import json
import os
import statistics
import sys
import time
from collections import defaultdict
from multiprocessing import Pool
from pathlib import Path

os.environ.setdefault("OMP_NUM_THREADS", "1")
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

import trustchain.simulate as sim  # noqa: E402
from run_same_approval import as_run, compare, counts, typical_with_reviews  # noqa: E402
from run_sealed import SEEDS, code_fingerprint  # noqa: E402
from trustchain.data import Scenario, load_loans, replay, split_loans  # noqa: E402
from trustchain.engine import load_config  # noqa: E402
from trustchain.metrics import summarize  # noqa: E402
from trustchain.model import RiskModel  # noqa: E402

OUT = ROOT / "results" / "grey_zone.json"
VARIANTS = ["as_run", "grey_to_break_even", "grey_to_reject_line"]
_frozen_decide = sim.decide


def _grey_decide(app, state, month=None, explain=True):
    """The frozen decision, with a reject inside the grey zone sent to a person instead."""
    t = _frozen_decide(app, state, month, explain)
    upper = getattr(state, "grey_upper", None)
    if upper is None or t["decision"] != "REJECT" or any(x["decision"] == "REJECT" for x in t["triggers"]):
        return t
    p, line = t["model"]["p_default"], t["confidence"]["approve_below"]
    top = t["confidence"]["break_even_risk"] if upper == "break_even" else state.thresholds["reject_above"]
    if line < p < top:
        t["decision"] = "REFER"
        t["triggers"].append({"kind": "grey_zone", "decision": "REFER",
                              "detail": f"Risk {p:.1%} is in the grey zone between {line:.0%} and {top:.0%}."})
    return t


sim.decide = _grey_decide   # only for this experiment's process; the engine files are untouched


class GreyRun(sim.TrustChainRun):
    def __init__(self, *a, grey_upper=None, **k):
        super().__init__(*a, **k)
        self.grey_upper = grey_upper

    def state(self):
        s = super().state()
        s.grey_upper = self.grey_upper
        return s


def one_seed(seed):
    config = load_config("credit")
    loans = load_loans()
    scen = Scenario(seed=seed)
    train, calib, pool = split_loans(loans, seed=seed)
    model = RiskModel(seed=seed).fit(train)
    by_month, apps = defaultdict(list), {}
    for app in replay(pool, scen):
        by_month[app.month].append(app)
        apps[app.applicant_id] = app
    fixed = sim.FixedRun(config, model)
    runs = {"as_run": GreyRun("TrustChain", config, model, calib, learn=True),
            "grey_to_break_even": GreyRun("TrustChain", config, model, calib, learn=True, grey_upper="break_even"),
            "grey_to_reject_line": GreyRun("TrustChain", config, model, calib, learn=True, grey_upper="reject_line")}
    for m in range(1, scen.months + 1):
        fixed.step(m, by_month[m])
        for r in runs.values():
            r.step(m, by_month[m])
    row = {"seed": seed, "typical_as_run": as_run(fixed.rows)}
    n = len(fixed.rows)
    for name, tc in runs.items():
        s = summarize(tc, config, scen.shock_from)[0]
        reviews = sum(1 for r in tc.rows if r["decided_by"] == "human")
        ids = {r["applicant_id"] for r in tc.rows if r["final"] == "APPROVE"}
        row[name] = {"approval_rate": s["final_approve_rate"], "approved_default_rate": s["approved_default_rate"],
                     "profit": s["profit"], "refer_rate": s["refer_rate"], "months_over_target": s["months_over_target"],
                     "auto_approved_default_rate_after_shock": s["auto_approved_default_rate_after_shock"],
                     "fault_values_corrected_overall": s["fault_values_corrected_overall"],
                     "per_1000": counts(ids, tc.rows, reviews, n),
                     "typical_same_approvals_and_reviews_per_1000":
                         counts(typical_with_reviews(fixed, apps, len(ids), reviews), fixed.rows, reviews, n)}
    return row


def main():
    sealed = json.loads((ROOT / "results" / "sealed.json").read_text())
    fingerprint, _ = code_fingerprint()
    if fingerprint != sealed["engine_fingerprint_sha256"]:
        sys.exit("The engine changed since the sealed run; this check must use the frozen engine.")
    seeds = [int(x) for x in sys.argv[1:]] or SEEDS
    t0, rows = time.time(), []
    with Pool(min(2, os.cpu_count() or 1)) as pool:
        for row in pool.imap_unordered(one_seed, seeds):
            rows.append(row)
            print("seed", row["seed"], {v: (row[v]["approval_rate"], row[v]["approved_default_rate"], row[v]["profit"],
                                            row[v]["refer_rate"]) for v in VARIANTS}, f"{time.time() - t0:.0f}s", flush=True)
    rows.sort(key=lambda r: r["seed"])
    sealed_tc = {r["seed"]: r["trustchain"] for r in sealed["per_seed"]}
    reproduced = all(abs(r["as_run"]["approved_default_rate"] - sealed_tc[r["seed"]]["approved_default_rate"]) < 1e-4
                     for r in rows if r["seed"] in sealed_tc)
    summary = {"as_run_reproduces_sealed": reproduced}
    for v in VARIANTS:
        keys = ("approval_rate", "approved_default_rate", "profit", "refer_rate", "months_over_target",
                "auto_approved_default_rate_after_shock", "fault_values_corrected_overall")
        summary[v] = {k: round(statistics.mean(r[v][k] for r in rows), 4) for k in keys}
        summary[v]["per_1000"] = {k: round(statistics.mean(r[v]["per_1000"][k] for r in rows), 1)
                                  for k in ("approved", "defaults", "repayers_turned_away", "reviews")}
        summary[v]["typical_same_approvals_and_reviews_per_1000"] = {
            k: round(statistics.mean(r[v]["typical_same_approvals_and_reviews_per_1000"][k] for r in rows), 1)
            for k in ("approved", "defaults", "repayers_turned_away", "reviews")}
        flat = [{"typical": r[v]["typical_same_approvals_and_reviews_per_1000"], "trustchain": r[v]["per_1000"]} for r in rows]
        summary[v]["defaults_vs_typical_same_approvals_and_reviews"] = compare(flat, "typical", "trustchain", "defaults", "lower")
        if v != "as_run":
            flat = [{"typical": r["as_run"], "trustchain": r[v]} for r in rows]
            summary[v]["profit_vs_as_run"] = compare(flat, "typical", "trustchain", "profit", "higher")
            summary[v]["defaults_vs_as_run"] = compare(flat, "typical", "trustchain", "approved_default_rate", "lower")
    summary["typical_as_run"] = {k: round(statistics.mean(r["typical_as_run"][k] for r in rows), 4)
                                 for k in ("approval_rate", "default_rate", "profit")}
    out = {"what": "Grey zone sent to a person instead of rejected (frozen engine, sealed draws; an option, not the sealed engine)",
           "engine_fingerprint_sha256": fingerprint, "seeds": seeds, "summary": summary, "per_seed": rows}
    OUT.write_text(json.dumps(out, indent=2))
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
