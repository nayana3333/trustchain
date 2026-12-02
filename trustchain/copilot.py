"""Audit copilot: a LangGraph tool-calling agent that answers questions about decisions.

It never invents facts: every answer has to come from tool results, which read the
decision traces, the hash-chained ledger, the learned source reliability, the evaluation
results, a counterfactual "what if" re-run of the engine, and the credit policy manual
(retrieved with BM25 - the RAG step). Each answer comes back with the tool calls it made,
token usage, latency and estimated cost.

Graph:  agent --(tool calls?)--> tools --> agent ... --> END
"""

import json
import re
import time
from pathlib import Path
from typing import TypedDict

from langgraph.graph import END, START, StateGraph
from rank_bm25 import BM25Okapi

from . import store
from .data import render_documents
from .engine import decide
from .llm import AGENT_MODEL, chat

ROOT = Path(__file__).resolve().parent.parent
SRC_NAMES = {"application_form": "Application form", "bank_statement": "Bank statement",
             "credit_bureau": "Credit bureau", "employer": "Employer"}

SYSTEM = """You are TrustChain's audit copilot. You help credit officers and auditors understand loan decisions made by the TrustChain engine.
Rules:
- Use the tools to look things up. Answer ONLY from tool results; never guess numbers, ids or reasons.
- Cite what you used: applicant ids, ledger entry numbers (as "ledger #123") and policy sections (as "policy §5").
- Only cite a ledger entry number if that exact number appears in a tool result. Never invent ids or numbers.
- Money amounts are in the dataset's own units, not dollars or rupees: write them as plain numbers.
- Be concise: 2-6 sentences, plain language, no citation markup. If the tools cannot answer, say so.
- The evaluation is an 18-month replay of real loans with simulated evidence documents; say so if asked about real customers."""


# ----------------------------------------------------------------------------- policy retrieval (RAG)
def _policy_chunks():
    text = (ROOT / "docs" / "credit_policy.md").read_text(encoding="utf-8")
    parts = re.split(r"\n## ", text)
    chunks = []
    for p in parts[1:]:
        title, _, body = p.partition("\n")
        num = title.split(".")[0].strip()
        chunks.append({"section": num, "title": title.strip(), "text": body.strip()})
    return chunks


_CHUNKS = _policy_chunks()
_BM25 = BM25Okapi([re.findall(r"\w+", (c["title"] + " " + c["text"]).lower()) for c in _CHUNKS])


def search_policy(query: str, k: int = 3):
    """Retrieve the policy sections most relevant to a question."""
    scores = _BM25.get_scores(re.findall(r"\w+", query.lower()))
    best = sorted(range(len(_CHUNKS)), key=lambda i: -scores[i])[:k]
    return [{"section": _CHUNKS[i]["section"], "title": _CHUNKS[i]["title"], "text": _CHUNKS[i]["text"],
             "score": round(float(scores[i]), 2)} for i in best if scores[i] > 0]


# ----------------------------------------------------------------------------- tools
def _compact(t):
    return {
        "applicant_id": t["applicant_id"], "month": t["month"], "decision": t["decision"],
        "final": t.get("final"), "p_default": t["model"]["p_default"], "reasons": t["reasons"],
        "conflicts": [{"field": c["field"], "status": c["status"], "used_value": c["used_value"],
                       "versions": [{"value": h["value"], "sources": h["sources"], "probability": h["probability"]}
                                    for h in c["hypotheses"]]} for c in t["conflicts"]],
        "missing": [m["label"] for m in t["missing"]],
        "policy_failed": [f"{p['id']} {p['name']}: {p['status']}" for p in t["policy"] if p["status"] != "passed"],
        "value_of_information": {k: t.get("value_of_information", {}).get(k) for k in
                                 ("expected_value_of_information", "review_cost", "worth_a_review")},
        "outcome": t.get("outcome"), "attribution": t.get("attribution", {}).get("primary") if t.get("attribution") else None,
        "attribution_ledger_index": t.get("attribution", {}).get("ledger_index") if t.get("attribution") else None,
        "decision_ledger_index": t.get("ledger_index"),
    }


def get_decision(applicant_id: str):
    """Full summary of one decision: evidence conflicts, missing facts, policy results, risk, reasons, outcome, error attribution and ledger entry numbers."""
    from .review import lookup
    t = lookup(applicant_id)
    return _compact(t) if t else {"error": f"No decision for {applicant_id}"}


