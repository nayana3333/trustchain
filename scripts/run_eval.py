"""Run the full 18-month evaluation and write results for the dashboard.

    python scripts/run_eval.py
"""

import json
import pickle
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from trustchain.data import Scenario, load_loans, replay, split_loans  # noqa: E402
from trustchain.engine import load_config  # noqa: E402
from trustchain.metrics import attribution_quality, fixed_frontier, frontier_curve, summarize  # noqa: E402
from trustchain.model import RiskModel, auc  # noqa: E402
from trustchain.simulate import run_all, save_traces  # noqa: E402

OUT = ROOT / "results"

LABELS = {
    "clean": ("Clean application", "All four sources agree."),
    "inflated_income": ("Inflated income", "The form overstates income; bank statement and employer disagree."),
    "forged_statement": ("Forged bank statement", "Form and bank statement agree on a high income. Only the employer disagrees."),
    "hidden_debt": ("Hidden debt", "The form says no debt; the credit bureau shows debt."),
    "stale_bureau": ("Stale credit bureau", "The bureau returns an out-of-date record (zero debt / no prior default)."),
    "outdated_bureau_debt": ("Bureau error against the applicant", "The bureau still lists a loan that was repaid."),
    "hidden_record": ("Denied prior default", "The form says no prior default; the bureau has one."),
    "employer_silent": ("Employer did not reply", "One verification source is missing."),
}


def pick_scenarios(apps, tc):
    traces = {t["applicant_id"]: t for t in tc.traces}
    out, used = [], set()
    for kind in LABELS:
        for a in reversed(apps):
            types = {f["type"] for f in a.faults}
            ok = (not types) if kind == "clean" else (types == {kind})
            if kind == "clean" and ok and traces[a.applicant_id]["decision"] != "APPROVE":
                ok = False
            if ok and a.applicant_id not in used:
                used.add(a.applicant_id)
                title, blurb = LABELS[kind]
                out.append({"id": kind, "title": title, "blurb": blurb, "applicant_id": a.applicant_id,
                            "documents": a.documents, "truth": a.truth, "faults": a.faults, "outcome": a.outcome})
                break
    return out


def main(seed=7):
    t0 = time.time()
    OUT.mkdir(exist_ok=True)
    config = load_config("credit")
    scen = Scenario(seed=seed)
    loans = load_loans()
    train, calib, pool = split_loans(loans, seed=seed)
    model = RiskModel(seed=seed).fit(train)
    apps = replay(pool, scen)
    runs = run_all(apps, config, model, calib, scen.months)
    summary = {"dataset": {"name": "CreditScoring (public consumer-loan dataset, real repayment outcomes)",
                           "loans": int(len(loans)), "train": int(len(train)), "calibration": int(len(calib)),
                           "replay_pool": int(len(pool)), "replayed_applications": len(apps)},
               "scenario": scen.__dict__, "model": {"version": model.version, "auc_calibration_set": round(auc(model, calib), 4)},
               "risk_control": config["risk_control"], "economics": config["economics"], "engines": {}, "monthly": {}}
    for key, run in runs.items():
        s, monthly = summarize(run, config, scen.shock_from)
        summary["engines"][key] = s
        summary["monthly"][key] = monthly
    tc = runs["trustchain"]
    for key in ["trustchain", "no_learning", "no_provenance"]:
        e = summary["engines"][key]
        best = fixed_frontier(runs["fixed"], config["economics"], e["approved_default_rate"])
        e["fixed_best_profit_at_same_default_rate"] = best
    summary["fixed_frontier"] = frontier_curve(runs["fixed"], config["economics"])
    summary["attribution"] = attribution_quality(tc.attributions)
    summary["alerts"] = tc.alerts
    summary["reliability_history"] = tc.reliability.history
    summary["reliability_final"] = tc.reliability.table()
    summary["thresholds_monthly"] = tc.monthly
    summary["label_shift"] = tc.prior_history
    summary["ledger"] = tc.ledger.verify()
    summary["runtime_seconds"] = round(time.time() - t0, 1)
    (OUT / "summary.json").write_text(json.dumps(summary, indent=2, default=str))
    tc.ledger.save(OUT / "ledger.jsonl")
    save_traces(tc.traces, OUT / "traces.jsonl.gz")
    (OUT / "attributions.json").write_text(json.dumps(tc.attributions, indent=1, default=str))
    with open(OUT / "state.pkl", "wb") as fh:   # learned end state, used by the live demo
        pickle.dump({"model": tc.model, "reliability": tc.reliability, "thresholds": tc.thresholds,
                     "month": scen.months}, fh)
    (OUT / "faults.json").write_text(json.dumps({a.applicant_id: a.faults for a in apps if a.faults}))
    (OUT / "scenarios.json").write_text(json.dumps(pick_scenarios(apps, tc), indent=1, default=str))
    return summary


if __name__ == "__main__":
    s = main(int(sys.argv[1]) if len(sys.argv) > 1 else 7)
    keys = ["auto_approve_rate", "refer_rate", "auto_approved_default_rate_before_shock",
            "auto_approved_default_rate_after_shock", "approved_default_rate", "months_over_target", "profit",
            "ece", "ece_after_shock", "fault_values_corrected_overall"]
    print(f"{'':28}" + "".join(f"{k[:14]:>16}" for k in keys))
    for name, e in s["engines"].items():
        print(f"{e['engine'][:28]:28}" + "".join(f"{str(e[k]):>16}" for k in keys))
    print(json.dumps({k: v for k, v in s["attribution"].items() if k != "examples"}, indent=1))
    print("alerts", s["alerts"])
    print("ledger", s["ledger"], "runtime", s["runtime_seconds"])
