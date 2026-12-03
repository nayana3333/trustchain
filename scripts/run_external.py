"""Outside check on a second real dataset the engine was never built or tuned on.

4,454 real LendingClub loans (US, 2007 to 2016, each fully paid or charged off; see
scripts/build_external_sample.py). The engine, its settings and the policy file are unchanged. Only the column
mapping below is new, and every judgement in it is written down:

    income      annual income / 12                       expenses   dti% x monthly income (monthly debt payments)
    debt        revolving balance                        amount     loan amount        time   term in months
    price       loan amount (no goods are financed)      seniority  years in job (emp_length; "10+" = 10)
    job         "fixed" if a job title was given, else "other"     records  "yes" if any public record
    home        RENT -> rent, OWN and MORTGAGE -> owner, else other
    age         not in the data: estimated as 18 + years since the first credit line (an assumption)
    assets      not in the data (left missing)           outcome    charged off = default

Money is divided by 45 so a typical monthly income is about 120, the scale of the main dataset; this matters only
because the policy file contains a few absolute tolerances. The documents and their faults are simulated on top
of these real loans exactly as in the main evaluation.

    python scripts/run_external.py 5
"""

import copy
import json
import statistics
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

from trustchain.data import Scenario, replay, split_loans  # noqa: E402
from trustchain.engine import load_config  # noqa: E402
from trustchain.metrics import summarize  # noqa: E402
from trustchain.model import RiskModel, auc  # noqa: E402
from trustchain.simulate import run_all  # noqa: E402

SRC = ROOT / "data" / "external" / "lending_club_4454.csv"
SCALE = 45.0
KEYS = ["approved_default_rate", "auto_approved_default_rate_after_shock", "months_over_target",
        "fault_values_corrected_overall", "ece", "profit", "refer_rate"]
LABELS = {"approved_default_rate": "Defaults among approved loans",
          "auto_approved_default_rate_after_shock": "Defaults among auto-approvals after the downturn",
          "months_over_target": "Months the risk promise broke (of 18)",
          "fault_values_corrected_overall": "Planted bad evidence caught",
          "ece": "Calibration error (ECE)", "profit": "Profit (rescaled units)", "refer_rate": "Sent to a person"}


def _years(s):
    if pd.isna(s):
        return np.nan
    s = str(s)
    if s.startswith("<"):
        return 0.0
    return float("".join(ch for ch in s if ch.isdigit()) or "nan")


def load_lendingclub():
    raw = pd.read_csv(SRC)
    issue = pd.to_datetime(raw.issue_d, format="%b-%Y")
    first = pd.to_datetime(raw.earliest_cr_line, format="%b-%Y", errors="coerce")
    monthly = raw.annual_inc / 12.0
    return pd.DataFrame({
        "loan_id": [f"LC{i:05d}" for i in range(len(raw))],
        "income": (monthly / SCALE).round(1),
        "expenses": (raw.dti / 100.0 * monthly / SCALE).round(1),
        "debt": (raw.revol_bal / SCALE).round(0),
        "assets": np.nan,
        "seniority": raw.emp_length.map(_years),
        "job": np.where(raw.has_emp_title == 1, "fixed", "other"),
        "records": np.where(raw.pub_rec > 0, "yes", "no"),
        "home": raw.home_ownership.map({"RENT": "rent", "OWN": "owner", "MORTGAGE": "owner"}).fillna("other"),
        "marital": "unknown",
        "age": (18 + (issue - first).dt.days / 365.25).round(0),
        "amount": (raw.loan_amnt / SCALE).round(0),
        "price": (raw.loan_amnt / SCALE).round(0),
        "time": raw.term.str.extract(r"(\d+)")[0].astype(float),
        "default": (raw.loan_status == "Charged Off").astype(int),
    })


def _mean(vals):
    vals = [v for v in vals if v is not None]
    return round(statistics.mean(vals), 4) if vals else None


def _run(loans, n, target):
    config = copy.deepcopy(load_config("credit"))
    config["risk_control"]["target_default_rate_approved"] = target
    rows = []
    for seed in range(1, n + 1):
        scen = Scenario(seed=seed)
        train, calib, pool = split_loans(loans, seed=seed)
        # assets are not in this dataset; the model cannot train on an all-empty column, so it gets a constant
        # placeholder for training only (it carries no information). Applicants keep assets missing.
        model = RiskModel(seed=seed).fit(train.fillna({"assets": 0.0}))
        runs = run_all(replay(pool, scen), config, model, calib, scen.months)
        row = {"seed": seed, "model_auc_on_calibration": round(float(auc(model, calib)), 3)}
        for eng in ("fixed", "trustchain"):
            s = summarize(runs[eng], config, scen.shock_from)[0]
            row[eng] = {k: s.get(k) for k in KEYS + ["final_approve_rate"]}
        rows.append(row)
        print("target", target, "seed", seed, {e: (row[e]["approved_default_rate"], row[e]["final_approve_rate"])
                                                for e in ("fixed", "trustchain")}, flush=True)
    agg = {e: {k: _mean(r[e][k] for r in rows) for k in KEYS + ["final_approve_rate"]} for e in ("fixed", "trustchain")}
    better = {}
    for k in KEYS:
        if k == "refer_rate":
            continue
        pairs = [(r["fixed"][k], r["trustchain"][k]) for r in rows]
        if k in ("profit", "fault_values_corrected_overall"):
            better[k] = sum(1 for a, b in pairs if a is not None and b is not None and b > a)
        else:
            better[k] = sum(1 for a, b in pairs if a is not None and b is not None and b < a)
    return {"target_default_rate_approved": target, "aggregate": agg, "trustchain_better_in": better, "per_seed": rows}


def main(n):
    loans = load_lendingclub()
    out = {"dataset": "LendingClub public loan records, 4,454 finished loans (US, 2007-2016)",
           "loans": len(loans), "default_rate": round(float(loans["default"].mean()), 4), "seeds": n,
           "labels": LABELS,
           "mapping": __doc__.split("Money is divided")[0].split("unchanged.")[1].strip(),
           "runs": [_run(loans, n, 0.12), _run(loans, n, 0.18)]}
    (ROOT / "results" / "external_lendingclub.json").write_text(json.dumps(out, indent=2))
    for r in out["runs"]:
        print("target", r["target_default_rate_approved"])
        for k in KEYS + ["final_approve_rate"]:
            print(f"  {k}: fixed {r['aggregate']['fixed'][k]} vs TrustChain {r['aggregate']['trustchain'][k]}"
                  + (f" (better in {r['trustchain_better_in'][k]}/{n})" if k in r["trustchain_better_in"] else ""))


if __name__ == "__main__":
    main(int(sys.argv[1]) if len(sys.argv) > 1 else 5)
