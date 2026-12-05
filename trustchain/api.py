"""FastAPI service: decision API, replay results, audit ledger, LLM reader, audit copilot and the dashboard."""

import asyncio
import copy
import json
import os
import threading
import time
import uuid
from collections import defaultdict, deque

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from . import store
from .engine import decide
from .evidence import extract
from .ledger import Ledger
from .llm import LLMUnavailable, _load as _load_llm_records, mode as llm_mode
from .messy import render_messy
from .narrative import explain

STATIC = store.ROOT / "trustchain" / "static"
RESULTS = store.RESULTS

app = FastAPI(title="TrustChain AI", version="1.2",
              description="Self-auditing decision engine (SNH'26, SNH-AI-05).")

# ---------------------------------------------------------------- basic protection for a public deployment
# Endpoints that call the LLM provider or change session state are rate-limited per client address,
# so a public link cannot be used to exhaust the API key. Limits are generous for a person clicking.
LIMITS = {"/api/check": 30, "/api/copilot": 15, "/api/outcome": 30, "/api/pdf-text": 20, "/api/review": 60,
          "/api/decide": 30, "/api/ledger/export": 20, "/api/whatif": 240}
_hits = defaultdict(deque)
_hits_lock = threading.Lock()
# Heavy requests (reading documents, re-running decisions) wait their turn instead of all running at once, so a
# burst of visitors cannot exhaust a small server's memory. HEAVY_CONCURRENCY=2 kept memory under 330 MB in a 56-visitor burst test (the free instance has 512 MB).
HEAVY = ("/api/check", "/api/outcome", "/api/copilot", "/api/decide", "/api/pdf-text", "/api/review/", "/api/fool/")
_heavy = threading.BoundedSemaphore(int(os.environ.get("HEAVY_CONCURRENCY", "2")))


@app.middleware("http")
async def protect(request: Request, call_next):
    if request.method == "POST":
        rule = next((p for p in LIMITS if request.url.path.startswith(p)), None)
        if rule:
            fwd = request.headers.get("x-forwarded-for", "")
            who = (fwd.split(",")[0].strip() or (request.client.host if request.client else "?")) + rule
            now = time.monotonic()
            with _hits_lock:
                q = _hits[who]
                while q and now - q[0] > 60:
                    q.popleft()
                if len(q) >= LIMITS[rule]:
                    return JSONResponse({"detail": "Too many requests from this address; please wait a minute."}, status_code=429)
                q.append(now)
        if int(request.headers.get("content-length") or 0) > 9_000_000:
            return JSONResponse({"detail": "Request too large."}, status_code=413)
    from .review import current_session
    sid = request.cookies.get("tc_session") or ""
    fresh = not (16 <= len(sid) <= 64 and sid.isalnum())
    if fresh:
        sid = uuid.uuid4().hex
    token = current_session.set(sid)
    heavy = request.url.path.startswith(HEAVY) and request.url.path not in ("/api/fool/tricks",)
    try:
        if heavy:
            # wait in a worker thread so the event loop keeps serving pages and light requests meanwhile
            if not await asyncio.to_thread(_heavy.acquire, True, 120):
                return JSONResponse({"detail": "The server is busy with other checks; please try again in a minute."},
                                    status_code=503)
            try:
                response = await call_next(request)
            finally:
                _heavy.release()
        else:
            response = await call_next(request)
    finally:
        current_session.reset(token)
    if fresh:
        response.set_cookie("tc_session", sid, max_age=7 * 24 * 3600, httponly=True, samesite="lax")
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
    if not request.url.path.startswith("/api/") and request.url.path.endswith((".js", ".css", ".html", "/")):
        response.headers["Cache-Control"] = "no-cache"   # browsers revalidate, so a new release shows at once
    return response
_load_llm_records()   # load the recorded AI runs at start-up, not inside the first visitor's request
app.mount("/static", StaticFiles(directory=STATIC), name="static")


def _json(name):
    p = RESULTS / name
    return json.loads(p.read_text()) if p.exists() else None


SITE = "https://trustchain-nv05.onrender.com"


@app.get("/robots.txt", include_in_schema=False)
def robots():
    return Response(f"User-agent: *\nAllow: /\nDisallow: /api/\nSitemap: {SITE}/sitemap.xml\n", media_type="text/plain")


@app.get("/google7e0996e9723d7d9d.html", include_in_schema=False)
def site_owner():
    return FileResponse(STATIC / "google7e0996e9723d7d9d.html", media_type="text/html")


@app.get("/sitemap.xml", include_in_schema=False)
def sitemap():
    return Response('<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'
                    f"<url><loc>{SITE}/</loc></url></urlset>\n", media_type="application/xml")


@app.get("/")
def index():
    return FileResponse(STATIC / "index.html")


