"""Two extra checks on the sealed seeds, with the frozen engine (no decision code is changed or re-tuned).

1. Approval guarantee: on each of the 20 sealed draws, did the default rate among auto-approved loans stay
   within the 12% promise over the whole 18 months, before the downturn, and after it?
2. Error attribution, both ways: for every approved loan that defaulted, was the evidence really to blame
   (deciding again with the true facts would have rejected it), and did the audit say so?
   - named the exact document: the audit blamed one document and a lie had been planted in it
   - several errors together: no single correction flips the decision, all of them together do
   - missed: the evidence was to blame but the audit called it accepted risk or calibration drift
   - wrongly blamed: the audit blamed a document that held no planted lie

The script stops if the engine fingerprint differs from the one recorded by the sealed run.

    python scripts/run_audit_checks.py
"""

import json
import statistics
import sys
import time
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

from run_sealed import SEEDS, code_fingerprint  # noqa: E402
from trustchain.data import Scenario, load_loans, replay, split_loans  # noqa: E402
from trustchain.engine import load_config  # noqa: E402
from trustchain.metrics import summarize  # noqa: E402
from trustchain.model import RiskModel  # noqa: E402
from trustchain.simulate import run_all  # noqa: E402

OUT = ROOT / "results" / "audit_checks.json"


def classify(a):
    truth = {(f["source"], f["field"]) for f in a["injected_faults"]}
    caused = a["decision_with_true_evidence"] != "APPROVE"
    p = a["primary"]
    if p["cause"] == "evidence_error":
        if (p["source"], p["field"]) in truth:
            return "named_exact_document"
        return "wrongly_blamed_document"
    if p["cause"] == "combined_errors":
        return "several_errors_together"
    return "missed_evidence_error" if caused else "not_evidence"


def main():
    sealed = json.loads((ROOT / "results" / "sealed.json").read_text())
    fingerprint, _ = code_fingerprint()
    if fingerprint != sealed["engine_fingerprint_sha256"]:
        sys.exit("The engine changed since the sealed run; these checks must use the frozen engine.")
    config = load_config("credit")
    target = config["risk_control"]["target_default_rate_approved"]
    loans = load_loans()
    rows, t0 = [], time.time()
    for seed in SEEDS:
        scen = Scenario(seed=seed)
        train, calib, pool = split_loans(loans, seed=seed)
        model = RiskModel(seed=seed).fit(train)
        runs = run_all(replay(pool, scen), config, model, calib, scen.months)
        row = {"seed": seed}
        for eng in ("fixed", "trustchain"):
            s = summarize(runs[eng], config, scen.shock_from)[0]
            row[eng] = {k: s[k] for k in ("auto_approved_default_rate", "auto_approved_default_rate_before_shock",
                                          "auto_approved_default_rate_after_shock", "auto_approve_rate")}
        atts = runs["trustchain"].attributions
        row["attribution"] = dict(Counter(classify(a) for a in atts))
        row["attribution"]["audited_defaults"] = len(atts)
        rows.append(row)
        print("seed", seed, row["trustchain"], row["attribution"], f"{time.time() - t0:.0f}s", flush=True)

    def within(eng, key):
        vals = [r[eng][key] for r in rows if r[eng][key] is not None]
        return {"draws_within_promise": sum(v <= target for v in vals), "draws": len(vals),
                "mean": round(statistics.mean(vals), 4), "worst": round(max(vals), 4)}

    guarantee = {eng: {"whole_period": within(eng, "auto_approved_default_rate"),
                       "before_downturn": within(eng, "auto_approved_default_rate_before_shock"),
                       "after_downturn": within(eng, "auto_approved_default_rate_after_shock")}
                 for eng in ("fixed", "trustchain")}
    tot = Counter()
    for r in rows:
        tot.update({k: v for k, v in r["attribution"].items()})
    blamed_evidence = tot["named_exact_document"] + tot["several_errors_together"] + tot["missed_evidence_error"]
    attribution = {
        "audited_defaults": tot["audited_defaults"],
        "counts": {k: tot[k] for k in ("named_exact_document", "several_errors_together", "missed_evidence_error",
                                       "wrongly_blamed_document", "not_evidence")},
        "evidence_to_blame": blamed_evidence,
        "found_when_evidence_to_blame": round((tot["named_exact_document"] + tot["several_errors_together"])
                                              / max(blamed_evidence, 1), 4),
        "named_exact_document_share": round(tot["named_exact_document"] / max(blamed_evidence, 1), 4),
        "precision_when_naming_a_document": round(tot["named_exact_document"]
                                                  / max(tot["named_exact_document"] + tot["wrongly_blamed_document"], 1), 4),
    }
    out = {"what": "Guarantee and two-way attribution checks on the sealed draws, frozen engine",
           "engine_fingerprint_sha256": fingerprint, "seeds": SEEDS, "target_default_rate": target,
           "guarantee": guarantee, "attribution": attribution, "per_seed": rows}
    OUT.write_text(json.dumps(out, indent=2))
    print(json.dumps({"guarantee": guarantee, "attribution": attribution}, indent=2))


if __name__ == "__main__":
    main()
