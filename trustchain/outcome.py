"""'Report what happened' for an application checked in this session.

Months after a decision the real outcome arrives. Here the user supplies it (repaid or not, and
optionally which document told the truth about each disputed figure). TrustChain then does what it does in the
18-month replay, on this one case:

  1. compares its predicted risk with the outcome (Brier score);
  2. attributes the error by counterfactual re-runs: the decision is re-made with each disputed
     figure corrected to the true value, to see whether that figure changed the outcome;
  3. updates the situation-specific reliability of every source involved;
  4. records the outcome and the attribution in the hash-chained ledger;
  5. re-checks the same application with what it has just learned.

Changes live in the session copy, so later checks in the same session use them too. The counterfactual re-runs
use the source trust as it was when the application was decided, and each application's outcome is learned from
once: reporting it again returns the first result and changes nothing.
"""

from itertools import combinations

from . import store
from .attribution import fact_correct
from .engine import decide
from .evidence import Fact, directions
from .review import _lock, _s, decision_state, live_input, live_trace, session_state


MAX_SET = 4   # largest set of figures tried together, as in scripts/run_combined_errors.py


def _summary(t):
    return {"decision": t["decision"], "p_default": t["model"]["p_default"],
            "confidence": {c["field"]: c["confidence"] for c in t["conflicts"]},
            "believed": {c["field"]: c["trusted"] for c in t["conflicts"]}}


def _again(earlier):
    if earlier.get("pending"):
        raise ValueError("This outcome is already being recorded; it is learned from once.")
    return {**earlier, "already_reported": True}


