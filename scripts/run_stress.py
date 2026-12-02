"""Stress tests: replay 18 months under conditions the engine was never tuned for.

The engine's model, calibration and approval guarantee are fitted under the default fault
mix. Here the world changes underneath it: fraud doubles, forgers switch to faking two
documents that agree, or the credit bureau breaks earlier and harder. Nothing in the engine is
changed; it has to adapt from reviews and outcomes as they arrive.

    python scripts/run_stress.py 3      # seeds per scenario
"""

import json
import statistics
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from trustchain.data import Scenario, load_loans, replay, split_loans  # noqa: E402
from trustchain.engine import load_config  # noqa: E402
from trustchain.metrics import summarize  # noqa: E402
from trustchain.model import RiskModel  # noqa: E402
from trustchain.simulate import FixedRun, TrustChainRun  # noqa: E402

DEFAULT = {"inflated_income": 0.12, "hidden_debt": 0.10, "forged_statement": 0.05, "employer_silent": 0.15,
           "hidden_record": 0.35, "outdated_bureau_debt": 0.08, "understated_salary": 0.10}
STRESS = {
    "heavier_fraud": {"title": "Twice as much fraud", "scenario": {"fault_rates": {
        "inflated_income": 0.24, "hidden_debt": 0.20, "forged_statement": 0.10, "hidden_record": 0.60,
        "employer_silent": 0.25}}},
    "forgery_wave": {"title": "Fraudsters switch to forging two documents that agree", "scenario": {"fault_rates": {
        "forged_statement": 0.25, "inflated_income": 0.04}}},
    "bureau_breaks": {"title": "The credit bureau breaks earlier and worse", "scenario": {
        "bureau_stale_from": 3, "bureau_stale_rate": 0.70, "fault_rates": {"outdated_bureau_debt": 0.20}}},
}
KEYS = ["approved_default_rate", "auto_approved_default_rate_after_shock", "months_over_target",
        "fault_values_corrected_overall", "profit", "refer_rate"]


def main(n):
    config = load_config("credit")
    loans = load_loans()
    out = {"seeds": n, "scenarios": {}}
    for key, spec in STRESS.items():
        rows = []
        for seed in range(1, n + 1):
            sc = dict(spec["scenario"])
            sc["fault_rates"] = {**DEFAULT, **sc.get("fault_rates", {})}
            scen = Scenario(seed=seed, **sc)
            train, calib, pool = split_loans(loans, seed=seed)
            model = RiskModel(seed=seed).fit(train)
            apps = replay(pool, scen)
            fixed, tc = FixedRun(config, model), TrustChainRun("TrustChain", config, model, calib, learn=True)
            by_month = {}
            for a in apps:
                by_month.setdefault(a.month, []).append(a)
            for m in range(1, scen.months + 1):
                fixed.step(m, by_month.get(m, []))
                tc.step(m, by_month.get(m, []))
            rows.append({"fixed": {k: summarize(fixed, config, scen.shock_from)[0][k] for k in KEYS},
                         "trustchain": {k: summarize(tc, config, scen.shock_from)[0][k] for k in KEYS}})
            print(key, seed, {e: round(rows[-1][e]["approved_default_rate"], 4) for e in ("fixed", "trustchain")}, flush=True)
        agg = {e: {k: {"mean": round(statistics.mean(r[e][k] for r in rows), 4),
                       "sd": round(statistics.pstdev(r[e][k] for r in rows), 4)} for k in KEYS}
               for e in ("fixed", "trustchain")}
        out["scenarios"][key] = {"title": spec["title"], "settings": spec["scenario"], "aggregate": agg}
    (ROOT / "results" / "stress.json").write_text(json.dumps(out, indent=2))
    print(json.dumps({k: {e: {m: v["aggregate"][e][m]["mean"] for m in ("approved_default_rate", "fault_values_corrected_overall", "months_over_target", "profit")}
                          for e in ("fixed", "trustchain")} for k, v in out["scenarios"].items()}, indent=1))


if __name__ == "__main__":
    main(int(sys.argv[1]) if len(sys.argv) > 1 else 3)
