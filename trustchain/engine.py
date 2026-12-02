"""The decision engine.

    documents -> facts with provenance -> Bayesian evidence fusion -> policy rules
    -> expected default risk over the competing versions of the facts
    -> decision with a statistical guarantee -> refer only if a human's answer is worth its cost

Every step is recorded in a machine-readable trace.
"""

import itertools
import json
import math
from dataclasses import dataclass, field
from pathlib import Path

from .evidence import extract, facts_as_dicts, reconcile
from .guard import sanitize
from .policy import check

ROOT = Path(__file__).resolve().parent.parent


def load_config(domain="credit"):
    return json.loads((ROOT / "domains" / f"{domain}.json").read_text())


@dataclass
class EngineSettings:
    use_provenance: bool = True        # learned, situation-specific source reliability + independence
    refer_on_uncertainty: bool = True  # ask a human when the expected value of information beats its cost
    use_policy: bool = True
    use_guard: bool = True             # quarantine documents that try to instruct the AI
    weak_evidence_floor: float = 0.75
    max_uncertain_fields: int = 3
    name: str = "TrustChain"


@dataclass
class EngineState:
    config: dict
    model: object
    reliability: object
    thresholds: dict
    settings: EngineSettings = field(default_factory=EngineSettings)


def _shift(p, offset):
    p = min(max(p, 1e-6), 1 - 1e-6)
    return 1 / (1 + math.exp(-(math.log(p / (1 - p)) + offset)))


def _ev(p, amount, econ):
    """Expected profit of approving: margin if repaid, loss if it defaults."""
    return amount * (econ["margin"] * (1 - p) - econ["loss_given_default"] * p)


def decide(app, state, month=None, explain=True):
    """app: {'applicant_id', 'documents'}. Returns the full decision trace."""
    cfg, s, econ = state.config, state.settings, state.config["economics"]
    security = app.get("security") or {"flags": [], "quarantined": []}
    if "facts" in app:          # already read (e.g. by the LLM reader for free-text documents)
        facts, notes = app["facts"], dict(app.get("notes", {}))
    else:
        docs = app["documents"]
        if s.use_guard:
            docs, security = sanitize(docs)
        facts, notes = extract(docs, cfg)
    for src in security["quarantined"]:
        notes[src] = "Quarantined: the document contains text addressed to the AI, so none of its figures were used."
    rec = reconcile(facts, cfg, state.reliability, use_provenance=s.use_provenance)
    values = {f: r.value for f, r in rec.items()}

    # --- what is in doubt -------------------------------------------------------------------
    conflicts, missing, weak = [], [], []
    for f, r in rec.items():
        spec = cfg["fields"][f]
        if r.status in {"resolved_conflict", "unresolved_conflict"}:
            conflicts.append({"field": f, "label": spec["label"], "status": r.status, "used_value": r.value,
                              "confidence": r.confidence, "trusted": r.chosen, "overruled": r.rejected,
                              "hypotheses": r.hypotheses, "candidates": r.candidates,
                              "material": bool(spec.get("critical"))})
        if r.status == "missing" and spec.get("critical"):
            missing.append({"field": f, "label": spec["label"], "expected_from": spec["sources"]})
        if spec.get("critical") and r.status in {"single_source", "agreed"}:
            best = max(state.reliability.mean(src, f) for src in r.chosen)
            if best < s.weak_evidence_floor:
                weak.append({"field": f, "label": spec["label"], "sources": r.chosen, "best_reliability": round(best, 3)})
    for src, note in notes.items():
        missing.append({"field": "*", "label": cfg["sources"][src]["label"], "expected_from": [src], "note": note})

    # --- policy rules on the most probable facts -------------------------------------------
    inc = rec["income"]
    env = dict(values)
    env["income_settled"] = inc.status in {"agreed", "single_source", "missing"} or (
        inc.status == "resolved_conflict" and any(cfg["sources"][c]["controlled_by"] == "independent" for c in inc.chosen))
    policy = check(cfg["policy"], env) if s.use_policy else []

    # --- expected risk over the competing versions of the facts ------------------------------
    uncertain = _uncertain_fields(rec, missing, weak, cfg, state.model)[: s.max_uncertain_fields]
    scenarios = []
    for combo in itertools.product(*[u["options"] for u in uncertain]):
        vals, w = dict(values), 1.0
        for u, (v, pr) in zip(uncertain, combo):
            vals[u["field"]] = v
            w *= pr
        scenarios.append((vals, w))
    if not scenarios:
        scenarios = [(values, 1.0)]
    raws = state.model.raw([v for v, _ in scenarios])
    ps = [_shift(float(r), state.model.offset) for r in raws]
    total_w = sum(w for _, w in scenarios)
    p = sum(pi * w for pi, (_, w) in zip(ps, scenarios)) / total_w
    raw_best = float(state.model.raw([values])[0])

    p_star = econ["margin"] / (econ["margin"] + econ["loss_given_default"])     # break-even risk
    approve_line = min(state.thresholds["approve_below"], p_star)
    model_region = "APPROVE" if p <= approve_line else "REJECT"
    amount = values.get("amount") or 0.0

    # Expected value of perfect information: how much better could we decide if a human told us the truth?
    ev_now = max(_ev(p, amount, econ), 0.0) if model_region == "APPROVE" else 0.0
    ev_informed = sum(w * (max(_ev(pi, amount, econ), 0.0) if pi <= approve_line else 0.0)
                      for pi, (_, w) in zip(ps, scenarios)) / total_w
    evpi = ev_informed - ev_now
    voi = {"uncertain_fields": [{"field": u["field"], "options": [{"value": v, "probability": round(pr, 4)}
                                                                  for v, pr in u["options"]]} for u in uncertain],
           "risk_by_scenario": [{"values": {u["field"]: sv[u["field"]] for u in uncertain},
                                 "probability": round(w / total_w, 4), "p_default": round(pi, 4)}
                                for pi, (sv, w) in zip(ps, scenarios)] if uncertain else [],
           "expected_value_of_information": round(evpi, 2), "review_cost": econ["review_cost"],
           "worth_a_review": bool(uncertain and s.refer_on_uncertainty and evpi > econ["review_cost"])}

    # --- combine ----------------------------------------------------------------------------
    triggers = []
    for r in policy:
        if r["effect"] and r["status"] == "failed":
            triggers.append({"kind": "policy", "decision": r["effect"], "detail": f"{r['id']} {r['name']}: {r['why']}"})
        elif r["status"] == "cannot_evaluate":
            triggers.append({"kind": "policy", "decision": "REFER",
                             "detail": f"{r['id']} {r['name']} could not be checked ({r['missing_input']} missing)."})
    if security["flags"]:
        f0 = security["flags"][0]
        label = cfg["sources"].get(f0["source"], {}).get("label", f0["source"])
        triggers.append({"kind": "security", "decision": "REFER",
                         "detail": (f"Possible manipulation: the {label.lower()} contains text addressed to the AI "
                                    f"(line {f0['line']}: \"{f0['text'][:90]}\"). The document was quarantined and "
                                    "the case goes to a human for a fraud check.")})
    if voi["worth_a_review"]:
        names = ", ".join(cfg["fields"][u["field"]]["label"].lower() for u in uncertain)
        triggers.append({"kind": "uncertain_evidence", "decision": "REFER",
                         "detail": (f"The true {names} could change the decision: a review is worth "
                                    f"{evpi:.0f} against a cost of {econ['review_cost']}.")})

    decision = model_region
    if any(t["decision"] == "REJECT" for t in triggers):
        decision = "REJECT"
    elif voi["worth_a_review"] or security["flags"]:
        decision = "REFER"
    elif model_region == "APPROVE" and any(t["decision"] == "REFER" for t in triggers):
        decision = "REFER"

    th = state.thresholds
    reasons = [_region_reason(model_region, p, approve_line, uncertain)] + [t["detail"] for t in triggers]
    factors = state.model.contributions(values) if explain else []
    return {
        "applicant_id": app["applicant_id"], "month": month, "engine": s.name,
        "extraction": app.get("extraction_log"),
        "security": security,
        "evidence": facts_as_dicts(facts, cfg, state.reliability),
        "reconciled": {f: r.to_dict() for f, r in rec.items()},
        "conflicts": conflicts, "missing": missing, "weak_evidence": weak,
        "policy": policy,
        "model": {"version": state.model.version, "p_default": round(p, 4), "raw_score": round(raw_best, 4),
                  "label_shift_offset": round(state.model.prior_offset, 4),
                  "outcome_correction": round(state.model.residual, 4), "top_factors": factors},
        "value_of_information": voi,
        "confidence": {"region": model_region, "approve_below": round(approve_line, 4),
                       "break_even_risk": round(p_star, 4), "guaranteed_threshold": th["approve_below"],
                       "guarantee": (f"Auto-approvals are kept below a {th['target_default']:.0%} default rate "
                                     f"with {th['confidence']:.0%} confidence (Learn-then-Test on {th['n']} loans), "
                                     f"and only loans with positive expected profit are approved.")},
        "triggers": triggers,
        "decision": decision,
        "reasons": reasons,
        "predicted": {"p_default": round(p, 4), "expected_outcome": "default" if p >= 0.5 else "repay"},
    }


