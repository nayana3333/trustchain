"""Plain-language explanation of a decision trace.

The default writer is deterministic and works offline, so every statement in it can
be traced to a field in the trace. If GROQ_API_KEY is set, an LLM can rewrite the same
facts more fluently; it is given only the trace, and is told not to add facts.
"""

import json
import os

import httpx

LABEL = {"application_form": "the application form", "bank_statement": "the bank statement",
         "credit_bureau": "the credit bureau", "employer": "the employer"}


def _fmt(v):
    if isinstance(v, float):
        return f"{v:,.0f}" if abs(v) >= 10 else f"{v:g}"
    return str(v)


def template(trace):
    lines = []
    d = trace["decision"]
    final = trace.get("final", {})
    lines.append(f"Decision: {d}" + (f", then {final['decision']} by a human reviewer" if final.get("decided_by") == "human" else "") + ".")
    for c in trace["conflicts"]:
        hyps = c["hypotheses"]
        top = hyps[0]
        alt = hyps[1] if len(hyps) > 1 else None
        s = (f"{c['label']} was disputed: {', '.join(LABEL[x] for x in top['sources'])} said {_fmt(top['value'])}")
        if alt:
            s += f", while {', '.join(LABEL[x] for x in alt['sources'])} said {_fmt(alt['value'])}"
        s += (f". Based on how often each source has been right in this situation, the first version is "
              f"{top['probability']:.0%} likely.")
        lines.append(s)
    for m in trace["missing"]:
        lines.append(f"Missing: {m['label']}" + (f" ({m['note']})" if m.get("note") else "") + ".")
    failed = [p for p in trace["policy"] if p["status"] != "passed"]
    if failed:
        lines.append("Policy: " + "; ".join(f"{p['id']} {p['name']} {p['status'].replace('_', ' ')}" for p in failed) + ".")
    else:
        lines.append("All policy rules passed.")
    lines.append(trace["reasons"][0])
    voi = trace.get("value_of_information", {})
    if voi.get("uncertain_fields"):
        lines.append(f"Checking the disputed facts with a human was worth {voi['expected_value_of_information']:.0f} "
                     f"against a review cost of {voi['review_cost']}, so the engine "
                     + ("asked for a review." if voi["worth_a_review"] else "decided without one."))
    if trace.get("outcome"):
        o = trace["outcome"]
        lines.append(f"Outcome: the loan was {o['actual']} (predicted risk was {o['predicted_p_default']:.0%}).")
    if trace.get("attribution"):
        p = trace["attribution"]["primary"]
        if p["cause"] == "evidence_error":
            lines.append(f"Audit: the decision was wrong because {LABEL[p['source']]} reported {p['field']} as "
                         f"{_fmt(p['reported'])} instead of {_fmt(p['true'])}; with the correct value the engine "
                         f"would have said {p['counterfactual_decision']}.")
        elif p["cause"] == "calibration_drift":
            lines.append("Audit: the evidence was right, but risk was under-estimated at the time; today's "
                         "recalibrated engine would not approve this loan.")
        elif p["cause"] == "accepted_risk":
            lines.append("Audit: even with perfect evidence the engine would approve again. This was a priced-in risk.")
        else:
            lines.append(f"Audit: cause = {p['cause'].replace('_', ' ')}.")
    return " ".join(lines)


def explain(trace, use_llm=True):
    text = template(trace)
    key = os.getenv("GROQ_API_KEY")
    if not (use_llm and key):
        return {"text": text, "writer": "template"}
    try:
        compact = {k: trace[k] for k in ["decision", "conflicts", "missing", "policy", "reasons", "value_of_information"]
                   if k in trace}
        r = httpx.post("https://api.groq.com/openai/v1/chat/completions",
                       headers={"Authorization": "Bearer " + key},
                       json={"model": os.getenv("GROQ_MODEL", "openai/gpt-oss-20b"), "temperature": 0,
                             "max_completion_tokens": 400,
                             "messages": [{"role": "system", "content":
                                           "Rewrite the draft explanation of a loan decision for the applicant's case "
                                           "officer in 4-6 plain sentences. Use only facts in the draft and trace. "
                                           "Do not add facts, numbers or advice."},
                                          {"role": "user", "content": json.dumps({"draft": text, "trace": compact},
                                                                                 default=str)[:12000]}]},
                       timeout=15)
        r.raise_for_status()
        out = r.json()["choices"][0]["message"]["content"].strip()
        return {"text": out or text, "writer": "llm", "draft": text}
    except Exception as exc:  # network or quota problems fall back to the offline writer
        return {"text": text, "writer": "template", "llm_error": type(exc).__name__}
