"""Repeat the 18-month evaluation over several random seeds and report mean and spread.

    python scripts/run_seeds.py 5
"""

import json
import statistics
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from trustchain.data import Scenario, load_loans, replay, split_loans  # noqa: E402
from trustchain.engine import load_config  # noqa: E402
from trustchain.metrics import attribution_quality, fixed_frontier, frontier_curve, summarize  # noqa: E402
from trustchain.model import RiskModel  # noqa: E402
from trustchain.simulate import run_all  # noqa: E402

KEYS = ["profit", "approved_default_rate", "auto_approved_default_rate_after_shock", "months_over_target",
        "refer_rate", "final_approve_rate", "ece", "fault_values_corrected_overall"]


def main(n):
    config = load_config("credit")
    loans = load_loans()
    per_seed = []
    for seed in range(1, n + 1):
        scen = Scenario(seed=seed)
        train, calib, pool = split_loans(loans, seed=seed)
        model = RiskModel(seed=seed).fit(train)
        runs = run_all(replay(pool, scen), config, model, calib, scen.months)
        row = {"seed": seed}
        for key, run in runs.items():
            row[key] = {k: summarize(run, config, scen.shock_from)[0][k] for k in KEYS}
        for key in ["trustchain", "no_learning", "no_provenance"]:
            best = fixed_frontier(runs["fixed"], config["economics"], row[key]["approved_default_rate"])
            row[key]["fixed_best_profit_at_same_default_rate"] = best["profit"]
            row[key]["profit_vs_fixed_at_same_risk"] = round(row[key]["profit"] - best["profit"], 1)
        att = attribution_quality(runs["trustchain"].attributions)
        row["attribution_precision"] = att["evidence_attribution_precision"]
        row["alerts"] = [{"month": a["month"], "kind": a["kind"], **({"key": a["key"]} if "key" in a else {})}
                         for a in runs["trustchain"].alerts]
        per_seed.append(row)
        print("seed", seed, {k: row[k]["profit"] for k in runs}, flush=True)
    agg = {}
    for eng in ["fixed", "no_learning", "no_provenance", "trustchain"]:
        agg[eng] = {}
        for k in KEYS + (["fixed_best_profit_at_same_default_rate", "profit_vs_fixed_at_same_risk"] if eng != "fixed" else []):
            vals = [r[eng][k] for r in per_seed]
            agg[eng][k] = {"mean": round(statistics.mean(vals), 4), "sd": round(statistics.pstdev(vals), 4)}
    wins = {eng: sum(r["trustchain"]["profit"] > r[eng]["profit"] for r in per_seed)
            for eng in ["fixed", "no_learning", "no_provenance"]}
    wins["fixed_at_same_risk"] = sum(r["trustchain"]["profit_vs_fixed_at_same_risk"] > 0 for r in per_seed)
    out = {"seeds": n, "aggregate": agg, "trustchain_profit_wins": wins,
           "attribution_precision": [r["attribution_precision"] for r in per_seed], "per_seed": per_seed}
    (ROOT / "results" / "seeds.json").write_text(json.dumps(out, indent=2))
    print(json.dumps({"aggregate": agg, "wins": wins}, indent=1))


if __name__ == "__main__":
    main(int(sys.argv[1]) if len(sys.argv) > 1 else 5)
