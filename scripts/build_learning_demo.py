"""Build the 'learning changes a later decision' case for the app (results/learning_demo.json).

The same application is decided twice with the same model and thresholds; only the learned trust in each source
differs: the trust TrustChain starts with (its priors) and the trust it learned over the 18-month main replay from
reviews, audits and outcomes. The case is a real loan from month 17 of the main replay. Also counted: how many
decisions in months 13 to 18 the learned trust changed, and what happened to those loans.

    python scripts/build_learning_demo.py
"""

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from trustchain import store  # noqa: E402
from trustchain.data import Scenario, load_loans, replay, split_loans  # noqa: E402
from trustchain.engine import EngineSettings, EngineState, decide  # noqa: E402
from trustchain.reliability import Reliability  # noqa: E402

CASE = "A02354"
OUT = ROOT / "results" / "learning_demo.json"


def brief(t):
    return {"decision": t["decision"], "p_default": t["model"]["p_default"], "reasons": t["reasons"],
            "conflicts": [{"field": c["field"], "label": c["label"], "hypotheses": c["hypotheses"],
                           "candidates": c["candidates"]} for c in t["conflicts"]],
            "approve_below": t["confidence"]["approve_below"]}


def main():
    st, cfg = store.state(), store.config()
    seed = 7   # the main replay
    scen = Scenario(seed=seed)
    _, _, pool = split_loans(load_loans(), seed=seed)
    apps = list(replay(pool, scen))
    day_one = EngineState(cfg, st["model"], Reliability(cfg), st["thresholds"], EngineSettings())
    learned = EngineState(cfg, st["model"], st["reliability"], st["thresholds"], EngineSettings())

    late = [a for a in apps if a.month >= 13]
    changed = []
    for a in late:
        d0 = decide(a.public(), day_one, a.month, explain=False)["decision"]
        d1 = decide(a.public(), learned, a.month, explain=False)["decision"]
        if d0 != d1:
            changed.append({"applicant_id": a.applicant_id, "month": a.month, "day_one": d0, "learned": d1,
                            "defaulted": bool(a.outcome)})
    stricter = [c for c in changed if (c["day_one"], c["learned"]) in
                {("APPROVE", "REFER"), ("APPROVE", "REJECT"), ("REFER", "REJECT")}]

    a = next(x for x in apps if x.applicant_id == CASE)
    t0, t1 = decide(a.public(), day_one, a.month), decide(a.public(), learned, a.month)
    assert t0["decision"] == "APPROVE" and t1["decision"] == "REJECT" and a.outcome == 1, "case no longer shows the effect"
    alerts = [x for x in json.loads((ROOT / "results" / "summary.json").read_text())["alerts"]
              if x.get("source") == "credit_bureau" and x.get("field") == "records"]
    docs = {s: (v if isinstance(v, list) else str(v).splitlines()) for s, v in a.documents.items()}
    key = ("credit_bureau", "records", "lower")
    out = {
        "what": "One application decided with the trust TrustChain starts with and with the trust it learned over 18 months",
        "applicant_id": CASE, "month": a.month, "defaulted": bool(a.outcome),
        "planted_faults": a.faults,
        "documents": {s: docs[s] for s in ("application_form", "credit_bureau") if s in docs},
        "day_one": brief(t0), "learned": brief(t1),
        "typical_pipeline": "APPROVE" if float(st["model"].predict([{**a.sources["application_form"],
                                                                     "records": a.sources["credit_bureau"].get("records")}])[0])
        < cfg["economics"]["margin"] / (cfg["economics"]["margin"] + cfg["economics"]["loss_given_default"]) else "REJECT",
        "trust": {"label": "Credit bureau, when it reports no prior default that another source shows",
                  "day_one": round(Reliability(cfg).mean(*key), 3), "learned": round(st["reliability"].mean(*key), 3)},
        "alerts": alerts,
        "late_months": {"applications": len(late), "decisions_changed_by_learning": len(changed),
                        "made_stricter": len(stricter), "stricter_and_defaulted": sum(c["defaulted"] for c in stricter),
                        "default_rate_all_late_applicants": round(sum(x.outcome for x in late) / len(late), 4),
                        "changed": changed},
    }
    OUT.write_text(json.dumps(out, indent=2, default=str))
    print(json.dumps({k: out[k] for k in ("trust", "typical_pipeline")}, indent=1), json.dumps(out["late_months"] | {"changed": len(changed)}))


if __name__ == "__main__":
    main()