def find_decisions(decision: str = "", outcome: str = "", month: int = 0, has_conflict: bool = False,
                   cause: str = "", limit: int = 10):
    """List decisions matching filters. decision: APPROVE/REFER/REJECT; outcome: default/repaid; cause: evidence_error/calibration_drift/accepted_risk/combined_errors/missing_evidence."""
    rows = []
    for t in store.traces().values():
        if decision and t["decision"] != decision.upper():
            continue
        if outcome and t.get("outcome", {}).get("actual") != outcome:
            continue
        if month and t["month"] != month:
            continue
        if has_conflict and not t["conflicts"]:
            continue
        if cause and (t.get("attribution", {}).get("primary", {}).get("cause") != cause):
            continue
        rows.append({"applicant_id": t["applicant_id"], "month": t["month"], "decision": t["decision"],
                     "p_default": t["model"]["p_default"], "outcome": t.get("outcome", {}).get("actual"),
                     "cause": t.get("attribution", {}).get("primary", {}).get("cause"),
                     "decision_ledger_index": t.get("ledger_index"),
                     "attribution_ledger_index": t.get("attribution", {}).get("ledger_index")})
    return {"total": len(rows), "rows": rows[: max(1, min(limit, 25))]}


def what_if(applicant_id: str, field: str, value: str):
    """Counterfactual: re-run the engine (as it stands today) on this application with one fact changed in every source that reports it. Returns the new decision and risk."""
    from .review import lookup
    t = lookup(applicant_id)
    if not t:
        return {"error": f"No decision for {applicant_id}"}
    cfg = store.config()
    if field not in cfg["fields"]:
        return {"error": f"Unknown field {field}. Known: {sorted(cfg['fields'])}"}
    spec = cfg["fields"][field]
    try:
        v = float(value) if spec["type"] == "numeric" else str(value)
    except ValueError:
        return {"error": f"{field} needs a number"}
    sources = {}
    for e in t["evidence"]:
        sources.setdefault(e["source"], {})[e["field"]] = e["value"]
    sources.setdefault("credit_bureau", {})
    for src in spec["sources"]:
        if src in sources:
            sources[src][field] = v
    orig_sources = {}
    for e in t["evidence"]:
        orig_sources.setdefault(e["source"], {})[e["field"]] = e["value"]
    base = decide({"applicant_id": t["applicant_id"], "documents": render_documents(t["applicant_id"], _fill(orig_sources))},
                  store.live_state(), explain=False)
    new = decide({"applicant_id": t["applicant_id"], "documents": render_documents(t["applicant_id"], _fill(sources))},
                 store.live_state(), explain=False)
    return {"applicant_id": t["applicant_id"], "changed": {field: v},
            "today_without_change": {"decision": base["decision"], "p_default": base["model"]["p_default"]},
            "today_with_change": {"decision": new["decision"], "p_default": new["model"]["p_default"],
                                  "reasons": new["reasons"]}}


def _fill(sources):
    out = {s: dict(v) for s, v in sources.items()}
    out.setdefault("application_form", {})
    out.setdefault("bank_statement", {})
    out.setdefault("credit_bureau", {})
    return out


def source_reliability(source: str = "", field: str = ""):
    """Learned reliability of each source per fact, overall and in specific disagreements (e.g. 'reports lower debt than the others')."""
    rows = [r for r in store.state()["reliability"].table()
            if (not source or r["source"] == source) and (not field or r["field"] == field)
            and (r["context"] == "overall" or r["evidence"] > 6)]
    return rows[:30]


def engine_alerts():
    """Alerts the engine raised on its own during the replay: unreliable sources, label shift (riskier applicants), outcome drift."""
    return [{"month": a["month"], "kind": a["kind"], "message": a["message"]} for a in store.summary()["alerts"]]


def verify_ledger():
    """Verify the hash chain of the audit ledger: is it intact, and how many decisions,
    outcomes and other records does it hold."""
    v = store.ledger().verify()
    counts = {}
    for e in store.ledger().entries:
        counts[e["type"]] = counts.get(e["type"], 0) + 1
    return {"chain_intact": v["valid"], "broken_at_entry": v["broken_at"],
            "decisions_recorded": counts.get("decision", 0),
            "total_entries_all_types": v["entries"], "entries_by_type": counts}


def ledger_entry(index: int):
    """Read one audit-ledger entry by its number."""
    es = store.ledger().entries
    return es[index] if 0 <= index < len(es) else {"error": "no such entry"}


def results_summary():
    """Headline evaluation results: TrustChain vs a fixed pipeline and ablations (defaults, profit, broken risk promises, evidence caught, attribution precision)."""
    s = store.summary()
    keys = ["approved_default_rate", "auto_approved_default_rate_after_shock", "months_over_target", "profit",
            "fault_values_corrected_overall", "refer_rate", "ece"]
    return {"note": "single 18-month replay (seed 7) on real loans with simulated evidence documents",
            "engines": {k: {kk: e[kk] for kk in keys} for k, e in s["engines"].items()},
            "attribution": {k: s["attribution"][k] for k in ("audited_defaults", "primary_cause_counts", "evidence_attribution_precision")}}


TOOLS = {f.__name__: f for f in [get_decision, find_decisions, what_if, source_reliability, engine_alerts,
                                 verify_ledger, ledger_entry, search_policy, results_summary]}
