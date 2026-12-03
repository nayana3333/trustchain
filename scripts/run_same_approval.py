"""Does TrustChain choose better loans, or does it just approve fewer? A comparison at the same approval rate.

On each of the 20 sealed draws (frozen engine), both systems are made to approve the same number of applicants:

* At TrustChain's approval rate: the typical pipeline approves the same number of applicants as TrustChain did,
  taking those with its lowest risk scores over the whole 18 months. The cut-off is chosen with hindsight over
  the whole period, which can only help the typical pipeline.
* At the typical pipeline's approval rate: TrustChain approves as many applicants as the typical pipeline did,
  taking those with its lowest risk scores (its risk is averaged over the competing versions of the evidence).

* Same approvals and the same review budget: the typical pipeline also gets as many human reviews as TrustChain
  used. It sends the applicants whose form-based score is closest to its approval cut-off; the reviewer sees the
  true values (exactly as TrustChain's reviewer does) and the applicant is re-scored on them. Then it approves as
  many applicants as TrustChain did, lowest risk first. Reported per 1,000 applicants: approved, defaults among
  them, applicants who would have repaid but were turned away, and reviews used.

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


def counts(chosen_ids, rows, reviews, n):
    by = {r["applicant_id"]: r for r in rows}
    chosen = [by[i] for i in chosen_ids]
    scale = 1000 / n
    return {"approved": round(len(chosen) * scale, 1),
            "defaults": round(sum(r["y"] for r in chosen) * scale, 1),
            "repayers_turned_away": round(sum(1 for r in rows if r["y"] == 0 and r["applicant_id"] not in chosen_ids) * scale, 1),
            "reviews": round(reviews * scale, 1),
            "default_rate": round(sum(r["y"] for r in chosen) / max(len(chosen), 1), 4)}


def typical_with_reviews(fixed, apps, k, reviews):
    """The typical pipeline with the same review budget, approving k applicants."""
    rows = fixed.rows
    cut = sorted(r["p"] for r in rows)[k - 1] if k else 0.0
    nearest = sorted(rows, key=lambda r: abs(r["p"] - cut))[:reviews]
    p_final = {r["applicant_id"]: r["p"] for r in rows}
    for r in nearest:   # the reviewer pulls the original documents and sees the true values
        p_final[r["applicant_id"]] = float(fixed.model.predict([apps[r["applicant_id"]].truth])[0])
    chosen = set(sorted(p_final, key=p_final.get)[:k])
    return chosen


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
        by_month, apps = defaultdict(list), {}
        for app in replay(pool, scen):
            by_month[app.month].append(app)
            apps[app.applicant_id] = app
        for m in range(1, scen.months + 1):
            fixed.step(m, by_month[m])
            tc.step(m, by_month[m])
        f_run, t_run = as_run(fixed.rows), as_run(tc.rows)
        n, k = len(tc.rows), t_run["approved"]
        reviews = sum(1 for r in tc.rows if r["decided_by"] == "human")
        tc_ids = {r["applicant_id"] for r in tc.rows if r["final"] == "APPROVE"}
        equal = {"trustchain": counts(tc_ids, tc.rows, reviews, n),
                 "typical_same_reviews": counts(typical_with_reviews(fixed, apps, k, reviews), fixed.rows, reviews, n),
                 "typical_no_reviews": counts({r["applicant_id"] for r in sorted(fixed.rows, key=lambda r: r["p"])[:k]},
                                              fixed.rows, 0, n)}
        row = {"seed": seed, "same_approvals_and_reviews_per_1000": equal,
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
    eq = {}
    for who in ("trustchain", "typical_same_reviews", "typical_no_reviews"):
        eq[who] = {key: round(statistics.mean(r["same_approvals_and_reviews_per_1000"][who][key] for r in out_rows), 1)
                   for key in ("approved", "defaults", "repayers_turned_away", "reviews")}
    flat = [{"typical": r["same_approvals_and_reviews_per_1000"]["typical_same_reviews"],
             "trustchain": r["same_approvals_and_reviews_per_1000"]["trustchain"]} for r in out_rows]
    eq["defaults_compared"] = compare(flat, "typical", "trustchain", "defaults", "lower")
    eq["repayers_turned_away_compared"] = compare(flat, "typical", "trustchain", "repayers_turned_away", "lower")
    summary["same_approvals_and_reviews_per_1000"] = eq
    summary["as_run_approval_rate"] = {
        "typical": round(statistics.mean(r["typical_as_run"]["approval_rate"] for r in out_rows), 4),
        "trustchain": round(statistics.mean(r["trustchain_as_run"]["approval_rate"] for r in out_rows), 4)}
    out = {"what": "Defaults and profit when both systems approve the same number of applicants (sealed draws, frozen engine)",
           "engine_fingerprint_sha256": fingerprint, "seeds": SEEDS, "summary": summary, "per_seed": out_rows}
    OUT.write_text(json.dumps(out, indent=2))
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