@app.get("/api/health")
def health():
    return {"ok": True, "ledger": store.ledger().verify()["valid"], "decisions": len(store.traces()),
            "llm_mode": llm_mode()}


_summary_bytes = None


@app.get("/api/summary")
def summary():
    # The results files do not change while the server runs, so the page data is built and encoded once and then
    # served as stored bytes: on the free server's small CPU this keeps a burst of visitors fast.
    global _summary_bytes
    if _summary_bytes is None:
        _summary_bytes = json.dumps(_build_summary(), separators=(",", ":")).encode()
    return Response(_summary_bytes, media_type="application/json")


def _build_summary():
    s = dict(store.summary())   # only top-level keys are added below; the stored summary is never changed
    d = _json("seeds.json")
    if d:
        s["seeds"] = {k: d[k] for k in ["seeds", "aggregate", "trustchain_profit_wins", "attribution_precision"]}
    r = _json("reader_eval.json")
    if r:
        s["reader_eval"] = {k: v for k, v in r.items() if k not in ("rows", "applications_detail")}
    c = _json("copilot_eval.json")
    if c:
        s["copilot_eval"] = c["summary"]
    d = _json("sealed.json")
    if d:
        s["sealed"] = {k: d[k] for k in ["seeds", "development_seeds", "engine_fingerprint_sha256", "tests",
                                         "refer_rate_trustchain_mean", "run_at_utc"]}
    d = _json("external_lendingclub.json")
    if d:
        s["external"] = {k: d[k] for k in ["dataset", "loans", "default_rate", "seeds", "labels", "runs"]}
    d = _json("same_approval.json")
    if d:
        s["same_approval"] = d["summary"]["as_run_approval_rate"]
    d = _json("audit_checks.json")
    if d and "attribution" in d:
        s["audit_attribution"] = d["attribution"]
    for name in ("stress", "benchmark", "fairness", "loadtest"):
        d = _json(f"{name}.json")
        if d:
            s[name] = d
    cfg = store.config()
    s["config"] = {"policy": cfg["policy"], "sources": cfg["sources"], "fields": cfg["fields"]}
    return s


@app.get("/api/decisions")
def decisions(month: int | None = None, decision: str | None = None, q: str | None = None,
              outcome: str | None = None, fault: str | None = None, limit: int = 200):
    rows = []
    fb = store.faults()
    for t in store.traces().values():
        if month and t["month"] != month:
            continue
        if decision and t["decision"] != decision:
            continue
        if q and q.lower() not in t["applicant_id"].lower():
            continue
        o = t.get("outcome", {}).get("actual")
        if outcome and o != outcome:
            continue
        f = fb.get(t["applicant_id"], [])
        if fault and fault not in {x["type"] for x in f}:
            continue
        rows.append({"applicant_id": t["applicant_id"], "month": t["month"], "decision": t["decision"],
                     "final": t["final"]["decision"], "decided_by": t["final"]["decided_by"],
                     "p_default": t["model"]["p_default"], "conflicts": len(t["conflicts"]),
                     "outcome": o, "cause": t.get("attribution", {}).get("primary", {}).get("cause"),
                     "faults": [x["type"] for x in f]})
    rows.sort(key=lambda r: r["applicant_id"])
    return {"total": len(rows), "rows": rows[:limit]}


@app.get("/api/decisions/{aid}")
def decision_detail(aid: str):
    t = store.traces().get(aid)
    if not t:
        raise HTTPException(404, "Unknown applicant")
    t = copy.deepcopy(t)
    t["injected_faults"] = store.faults().get(aid, [])
    t["narrative"] = explain(t, use_llm=False)
    t["ledger_entries"] = [e for e in store.ledger().entries if e["payload"].get("applicant_id") == aid]
    return t


@app.post("/api/decisions/{aid}/explain")
def decision_explain(aid: str):
    t = store.traces().get(aid)
    if not t:
        raise HTTPException(404, "Unknown applicant")
    return explain(t, use_llm=True)


@app.get("/api/scenarios")
def scenarios():
    sc = _json("scenarios.json") or []
    for k, s in enumerate(sc):   # free-text versions, rendered exactly as the reader evaluation did
        facts, _ = extract(s["documents"], store.config())
        sources = {}
        for f in facts:
            sources.setdefault(f.source, {})[f.field] = f.value
        sources.setdefault("bank_statement", {})
        sources.setdefault("credit_bureau", {})
        s["free_text_documents"] = render_messy(s["applicant_id"], sources, seed=5000 + k)[0]
    return sc


class DecideRequest(BaseModel):
    applicant_id: str = "LIVE-0001"
    documents: dict
    free_text: bool = False


