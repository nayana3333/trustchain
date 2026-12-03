"""Does TrustChain choose better loans, or does it just approve fewer? A comparison at the same approval rate.

On each of the 20 sealed draws (frozen engine), both systems are made to approve the same number of applicants:

* At TrustChain's approval rate: the typical pipeline approves the same number of applicants as TrustChain did,
  taking those with its lowest risk scores over the whole 18 months. The cut-off is chosen with hindsight over
  the whole period, which can only help the typical pipeline.
* At the typical pipeline's approval rate: TrustChain approves as many applicants as the typical pipeline did,
  taking those with its lowest risk scores (its risk is averaged over the competing versions of the evidence).

Defaults and profit are then computed from the real outcomes. Profit uses the same economics as the replay; the
re-ranked selections leave out review costs, so the TrustChain-as-run profit (which pays for reviews) is also shown.

    python scripts/run_same_approval.py
"""

import json
import statistics
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

from run_sealed import SEEDS, bootstrap_ci, code_fingerprint  # noqa: E402
from scipy.stats import wilcoxon  # noqa: E402
from trustchain.data import Scenario, load_loans, replay, split_loans  # noqa: E402
from trustchain.engine import load_config  # noqa: E402
from trustchain.model import RiskModel  # noqa: E402
from trustchain.simulate import FixedRun, TrustChainRun  # noqa: E402
from collections import defaultdict  # noqa: E402

OUT = ROOT / "results" / "same_approval.json"


def value(row, econ):
    return econ["margin"] * row["amount"] if row["y"] == 0 else -econ["loss_given_default"] * row["amount"]


def pick(rows, k, econ):
    chosen = sorted(rows, key=lambda r: r["p"])[:k]
    return {"approved": k, "approval_rate": round(k / len(rows), 4),
            "default_rate": round(sum(r["y"] for r in chosen) / max(k, 1), 4),
            "profit": round(sum(value(r, econ) for r in chosen), 1)}


def as_run(rows):
    appr = [r for r in rows if r["final"] == "APPROVE"]
    return {"approved": len(appr), "approval_rate": round(len(appr) / len(rows), 4),
            "default_rate": round(sum(r["y"] for r in appr) / max(len(appr), 1), 4),
            "profit": round(sum(r["profit"] for r in rows), 1)}


def compare(rows, a, b, key, better):
    x = [r[a][key] for r in rows]
    y = [r[b][key] for r in rows]
    diffs = [q - p for p, q in zip(x, y)]
    lo, hi = bootstrap_ci(diffs)
    wins = sum((d < 0) if better == "lower" else (d > 0) for d in diffs)
    try:
        pval = float(wilcoxon(y, x).pvalue) if any(diffs) else 1.0
    except ValueError:
        pval = 1.0
    return {"typical_mean": round(statistics.mean(x), 4), "trustchain_mean": round(statistics.mean(y), 4),
            "mean_difference": round(statistics.mean(diffs), 4), "ci95": [round(lo, 4), round(hi, 4)],
            "trustchain_better": wins, "draws": len(rows), "wilcoxon_p": pval}


def main():
    sealed = json.loads((ROOT / "results" / "sealed.json").read_text())
    fingerprint, _ = code_fingerprint()
    if fingerprint != sealed["engine_fingerprint_sha256"]:
        sys.exit("The engine changed since the sealed run; this check must use the frozen engine.")
    config = load_config("credit")
    econ = config["economics"]
    loans = load_loans()
    out_rows, t0 = [], time.time()
    for seed in SEEDS:
        scen = Scenario(seed=seed)
        train, calib, pool = split_loans(loans, seed=seed)
        model = RiskModel(seed=seed).fit(train)
        fixed = FixedRun(config, model)
        tc = TrustChainRun("TrustChain", config, model, calib, learn=True)
        by_month = defaultdict(list)
        for app in replay(pool, scen):
            by_month[app.month].append(app)
        for m in range(1, scen.months + 1):
            fixed.step(m, by_month[m])
            tc.step(m, by_month[m])
        f_run, t_run = as_run(fixed.rows), as_run(tc.rows)
        row = {"seed": seed,
               "typical_as_run": f_run, "trustchain_as_run": t_run,
               "at_trustchain_rate": {"typical": pick(fixed.rows, t_run["approved"], econ),
                                      "trustchain": pick(tc.rows, t_run["approved"], econ)},
               "at_typical_rate": {"typical": pick(fixed.rows, f_run["approved"], econ),
                                   "trustchain": pick(tc.rows, f_run["approved"], econ)}}
        out_rows.append(row)
        print("seed", seed, "approve typ", f_run["approval_rate"], "tc", t_run["approval_rate"],
              "| at tc rate: typ", row["at_trustchain_rate"]["typical"]["default_rate"],
              "tc", row["at_trustchain_rate"]["trustchain"]["default_rate"],
              "| at typ rate: typ", row["at_typical_rate"]["typical"]["default_rate"],
              "tc", row["at_typical_rate"]["trustchain"]["default_rate"], f"{time.time() - t0:.0f}s", flush=True)

    summary = {}
    for setting in ("at_trustchain_rate", "at_typical_rate"):
        flat = [{"typical": r[setting]["typical"], "trustchain": r[setting]["trustchain"]} for r in out_rows]
        summary[setting] = {
            "approval_rate_mean": round(statistics.mean(r[setting]["typical"]["approval_rate"] for r in out_rows), 4),
            "default_rate": compare(flat, "typical", "trustchain", "default_rate", "lower"),
            "profit": compare(flat, "typical", "trustchain", "profit", "higher")}
    flat = [{"typical": r["at_trustchain_rate"]["typical"], "trustchain": r["trustchain_as_run"]} for r in out_rows]
    summary["trustchain_as_run_vs_typical_same_count"] = {
        "default_rate": compare(flat, "typical", "trustchain", "default_rate", "lower"),
        "profit": compare(flat, "typical", "trustchain", "profit", "higher")}
    summary["as_run_approval_rate"] = {
        "typical": round(statistics.mean(r["typical_as_run"]["approval_rate"] for r in out_rows), 4),
        "trustchain": round(statistics.mean(r["trustchain_as_run"]["approval_rate"] for r in out_rows), 4)}
    out = {"what": "Defaults and profit when both systems approve the same number of applicants (sealed draws, frozen engine)",
           "engine_fingerprint_sha256": fingerprint, "seeds": SEEDS, "summary": summary, "per_seed": out_rows}
    OUT.write_text(json.dumps(out, indent=2))
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
