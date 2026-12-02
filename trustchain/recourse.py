"""What would change the decision? (actionable recourse)

For an application that was not approved, search for the smallest realistic change that the
applicant could make, one lever at a time, and re-run the full engine for each candidate:

  * borrow less (the loan amount, down to 30% of the request);
  * repay over a longer term (up to 72 months, the longest term in the data);
  * clear part of the existing debt;
  * prove the income claimed on the form with an independent document (offered only when the
    documents disagree about income).

Each suggestion is a real engine decision, not a heuristic, so it respects the policy rules,
the risk model and the approval guarantee. Nothing is suggested for a case the guard flagged:
a tampered document must go to a person first.
"""

from .engine import decide
from .evidence import Fact


def _with(facts, field, value, sources=None):
    out = []
    for f in facts:
        if f.field == field and (sources is None or f.source in sources):
            out.append(Fact(f.field, f.source, value, f.line, f.quote))
        else:
            out.append(f)
    return out


def _run(app, facts, state, month):
    t = decide({**app, "facts": facts}, state, month=month, explain=False)
    return t["decision"], t["model"]["p_default"]


def suggest(app, trace, state, month=None):
    if trace["decision"] == "APPROVE":
        return {"needed": False, "options": [], "note": None}
    if (trace.get("security") or {}).get("flags"):
        return {"needed": True, "options": [], "note": "A document tried to instruct the AI, so a person must review the "
                                                        "case before any change is considered."}
    facts, rec = app["facts"], trace["reconciled"]
    val = lambda f: (rec.get(f) or {}).get("value")
    options = []

    amount, term, debt = val("amount"), val("time"), val("debt")
    if amount:
        for k in range(95, 29, -5):
            a = round(amount * k / 100 / 5) * 5
            d, p = _run(app, _with(facts, "amount", float(a)), state, month)
            if d == "APPROVE":
                options.append({"lever": "amount", "text": f"Borrow {a:,.0f} instead of {amount:,.0f}",
                                "from": amount, "to": a, "change": round(a / amount - 1, 3), "p_default": p})
                break
    if term and term < 72:
        for t in sorted({x for x in range(int(term) + 6, 73, 6)} | {72}):
            d, p = _run(app, _with(facts, "time", float(t)), state, month)
            if d == "APPROVE":
                options.append({"lever": "time", "text": f"Repay over {t} months instead of {term:.0f}",
                                "from": term, "to": t, "change": round(t / term - 1, 3), "p_default": p})
                break
    if debt and debt > 0:
        for k in (75, 50, 25, 0):
            nd = round(debt * k / 100 / 50) * 50
            d, p = _run(app, _with(facts, "debt", float(nd)), state, month)
            if d == "APPROVE":
                options.append({"lever": "debt", "text": f"Bring existing debt down to {nd:,.0f} from {debt:,.0f}",
                                "from": debt, "to": nd, "change": round(nd / debt - 1, 3) if debt else -1, "p_default": p})
                break
    inc = next((c for c in trace["conflicts"] if c["field"] == "income"), None)
    if inc:
        claimed = next((c["value"] for c in inc["candidates"] if c["source"] == "application_form"), None)
        if claimed is not None:
            d, p = _run(app, _with(facts, "income", float(claimed)), state, month)
            if d == "APPROVE":
                options.append({"lever": "proof", "text": f"Show independent proof (such as payslips or an employer letter) of the "
                                                          f"monthly income of {claimed:,.0f} claimed on the form",
                                "from": inc["used_value"], "to": claimed, "change": None, "p_default": p})
    options.sort(key=lambda o: abs(o["change"]) if o["change"] is not None else 0.5)
    return {"needed": True, "options": options,
            "note": None if options else "No single realistic change (a smaller loan, a longer term, less debt or proof of "
                                         "income) would lead to approval."}