class WhatIfRequest(BaseModel):
    amount: float | None = Field(None, ge=0, le=1e7)
    time: float | None = Field(None, ge=1, le=600)
    debt: float | None = Field(None, ge=0, le=1e7)
    income: float | None = Field(None, ge=0, le=1e7)   # as if independently proven: every document reports it


@app.post("/api/whatif/{applicant_id}")
def what_if(applicant_id: str, req: WhatIfRequest):
    """Re-decide an application already checked in this session with a few figures changed. Uses the facts the AI
    already read (no new AI call) and the engine as it stood at decision time; nothing is written to the ledger."""
    from .engine import decide
    from .recourse import _with
    from .review import decision_state, live_input, live_trace, session_state
    app_in, t = live_input(applicant_id), live_trace(applicant_id)
    if not app_in or not t:
        raise HTTPException(404, "Check this application first.")
    if (t.get("security") or {}).get("flags"):
        return {"blocked": "A document tried to instruct the AI, so a person must review the case before any what-if."}
    facts, changed = app_in["facts"], {}
    for field in ("amount", "time", "debt", "income"):
        value = getattr(req, field)
        if value is not None:
            facts, changed[field] = _with(facts, field, float(value)), float(value)
    state = decision_state(applicant_id) or session_state()
    t2 = decide({**app_in, "facts": facts}, state, month=t["month"], explain=False)
    return {"decision": t2["decision"], "p_default": t2["model"]["p_default"],
            "approve_below": t2["confidence"]["approve_below"], "original": t["decision"],
            "original_p_default": t["model"]["p_default"], "changed": changed,
            "triggers": [x["detail"] for x in t2.get("triggers", [])][:3], "recorded": False}


@app.post("/api/decide")
def live_decide(req: DecideRequest):
    """Decide a new application with the engine as it stands after 18 months of learning.
    Structured documents use one fact per line; with free_text=True the bank statement,
    employer letter and bureau report are read by the LLM reader and every fact is verified."""
    docs = {k: v if isinstance(v, list) else str(v).splitlines() for k, v in req.documents.items()}
    app_in = {"applicant_id": req.applicant_id, "documents": docs}
    if req.free_text:
        from .reader import read_with_guard
        try:
            facts, notes, logs, security = read_with_guard(docs, reader="llm")
        except LLMUnavailable as exc:
            raise HTTPException(503, f"The LLM reader is not available here: {exc} Recorded cases still work.")
        app_in = {"applicant_id": req.applicant_id, "facts": facts, "notes": notes, "extraction_log": logs,
                  "security": security}
    trace = decide(app_in, store.live_state(), month=store.state()["month"] + 1)
    trace["narrative"] = explain(trace, use_llm=False)
    return trace


class AskRequest(BaseModel):
    question: str


@app.post("/api/copilot")
def copilot_ask(req: AskRequest):
    from .copilot import ask
    from .llm import interactive
    try:
        with interactive(20):
            return ask(req.question[:500])
    except LLMUnavailable as exc:
        raise HTTPException(503, f"The copilot needs GROQ_API_KEY on the server for new questions ({exc}). "
                                 "Recorded questions can be replayed.")


@app.get("/api/copilot/examples")
def copilot_examples():
    c = _json("copilot_eval.json")
    return c or {"summary": None, "runs": []}


@app.get("/api/reader/eval")
def reader_eval():
    r = _json("reader_eval.json")
    if not r:
        return {"available": False}
    return {"available": True, **{k: v for k, v in r.items() if k != "rows"}}


@app.get("/api/reliability")
def reliability():
    return {"table": store.state()["reliability"].table()}


@app.get("/api/ledger")
def ledger_entries(kind: str | None = None, offset: int = 0, limit: int = 50):
    es = [e for e in store.ledger().entries if not kind or e["type"] == kind]
    counts = {}
    for e in store.ledger().entries:
        counts[e["type"]] = counts.get(e["type"], 0) + 1
    return {"total": len(es), "counts": counts, "entries": es[::-1][offset: offset + limit]}


@app.get("/api/ledger/verify")
def ledger_verify():
    from .anchor import check, load_anchors
    led = store.ledger()
    return {**led.verify(), "anchor_check": check(led, load_anchors())}


_EXPORT = {}


@app.get("/api/ledger/export")
def ledger_export():
    """The recorded ledger exactly as hashed, for independent verification (in the browser or with
    scripts/verify_ledger.py). The recorded ledger never changes while the server runs, so the text is built once."""
    from .anchor import export_text
    led = store.ledger()
    key = (len(led.entries), led.entries[-1]["hash"] if led.entries else "")
    if _EXPORT.get("key") != key:
        _EXPORT.update(key=key, text=export_text(led))
    return Response(_EXPORT["text"], media_type="text/plain; charset=utf-8")


class TamperRequest(BaseModel):
    index: int
    field: str = "decision"
    value: str = "APPROVE"
    rewrite: bool = False   # also recompute every later hash, as an insider with full control could


