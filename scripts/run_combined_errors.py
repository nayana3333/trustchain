"""For the bad approvals the audit reports as "several errors together", find the smallest set of corrections that
flips the decision.

A "several errors together" case is one where no single corrected figure changes the decision, but deciding again
with every document corrected does. Here every combination of corrections is tried, smallest first (pairs, then
triples, then fours), using the exact decision-time state the audit uses. A correction is one source's figure
replaced by the true value (including small noise inside the usual tolerance), or one silent source supplied.
Frozen engine, the 20 sealed draws.

    python scripts/run_combined_errors.py
"""

import copy
import itertools
import json
import sys
import time
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

from run_sealed import SEEDS, code_fingerprint  # noqa: E402
from trustchain.attribution import _redecide, _true_source  # noqa: E402
from trustchain.data import Scenario, load_loans, replay, split_loans  # noqa: E402
from trustchain.engine import load_config  # noqa: E402
from trustchain.model import RiskModel  # noqa: E402
from trustchain.simulate import TrustChainRun  # noqa: E402

OUT = ROOT / "results" / "combined_errors.json"
MAX_SET = 4


def candidates(app, config):
    """Every single correction that moves the documents towards the truth."""
    out = []
    for src in config["sources"]:
        true_src = _true_source(src, app.truth, config)
        if src not in app.sources:
            if true_src:
                out.append(("supply", src, "*"))
            continue
        for fld, val in app.sources[src].items():
            if fld in true_src and val != true_src[fld]:
                out.append(("correct", src, fld))
    return out


def apply(app, fixes, config):
    srcs = copy.deepcopy(app.sources)
    for kind, src, fld in fixes:
        if kind == "supply":
            srcs[src] = _true_source(src, app.truth, config)
        else:
            srcs[src][fld] = app.truth[fld]
    return srcs


def smallest_flip(app, state, config):
    cands = candidates(app, config)
    for k in range(2, min(MAX_SET, len(cands)) + 1):
        for combo in itertools.combinations(cands, k):
            if _redecide(app.applicant_id, apply(app, combo, config), state) != "APPROVE":
                return list(combo), len(cands)
    return None, len(cands)


def main():
    sealed = json.loads((ROOT / "results" / "sealed.json").read_text())
    fingerprint, _ = code_fingerprint()
    if fingerprint != sealed["engine_fingerprint_sha256"]:
        sys.exit("The engine changed since the sealed run; this check must use the frozen engine.")
    config = load_config("credit")
    loans = load_loans()
    cases, t0 = [], time.time()
    for seed in SEEDS:
        scen = Scenario(seed=seed)
        train, calib, pool = split_loans(loans, seed=seed)
        model = RiskModel(seed=seed).fit(train)
        tc = TrustChainRun("TrustChain", config, model, calib, learn=True)
        by_month, apps = defaultdict(list), {}
        for app in replay(pool, scen):
            by_month[app.month].append(app)
            apps[app.applicant_id] = app
        for m in range(1, scen.months + 1):
            tc.step(m, by_month[m])
        for att in tc.attributions:
            if att["primary"]["cause"] != "combined_errors":
                continue
            app = apps[att["applicant_id"]]
            fix, n = smallest_flip(app, tc.snapshots[att["decision_month"]], config)
            planted = {(f["source"], f["field"]) for f in app.faults}
            cases.append({"seed": seed, "applicant_id": app.applicant_id, "corrections_available": n,
                          "smallest_set": [{"kind": k, "source": s, "field": f} for k, s, f in fix] if fix else None,
                          "set_size": len(fix) if fix else None,
                          "includes_a_planted_lie": bool(fix) and any((s, f) in planted or (k == "supply" and (s, "*") in planted)
                                                                    for k, s, f in fix),
                          "planted_faults": app.faults})
        print("seed", seed, "combined cases so far", len(cases), f"{time.time() - t0:.0f}s", flush=True)
    sizes = Counter(c["set_size"] for c in cases)
    summary = {"cases": len(cases), "resolved": sum(1 for c in cases if c["smallest_set"]),
               "by_set_size": {str(k): v for k, v in sorted(sizes.items(), key=lambda x: (x[0] is None, x[0] or 0))},
               "resolved_including_a_planted_lie": sum(1 for c in cases if c["includes_a_planted_lie"]),
               "max_set_tried": MAX_SET}
    out = {"what": "Smallest set of corrections that flips each 'several errors together' bad approval (sealed draws, frozen engine)",
           "engine_fingerprint_sha256": fingerprint, "seeds": SEEDS, "summary": summary, "cases": cases}
    OUT.write_text(json.dumps(out, indent=2, default=str))
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
