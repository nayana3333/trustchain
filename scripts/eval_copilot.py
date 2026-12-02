"""Evaluate the audit copilot (LangGraph tool-calling agent) on questions whose correct
answers are known from the ledger and traces. Needs GROQ_API_KEY; answers are recorded so
the dashboard can replay them without a key.

    python scripts/eval_copilot.py
"""

import json
import re
import statistics
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from trustchain import store  # noqa: E402
from trustchain.copilot import ask, source_reliability  # noqa: E402

SRC_WORDS = {"application_form": ["form", "application"], "bank_statement": ["bank", "statement"],
             "credit_bureau": ["bureau"], "employer": ["employer"]}


def questions():
    T = store.traces()
    qs = []
    conflict = next(t for t in T.values() if any(c["field"] == "income" and c["status"] == "unresolved_conflict"
                                                for c in t["conflicts"]))
    qs.append({"q": f"Why did applicant {conflict['applicant_id']} get the decision it got?",
               "tool": "get_decision", "any": [["income"], ["employer", "bank", "statement", "form"]]})
    err = [t for t in T.values() if t.get("attribution", {}).get("primary", {}).get("cause") == "evidence_error"]
    if err:
        p = err[0]["attribution"]["primary"]
        qs.append({"q": f"Applicant {err[0]['applicant_id']} defaulted after approval. What caused the wrong approval?",
                   "tool": "get_decision", "any": [SRC_WORDS[p["source"]], [p["field"], {"records": "default"}.get(p["field"], p["field"])]]})
    v = store.ledger().verify()
    n_dec = sum(1 for e in store.ledger().entries if e["type"] == "decision")
    qs.append({"q": "Is the audit ledger intact, and how many decisions does it hold?", "tool": "verify_ledger",
               "any": [["intact", "valid", "unbroken", "not been tampered", "no tampering"], [str(n_dec), f"{n_dec:,}"]]})
    qs.append({"q": "What does our credit policy say about applicants who defaulted on a loan before?",
               "tool": "search_policy", "any": [["human", "review"], ["§5", "section 5", "p4", "policy 5", "5."]]})
    appr = next(t for t in T.values() if t["decision"] == "APPROVE" and not t["conflicts"])
    qs.append({"q": f"What would happen to applicant {appr['applicant_id']} if their monthly income were 40?",
               "tool": "what_if", "any": [["reject", "refer", "approve"]]})
    months = sorted({a["month"] for a in store.summary()["alerts"] if "bureau" in a["message"].lower()})
    qs.append({"q": "When did the engine notice that the credit bureau had become unreliable?", "tool": "engine_alerts",
               "any": [[f"month {m}" for m in months] + [f"{m}" for m in months]]})
    s = store.summary()["engines"]
    tc, fx = s["trustchain"]["approved_default_rate"], s["fixed"]["approved_default_rate"]
    qs.append({"q": "How does TrustChain compare with the fixed pipeline on defaults among approved loans?",
               "tool": "results_summary", "any": [[f"{tc:.1%}", f"{tc * 100:.1f}", f"{tc:.3f}", f"{tc:.2%}"],
                                                  [f"{fx:.1%}", f"{fx * 100:.1f}", f"{fx:.3f}", f"{fx:.2%}"]]})
    qs.append({"q": "Why doesn't the engine simply trust a bank statement that matches the application form?",
               "tool": "search_policy", "any": [["forged", "forge"], ["independent", "employer", "applicant"]]})
    ids = [t["applicant_id"] for t in err]
    qs.append({"q": "List up to three approved loans that defaulted because one source reported a wrong value.",
               "tool": "find_decisions", "any": [ids or ["none"]]})
    rel = [r for r in source_reliability("credit_bureau", "debt") if r["context"] == "lower"]
    r = rel[0]["reliability"] if rel else 0.0
    qs.append({"q": "How reliable is the credit bureau when it reports lower debt than the other sources?",
               "tool": "source_reliability", "any": [[f"{r:.0%}", f"{round(r * 100)}", f"{r:.2f}", f"{r * 100:.1f}"]]})
    return qs


def grounded(res):
    """Every ledger number the answer cites must appear in some tool result."""
    cited = re.findall(r"ledger\s*(?:entry|#|no\.?)?\s*#?\s*(\d+)", res["answer"], re.I)
    seen = " ".join(s.get("result", s.get("result_preview", "")) for s in res["steps"])
    return all(re.search(rf"\b{c}\b", seen) for c in cited), cited


def score(item, res):
    used = {s["tool"] for s in res["steps"]}
    text = res["answer"].lower()
    tool_ok = item["tool"] in used
    content_ok = all(any(str(w).lower() in text for w in group) for group in item["any"])
    return tool_ok, content_ok


def main():
    try:   # Windows consoles default to cp1252; never crash on a character the console cannot show
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
    out = []
    for item in questions():
        t0 = time.time()
        try:
            res = ask(item["q"])
            tool_ok, content_ok = score(item, res)
        except Exception as exc:
            res, tool_ok, content_ok = {"question": item["q"], "answer": f"ERROR {exc}", "steps": [], "usage": {},
                                        "end_to_end_ms": (time.time() - t0) * 1000, "cost_usd": 0, "llm_calls": 0}, False, False
        ok_cites, cited = grounded(res)
        res.update({"expected_tool": item["tool"], "tool_ok": tool_ok, "content_ok": content_ok,
                    "citations_grounded": ok_cites, "ledger_numbers_cited": cited})
        for st in res["steps"]:
            st.pop("result", None)   # keep the saved file small; previews stay
        out.append(res)
        print(f"[{'ok' if tool_ok and content_ok else 'XX'}] {item['q']}\n    -> {res['answer'][:240]}", flush=True)
    good = [r for r in out if r["usage"]]
    summary = {
        "questions": len(out),
        "correct_tool": sum(r["tool_ok"] for r in out), "correct_answer": sum(r["content_ok"] for r in out),
        "fully_correct": sum(r["tool_ok"] and r["content_ok"] for r in out),
        "citations_grounded": sum(r.get("citations_grounded", False) for r in out),
        "tokens_mean": round(statistics.mean(r["usage"].get("total_tokens", 0) for r in good), 1) if good else None,
        "llm_calls_mean": round(statistics.mean(r["llm_calls"] for r in good), 2) if good else None,
        "end_to_end_ms_p50": statistics.median(r["end_to_end_ms"] for r in out),
        "end_to_end_ms_max": max(r["end_to_end_ms"] for r in out),
        "cost_usd_total": round(sum(r["cost_usd"] for r in out), 6),
        "model": out[0].get("model") if out else None,
    }
    (ROOT / "results" / "copilot_eval.json").write_text(json.dumps({"summary": summary, "runs": out}, indent=1, default=str))
    print(json.dumps(summary, indent=1))


if __name__ == "__main__":
    main()