@app.post("/api/ledger/tamper-demo")
def tamper_demo(req: TamperRequest):
    """Edit one past entry in a throwaway copy of the ledger and show that verification catches it.
    The real ledger is never modified."""
    from .anchor import check, load_anchors, rewrite_chain
    if not 0 <= req.index < len(store.ledger().entries):
        raise HTTPException(400, "Index out of range")
    if req.rewrite:
        led, before = rewrite_chain(store.ledger(), req.index, req.field, req.value)
    else:
        led = Ledger()
        led.entries = list(store.ledger().entries)   # shares the untouched entries; only the edited one is copied
        entry = led.entries[req.index] = copy.deepcopy(led.entries[req.index])
        before = entry["payload"].get(req.field)
        entry["payload"][req.field] = req.value
    anchors = load_anchors()
    return {"edited_index": req.index, "field": req.field, "before": before, "after": req.value,
            "rewrite": req.rewrite, "verification": led.verify(), "anchor_check": check(led, anchors),
            "real_ledger": store.ledger().verify(), "real_anchor_check": check(store.ledger(), anchors)["valid"]}


@app.get("/api/learning-demo")
def learning_demo():
    """One application decided with the trust TrustChain starts with and with the trust it learned (precomputed by
    scripts/build_learning_demo.py from the main replay)."""
    f = store.RESULTS / "learning_demo.json"
    if not f.exists():
        raise HTTPException(404, "Run scripts/build_learning_demo.py first.")
    return json.loads(f.read_text())


# --------------------------------------------------------------------------- try to fool the AI
@app.get("/api/fool/tricks")
def fool_tricks():
    from .demo import tricks
    return tricks()


_fool_cache = {}


@app.get("/api/fool/{trick_id}")
def fool_run(trick_id: str, free_text: bool = True):
    from .demo import run
    key = (trick_id, free_text)
    if key not in _fool_cache:
        try:
            out = run(trick_id, free_text=free_text)
        except KeyError:
            raise HTTPException(404, "Unknown trick")
        out["trace"]["narrative"] = explain(out["trace"], use_llm=False)
        _fool_cache[key] = out
    return _fool_cache[key]


@app.get("/api/injection/eval")
def injection_eval():
    return _json("injection_eval.json") or {"available": False}


# --------------------------------------------------------------------------- human review queue
@app.get("/api/review/queue")
def review_queue():
    from .review import queue
    return queue()


class ReviewRequest(BaseModel):
    decision: str
    right_source: dict = {}


@app.post("/api/review/{aid}")
def review_submit(aid: str, req: ReviewRequest):
    from .review import submit
    try:
        return submit(aid, req.decision, req.right_source)
    except KeyError:
        raise HTTPException(404, "Not a referred case")
    except ValueError as exc:
        raise HTTPException(400, str(exc))


@app.post("/api/review/reset")
def review_reset():
    from .review import reset
    return reset()


# --------------------------------------------------------------------------- check an application (real use)
@app.get("/api/check/form")
def check_form():
    from .check import form_spec
    return form_spec()


@app.get("/api/check/samples")
def check_samples():
    from .check import samples
    return samples()


class CheckRequest(BaseModel):
    form: dict
    documents: dict = {}
    applicant_id: str | None = None


@app.post("/api/check")
def check_application(req: CheckRequest):
    from .check import check
    if not any(str(v).strip() for v in req.form.values()):
        raise HTTPException(400, "Fill in the application form first.")
    from .llm import interactive
    with interactive(12):
        out = check(req.form, {k: str(v)[:20000] for k, v in req.documents.items()}, req.applicant_id)
    out["trace"]["narrative"] = explain(out["trace"], use_llm=False)
    return out


class PdfRequest(BaseModel):
    data: str


@app.post("/api/pdf-text")
def pdf_to_text(req: PdfRequest):
    from .check import pdf_text
    if len(req.data) > 8_000_000:
        raise HTTPException(413, "PDF is too large (limit about 6 MB).")
    try:
        text = pdf_text(req.data)
    except Exception as exc:
        raise HTTPException(400, f"Could not read this PDF: {exc}")
    if not text:
        raise HTTPException(422, "This PDF has no text layer (it may be a scanned image). Paste the text instead.")
    return {"text": text}


class OutcomeRequest(BaseModel):
    outcome: str
    right: dict = {}


@app.post("/api/outcome/{aid}")
def report_outcome(aid: str, req: OutcomeRequest):
    """Report the real outcome of an application checked in this session."""
    from .outcome import report
    try:
        return report(aid, req.outcome, req.right)
    except KeyError:
        raise HTTPException(404, "Check this application first; outcomes can be reported for applications checked in this session.")
    except ValueError as exc:
        raise HTTPException(400, str(exc))
