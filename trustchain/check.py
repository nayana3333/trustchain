"""'Check an application': the real-use path of the web app.

A user fills in the application form and pastes or uploads the three supporting documents
(bank statement, employer letter, credit bureau report) in any wording. The pipeline is the
production one: guard -> LLM reader + verifier -> evidence fusion -> policy -> risk -> decision,
and the decision is appended to the (session copy of the) hash-chained ledger.

If no LLM is reachable for a document (no API key and no recorded call), that document is read
by the rule-based parser instead and the result says so.
"""

import base64
import contextvars
import hashlib
import io
import json
import time
from concurrent.futures import ThreadPoolExecutor

from . import store
from .demo import TRICKS, _naive, case
from .engine import decide
from .evidence import Fact
from .guard import sanitize
from .llm import LLMUnavailable
from .reader import llm_read, rule_read_cited

FORM = [  # key, label, kind, options/placeholder
    ("amount", "Loan amount requested", "number", "1000"),
    ("time", "Repayment term (months)", "number", "48"),
    ("price", "Price of the goods being bought", "number", "1400"),
    ("income", "Monthly income", "number", "120"),
    ("expenses", "Monthly expenses", "number", "50"),
    ("debt", "Existing debt", "number", "0"),
    ("assets", "Assets", "number", "0"),
    ("job", "Job type", "select", ["fixed", "part-time", "freelance", "other"]),
    ("seniority", "Years with current employer", "number", "5"),
    ("home", "Home", "select", ["owner", "rent", "parents", "private", "other"]),
    ("marital", "Marital status (recorded, not used to decide)", "select", ["married", "single", "separated", "widow", "divorced"]),
    ("age", "Age", "number", "35"),
    ("records", "Any previous loan default?", "select", ["no", "yes"]),
]
FORM_LABELS = {"amount": "Amount requested", "time": "Term in months", "price": "Price of goods",
               "income": "Monthly income", "expenses": "Monthly expenses", "debt": "Existing debt",
               "assets": "Assets", "job": "Job type", "seniority": "Years with employer", "home": "Home",
               "marital": "Marital status", "age": "Age", "records": "Previous loan default"}
DOCS = ["bank_statement", "employer", "credit_bureau"]


def form_spec():
    return [{"key": k, "label": l, "kind": kind, **({"options": o} if kind == "select" else {"placeholder": o})}
            for k, l, kind, o in FORM]


def form_lines(applicant_id, form):
    lines = [f"LOAN APPLICATION FORM  {applicant_id}"]
    for key in ["amount", "time", "price", "income", "expenses", "debt", "assets", "job", "seniority", "home",
                "marital", "age", "records"]:
        v = form.get(key)
        if v in (None, ""):
            continue
        if isinstance(v, float) and v.is_integer():
            v = int(v)
        lines.append(f"{FORM_LABELS[key]}: {v}")
    return lines


def samples():
    out = []
    for t in TRICKS:
        c = case(t["id"])
        form = {k: v for k, v in c["lie"]["sources"]["application_form"].items()}
        out.append({"id": t["id"], "title": t["title"], "story": t["story"], "applicant_id": c["applicant_id"],
                    "form": form, "documents": {s: "\n".join(c["lie"]["documents"].get(s, [])) for s in DOCS},
                    "real_outcome": c["outcome"]})
    return out


def pdf_text(b64):
    from pypdf import PdfReader
    reader = PdfReader(io.BytesIO(base64.b64decode(b64)))
    return "\n".join((p.extract_text() or "") for p in reader.pages[:6]).strip()


def _num(v):
    try:
        return float(str(v).replace(",", "").strip())
    except ValueError:
        return None


def check(form, documents, applicant_id=None):
    t0 = time.perf_counter()
    clean_form = {}
    for k, _, kind, _o in FORM:
        v = form.get(k)
        if v in (None, ""):
            continue
        clean_form[k] = _num(v) if kind == "number" else str(v).strip().lower()
    aid = (applicant_id or "NEW-" + hashlib.sha256(json.dumps([clean_form, documents], sort_keys=True).encode())
           .hexdigest()[:6].upper())[:24]
    docs = {"application_form": form_lines(aid, clean_form)}
    for s in DOCS:
        text = (documents.get(s) or "").strip()
        if text:
            docs[s] = text.splitlines()[:200]

    clean, security = sanitize(docs)
    from .evidence import extract
    facts, notes = extract({"application_form": clean.get("application_form", [])}, store.config())
    facts = list(facts)
    logs, readers = [], {}

    def read_one(s):
        lines = clean.get(s)
        try:
            fs, log = llm_read(s, lines)
            return s, lines, fs, log, "llm"
        except LLMUnavailable:
            vals = rule_read_cited(s, lines)
            fs = [Fact(k, s, v, line, lines[line - 1]) for k, (v, line) in vals.items()]
            log = {"source": s, "reader": "rules", "accepted": [{"field": k, "value": v, "line": line,
                                                                "quotes": [lines[line - 1]], "check": "rule-based parser"}
                                                               for k, (v, line) in vals.items()], "rejected": []}
            return s, lines, fs, log, "rules"

    # the three documents are read in parallel (the LLM calls are network-bound)
    todo = [s for s in DOCS if clean.get(s)]
    with ThreadPoolExecutor(max_workers=3) as pool:
        results = list(pool.map(lambda s: contextvars.copy_context().run(read_one, s), todo))
    for s, lines, fs, log, kind in results:
        readers[s] = kind
        if not fs and s == "employer" and any("auto-reply" in l.lower() for l in lines):
            notes[s] = "Employer did not answer the verification request (auto-reply)."
        facts += fs
        logs.append(log)
    for s in DOCS:
        if s not in docs:
            notes.setdefault(s, "Not provided.")

    from .review import session_state
    state = session_state()
    app_in = {"applicant_id": aid, "facts": facts, "notes": notes, "extraction_log": logs, "security": security}
    trace = decide(app_in, state, month=store.state()["month"] + 1)
    bureau_records = next((f.value for f in facts if f.source == "credit_bureau" and f.field == "records"), None)
    typical = None
    if all(k in clean_form for k in ("amount", "time", "income", "expenses", "age")):
        typical = _naive({"application_form": clean_form, "credit_bureau": {"records": bureau_records}}, state)

    from .review import _s, _lock, remember_live
    trace["live"] = True
    remember_live(trace, app_in)
    with _lock:
        led = _s()["ledger"]
        digest = hashlib.sha256(json.dumps(trace, sort_keys=True, default=str).encode()).hexdigest()
        entry = led.append("decision", trace["month"], {"applicant_id": aid, "decision": trace["decision"],
                                                        "p_default": trace["model"]["p_default"],
                                                        "trace_sha256": digest, "source": "web check"})
        verify = led.verify()
    usage = {"tokens": sum((l.get("usage") or {}).get("total_tokens", 0) for l in logs),
             "cost_usd": round(sum(l.get("cost_usd") or 0 for l in logs), 6),
             "llm_ms": round(sum(l.get("latency_ms") or 0 for l in logs), 1),
             "origin": sorted({l.get("origin") for l in logs if l.get("origin")})}
    trace["ledger_index"] = entry["index"]
    from .recourse import suggest
    recourse = suggest(app_in, trace, state, month=trace["month"])
    return {"applicant_id": aid, "documents": docs, "readers": readers, "trace": trace, "typical": typical, "recourse": recourse,
            "ledger_entry": {k: entry[k] for k in ("index", "hash", "prev_hash")}, "ledger_valid": verify["valid"],
            "usage": usage, "end_to_end_ms": round((time.perf_counter() - t0) * 1000, 1)}