PARAMS = {
    "get_decision": {"applicant_id": ("string", "e.g. A00123")},
    "find_decisions": {"decision": ("string", "APPROVE, REFER or REJECT (optional)"), "outcome": ("string", "default or repaid (optional)"),
                       "month": ("integer", "1-18 (optional)"), "has_conflict": ("boolean", "only decisions with conflicting evidence"),
                       "cause": ("string", "primary cause of a bad approval (optional)"), "limit": ("integer", "max rows, default 10")},
    "what_if": {"applicant_id": ("string", "e.g. A00123"), "field": ("string", "income, expenses, debt, assets, records, seniority, job, amount, time, ..."),
                "value": ("string", "new value")},
    "source_reliability": {"source": ("string", "application_form, bank_statement, credit_bureau or employer (optional)"),
                           "field": ("string", "fact name (optional)")},
    "engine_alerts": {}, "verify_ledger": {}, "results_summary": {},
    "ledger_entry": {"index": ("integer", "ledger entry number")},
    "search_policy": {"query": ("string", "what to look up in the credit policy manual")},
}
REQUIRED = {"get_decision": ["applicant_id"], "what_if": ["applicant_id", "field", "value"],
            "ledger_entry": ["index"], "search_policy": ["query"]}


def tool_schemas():
    out = []
    for name, f in TOOLS.items():
        props = {k: {"type": t, "description": d} for k, (t, d) in PARAMS[name].items()}
        out.append({"type": "function", "function": {"name": name, "description": f.__doc__.strip(),
                                                     "parameters": {"type": "object", "properties": props,
                                                                    "required": REQUIRED.get(name, [])}}})
    return out


# ----------------------------------------------------------------------------- the LangGraph agent
class AgentState(TypedDict):
    messages: list
    steps: list
    usage: dict
    llm_calls: int
    llm_ms: float
    cost_usd: float


def _merge(a, b):
    return {k: a.get(k, 0) + b.get(k, 0) for k in set(a) | set(b)}


def agent_node(state: AgentState):
    res = chat(state["messages"], model=AGENT_MODEL, tools=tool_schemas(), max_tokens=900)
    msg = {"role": "assistant", "content": res["text"] or ""}
    if res.get("tool_calls"):
        msg["tool_calls"] = [{"id": c["id"], "type": "function",
                              "function": {"name": c["name"], "arguments": c["arguments"]}} for c in res["tool_calls"]]
    return {"messages": state["messages"] + [msg], "usage": _merge(state["usage"], res["usage"]),
            "llm_calls": state["llm_calls"] + 1, "llm_ms": state["llm_ms"] + res["latency_ms"],
            "cost_usd": state["cost_usd"] + res["cost_usd"], "steps": state["steps"]}


def tools_node(state: AgentState):
    last = state["messages"][-1]
    new_msgs, steps = [], list(state["steps"])
    for c in last.get("tool_calls", []):
        name = c["function"]["name"]
        try:
            args = json.loads(c["function"]["arguments"] or "{}")
            out = TOOLS[name](**args) if name in TOOLS else {"error": f"unknown tool {name}"}
        except Exception as exc:  # a bad call is reported back to the model, not raised
            args, out = c["function"].get("arguments"), {"error": f"{type(exc).__name__}: {exc}"}
        text = json.dumps(out, default=str)[:6000]
        steps.append({"tool": name, "args": args, "result_preview": text[:300], "result": text})
        new_msgs.append({"role": "tool", "tool_call_id": c["id"], "content": text})
    return {"messages": state["messages"] + new_msgs, "steps": steps}


def route(state: AgentState):
    last = state["messages"][-1]
    if last.get("tool_calls") and len(state["steps"]) < 8:
        return "tools"
    return END


def build_graph():
    g = StateGraph(AgentState)
    g.add_node("agent", agent_node)
    g.add_node("tools", tools_node)
    g.add_edge(START, "agent")
    g.add_conditional_edges("agent", route, {"tools": "tools", END: END})
    g.add_edge("tools", "agent")
    return g.compile()


GRAPH = build_graph()


def ask(question: str):
    t0 = time.perf_counter()
    init = {"messages": [{"role": "system", "content": SYSTEM}, {"role": "user", "content": question}],
            "steps": [], "usage": {}, "llm_calls": 0, "llm_ms": 0.0, "cost_usd": 0.0}
    out = GRAPH.invoke(init, {"recursion_limit": 20})
    answer = out["messages"][-1].get("content") or ""
    return {"question": question, "answer": answer, "steps": out["steps"], "usage": out["usage"],
            "llm_calls": out["llm_calls"], "llm_latency_ms": round(out["llm_ms"], 1),
            "end_to_end_ms": round((time.perf_counter() - t0) * 1000, 1), "cost_usd": round(out["cost_usd"], 6),
            "model": AGENT_MODEL}