def report(applicant_id, outcome, right=None):
    """right: {field: the source that told the truth about it}."""
    if outcome not in {"repaid", "default"}:
        raise ValueError("outcome must be 'repaid' or 'default'")
    t, app = live_trace(applicant_id), live_input(applicant_id)
    if not t or not app:
        raise KeyError(applicant_id)
    with _lock:
        earlier = _s().get("reported", {}).get(applicant_id)
    if earlier:
        return _again(earlier)
    cfg = store.config()
    right = {f: s for f, s in (right or {}).items() if s}
    p, y = t["model"]["p_default"], 1 if outcome == "default" else 0
    month = t["month"]

    # 1. prediction against reality
    approved = t["decision"] == "APPROVE"
    if approved and y:
        verdict = "wrong_approval"
    elif approved:
        verdict = "correct_approval"
    elif t["decision"] == "REJECT":
        verdict = "correct_rejection" if y else "rejected_a_good_customer"
    else:
        verdict = "referred_default" if y else "referred_repaid"

    # true value of each disputed figure, and which sources got it wrong
    truths = {}
    for fld, good in right.items():
        rec = t["reconciled"].get(fld)
        vals = {c["source"]: c["value"] for c in (rec or {}).get("candidates", [])}
        if good in vals:
            spec = cfg["fields"][fld]
            truths[fld] = (vals[good], vals, [s_ for s_, v in vals.items() if not fact_correct(v, vals[good], spec)])

    # 2. counterfactual attribution: correct one disputed figure at a time
    state = decision_state(applicant_id)
    replayed_with = "the source trust used when the application was decided"
    if state is None:
        state, replayed_with = session_state(), "the current source trust (the decision-time copy is no longer kept)"
    def redecide(fields):
        """Decide again with every wrong figure of these fields replaced by its true value."""
        fix = {f: (truths[f][0], truths[f][2]) for f in fields}
        facts = [Fact(f.field, f.source, fix[f.field][0] if (f.field in fix and f.source in fix[f.field][1]) else f.value,
                      f.line, f.quote) for f in app["facts"]]
        return decide({**app, "facts": facts}, state, month=month, explain=False)["decision"]

    causes = []
    wrong_fields = [fld for fld, (_v, _vals, wrong_srcs) in truths.items() if wrong_srcs]
    for fld in wrong_fields:
        true_val, vals, wrong_srcs = truths[fld]
        cf = redecide([fld])
        for src in wrong_srcs:
            causes.append({"cause": "evidence_error", "source": src, "field": fld, "reported": vals[src], "true": true_val,
                           "counterfactual_decision": cf, "flips_decision": cf != t["decision"]})
    # 2b. no single corrected figure changes the decision: find the smallest set of figures that does together
    if len(wrong_fields) >= 2 and not any(c["flips_decision"] for c in causes):
        for k in range(2, min(MAX_SET, len(wrong_fields)) + 1):
            hit = next(((combo, cf) for combo in combinations(wrong_fields, k)
                        if (cf := redecide(combo)) != t["decision"]), None)
            if hit:
                combo, cf = hit
                causes.append({"cause": "combined_errors", "fields": list(combo),
                               "sources": sorted({s_ for f in combo for s_ in truths[f][2]}),
                               "counterfactual_decision": cf, "flips_decision": True,
                               "detail": f"No single figure changed the decision; correcting these {k} together does."})
                break
    if not causes:
        line = t["confidence"]["approve_below"]
        if verdict == "wrong_approval":
            causes.append({"cause": "accepted_risk", "detail": f"The predicted risk {p:.1%} was below the {line:.0%} "
                           "approval line; some approved loans are expected to default."})
        elif verdict == "rejected_a_good_customer":
            causes.append({"cause": "accepted_risk", "detail": f"The predicted risk {p:.1%} was above the line; "
                           "a cautious rejection that turned out unnecessary."})

    # 3. learn: who was right on each disputed figure
    changes = []
    with _lock:
        earlier = _s().get("reported", {}).get(applicant_id)
        if earlier:   # a second report of the same outcome arrived meanwhile: learn once
            return _again(earlier)
        _s().setdefault("reported", {})[applicant_id] = {"pending": True}
        rel = _s()["reliability"]
        for fld, (truth, vals, _w) in truths.items():
            spec = cfg["fields"][fld]
            dirs = directions(vals, spec) or {}
            for src, v in vals.items():
                ok = fact_correct(v, truth, spec)
                d = dirs.get(src)
                before = rel.mean(src, fld, d) if d else rel.mean(src, fld)
                if d:
                    rel.update(src, fld, ok, d)
                rel.update(src, fld, ok)
                after = rel.mean(src, fld, d) if d else rel.mean(src, fld)
                changes.append({"source": src, "source_label": cfg["sources"][src]["label"], "field": fld,
                                "context": f"when it reports a {d} value" if d in ("higher", "lower") else "overall",
                                "was_right": bool(ok), "before": round(before, 4), "after": round(after, 4)})

        # 4. ledger
        led = _s()["ledger"]
        e1 = led.append("outcome", month, {"applicant_id": applicant_id, "actual": outcome, "predicted_p_default": p,
                                           "brier": round((p - y) ** 2, 4), "verdict": verdict, "source": "web report"})
        e2 = led.append("attribution", month, {"applicant_id": applicant_id, "causes": causes,
                                               "reliability_changes": changes})
        log = _s().setdefault("outcomes", [])
        log.append((p, y))
        verify = led.verify()

    # 5. re-check the same application with what was just learned
    again = decide(app, session_state(), month=month, explain=False)
    n = len(log)
    result = {"applicant_id": applicant_id, "verdict": verdict, "predicted_p_default": p, "actual": outcome,
            "brier": round((p - y) ** 2, 4), "causes": causes, "changes": changes,
            "before": _summary(t), "after": _summary(again),
            "session_calibration": {"reports": n, "mean_brier": round(sum((a - b) ** 2 for a, b in log) / n, 4)},
            "ledger_entries": [e1["index"], e2["index"]], "ledger_valid": verify["valid"],
            "counterfactuals_used": replayed_with}
    with _lock:
        _s()["reported"][applicant_id] = result
    return result
