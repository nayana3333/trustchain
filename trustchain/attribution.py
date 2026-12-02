"""Error attribution by counterfactual replay.

When an approved loan defaults, an audit recovers the true values. TrustChain then
asks, for each possible cause, "had this been right, would the decision have
changed?" and re-runs the exact decision procedure with that one thing corrected:

1. evidence_error   - one source reported a wrong value (correct that source only)
2. missing_evidence - a source was silent (supply what it would have said)
3. calibration_drift- the risk thresholds were stale (decide again with today's)
4. accepted_risk    - even with perfect evidence and current thresholds the loan
                      would be approved: the model took a known, priced-in risk
"""

import copy
import math

from .data import render_documents
from .engine import decide


def fact_correct(value, truth, spec):
    if truth is None or (isinstance(truth, float) and math.isnan(truth)):
        return None
    if spec["type"] != "numeric":
        return value == truth
    tol = max(spec.get("abs_tol", 0), 1.5 * spec.get("rel_tol", 0) * abs(truth), 0.5)
    return abs(float(value) - float(truth)) <= tol


def wrong_facts(sources, truth, config):
    out = []
    for src, fields in sources.items():
        for fld, val in fields.items():
            ok = fact_correct(val, truth.get(fld), config["fields"][fld])
            if ok is False:
                out.append({"source": src, "field": fld, "reported": val, "true": truth.get(fld)})
    return out


def _true_source(src, truth, config):
    return {f: truth[f] for f, spec in config["fields"].items()
            if src in spec["sources"] and truth.get(f) is not None
            and not (isinstance(truth.get(f), float) and math.isnan(truth[f]))}


def _redecide(aid, sources, state):
    trace = decide({"applicant_id": aid, "documents": render_documents(aid, sources)}, state, explain=False)
    return trace["decision"]


def attribute(applicant, original_decision, state_then, state_now, config):
    """Return ranked causes for a wrong approval. state_then is a snapshot from decision time."""
    aid, srcs, truth = applicant.applicant_id, applicant.sources, applicant.truth
    causes = []
    for wf in wrong_facts(srcs, truth, config):
        fixed = copy.deepcopy(srcs)
        fixed[wf["source"]][wf["field"]] = truth[wf["field"]]
        new = _redecide(aid, fixed, state_then)
        causes.append({"cause": "evidence_error", "source": wf["source"], "field": wf["field"],
                       "reported": wf["reported"], "true": wf["true"], "flips_decision": new != original_decision,
                       "counterfactual_decision": new})
    for src in config["sources"]:
        if src not in srcs:
            filled = copy.deepcopy(srcs)
            filled[src] = _true_source(src, truth, config)
            new = _redecide(aid, filled, state_then)
            causes.append({"cause": "missing_evidence", "source": src, "field": "*",
                           "flips_decision": new != original_decision, "counterfactual_decision": new})
    perfect = {s: _true_source(s, truth, config) for s in config["sources"]}
    with_truth_then = _redecide(aid, perfect, state_then)
    with_truth_now = _redecide(aid, perfect, state_now)
    if with_truth_then == original_decision and with_truth_now != original_decision:
        causes.append({"cause": "calibration_drift", "source": None, "field": None, "flips_decision": True,
                       "counterfactual_decision": with_truth_now})
    if with_truth_then == original_decision and with_truth_now == original_decision:
        causes.append({"cause": "accepted_risk", "source": None, "field": None, "flips_decision": False,
                       "counterfactual_decision": with_truth_now})
    rank = {"evidence_error": 0, "missing_evidence": 1, "calibration_drift": 2, "accepted_risk": 3}
    causes.sort(key=lambda c: (not c["flips_decision"], rank[c["cause"]]))
    flipping = [c for c in causes if c["flips_decision"]]
    if flipping:
        primary = flipping[0]
    elif any(c["cause"] == "accepted_risk" for c in causes):
        primary = next(c for c in causes if c["cause"] == "accepted_risk")
    else:
        # Perfect evidence would change the decision, but no single correction does on its own.
        primary = {"cause": "combined_errors", "source": None, "field": None, "flips_decision": True,
                   "counterfactual_decision": with_truth_then}
    return {"primary": primary, "causes": causes, "decision_with_true_evidence": with_truth_then}
