"""Fairness check: are approvals and mistakes spread fairly across age groups and marital status?

Uses the main 18-month replay (seed 7) and compares TrustChain with the typical pipeline.
For each group: approval rate, defaults among approved loans, and the share of applicants who
would have repaid but were turned away. The gap is the largest difference between groups.

    python scripts/run_fairness.py
"""

import json
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from trustchain.data import Scenario, load_loans, replay, split_loans  # noqa: E402
from trustchain.engine import load_config  # noqa: E402
from trustchain.model import RiskModel  # noqa: E402
from trustchain.simulate import run_all  # noqa: E402


def age_band(a):
    return "under 30" if a < 30 else "30 to 44" if a < 45 else "45 to 59" if a < 60 else "60 and over"


def main(seed=7):
    config = load_config("credit")
    scen = Scenario(seed=seed)
    train, calib, pool = split_loans(load_loans(), seed=seed)
    model = RiskModel(seed=seed).fit(train)
    apps = replay(pool, scen)
    info = {a.applicant_id: a for a in apps}
    runs = run_all(apps, config, model, calib, scen.months)
    out = {"seed": seed, "attributes": {}}
    for attr, fn in [("age", lambda a: age_band(a.truth["age"])), ("marital", lambda a: str(a.truth["marital"]))]:
        res = {}
        for key in ("fixed", "trustchain"):
            g = defaultdict(lambda: {"n": 0, "approved": 0, "approved_bad": 0, "good": 0, "good_rejected": 0})
            for r in runs[key].rows:
                a = info[r["applicant_id"]]
                grp = fn(a)
                if attr == "marital" and grp in ("unknown", "nan"):
                    continue
                s = g[grp]
                s["n"] += 1
                appr = r["final"] == "APPROVE"
                s["approved"] += appr
                s["approved_bad"] += appr and a.outcome == 1
                if a.outcome == 0:
                    s["good"] += 1
                    s["good_rejected"] += not appr
            groups = {}
            for k, s in g.items():
                if s["n"] < 40:
                    continue   # too few applicants for a stable rate
                groups[k] = {"applicants": s["n"], "approval_rate": round(s["approved"] / s["n"], 4),
                             "default_rate_approved": round(s["approved_bad"] / s["approved"], 4) if s["approved"] else None,
                             "good_applicants_rejected": round(s["good_rejected"] / s["good"], 4) if s["good"] else None}
            gap = lambda m: round(max(v[m] for v in groups.values() if v[m] is not None) - min(v[m] for v in groups.values() if v[m] is not None), 4)
            res[key] = {"groups": groups, "gaps": {m: gap(m) for m in ("approval_rate", "default_rate_approved", "good_applicants_rejected")}}
        out["attributes"][attr] = res
    (ROOT / "results" / "fairness.json").write_text(json.dumps(out, indent=2))
    for attr, res in out["attributes"].items():
        print(attr, {k: v["gaps"] for k, v in res.items()})
        for k, v in res["trustchain"]["groups"].items():
            print("   ", k, v, "| fixed:", res["fixed"]["groups"].get(k))


if __name__ == "__main__":
    main()