def _uncertain_fields(rec, missing, weak, cfg, model, sure=0.97):
    """Critical facts whose true value is in doubt, as [(value, probability)] options."""
    out, seen = [], set()
    for f, r in rec.items():
        spec = cfg["fields"][f]
        if spec.get("critical") and len(r.hypotheses) > 1 and r.confidence < sure:
            out.append({"field": f, "options": [(h["value"], h["probability"]) for h in r.hypotheses[:2]],
                        "doubt": 1 - r.confidence})
            seen.add(f)
    for m in missing:
        f = m["field"]
        if f == "*" or f in seen:
            continue
        spec = cfg["fields"][f]
        if spec["type"] == "numeric":
            lo, hi = model.quantiles[f]
            out.append({"field": f, "options": [(lo, 0.5), (hi, 0.5)], "doubt": 0.5})
        else:
            out.append({"field": f, "options": [("no", 0.5), (spec.get("risk_value", "yes"), 0.5)], "doubt": 0.5})
        seen.add(f)
    for w in weak:
        f = w["field"]
        if f in seen:
            continue
        spec, cur, r = cfg["fields"][f], rec[f].value, w["best_reliability"]
        if spec["type"] == "numeric":
            lo, hi = model.quantiles[f]
            alt = lo if spec.get("risk_direction") == "lower_riskier" else hi
        else:
            alt = spec.get("risk_value", cur)
        if alt != cur:
            out.append({"field": f, "options": [(cur, r), (alt, 1 - r)], "doubt": 1 - r})
    out.sort(key=lambda u: -u["doubt"])
    return out


def _region_reason(reg, p, line, uncertain):
    basis = " (averaged over the competing versions of the evidence)" if uncertain else ""
    if reg == "APPROVE":
        return f"Expected default risk {p:.1%}{basis} is below the approval line {line:.1%}."
    return f"Expected default risk {p:.1%}{basis} is above the approval line {line:.1%}."
