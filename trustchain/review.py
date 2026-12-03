"""Human review queue for the dashboard.

The engine refers a case when a human's answer is worth more than the review costs. Here a
reviewer opens a referred case, says which document was right for each disputed fact, and
makes the final call. The answer is the ground truth the engine learns from: the
situation-specific reliability of every source in the dispute is updated at once, and the
review is appended to the hash-chained ledger.

All of this happens in a session copy so the recorded results never change; reset() starts
the session again.
"""

import contextvars
import os
import copy
import threading
from collections import OrderedDict

from . import store
from .attribution import fact_correct
from .evidence import directions
from .ledger import Ledger

_lock = threading.RLock()
# One session per visitor (a browser cookie set by the API), so that on a public link one person's
# reviews and reported outcomes never change what another person sees. Old sessions are dropped.
current_session = contextvars.ContextVar("trustchain_session", default="default")
_sessions = OrderedDict()
MAX_SESSIONS = int(os.environ.get("MAX_SESSIONS", "300"))  # each session holds about 2-3 MB


def _s():
    sid = current_session.get()
    with _lock:
        sess = _sessions.get(sid)
        if sess is None:
            led = Ledger()
            led.entries = list(store.ledger().entries)   # entries are never edited in place; new ones are appended
            sess = {"reliability": store.state()["reliability"].copy(), "ledger": led, "reviewed": {}, "live": {}}
            _sessions[sid] = sess
            while len(_sessions) > MAX_SESSIONS:
                _sessions.popitem(last=False)
        _sessions.move_to_end(sid)
        return sess


def reset():
    with _lock:
        _sessions.pop(current_session.get(), None)
    return {"ok": True}


def live_trace(applicant_id):
    """A decision made in this session through 'Check an application', if any."""
    return _s()["live"].get(applicant_id)


KEEP_DECISION_STATES = 10   # decision-time trust tables kept per visitor (about 60 KB each)


def remember_live(trace, app_in=None):
    sess = _s()
    sess["live"][trace["applicant_id"]] = trace
    if app_in is not None:
        sess.setdefault("inputs", {})[trace["applicant_id"]] = app_in
    # keep the source trust exactly as it was when this decision was made, so a later outcome report re-runs the
    # decision as it was made (the replay keeps the same kind of decision-time snapshot)
    with _lock:
        kept = sess.setdefault("decided_with", {})
        kept.pop(trace["applicant_id"], None)
        kept[trace["applicant_id"]] = sess["reliability"].copy()
        while len(kept) > KEEP_DECISION_STATES:
            kept.pop(next(iter(kept)))


def decision_state(applicant_id):
    """The engine as it stood when this application was decided, or None if that snapshot is no longer kept."""
    from .engine import EngineSettings, EngineState
    rel = _s().get("decided_with", {}).get(applicant_id)
    if rel is None:
        return None
    st = store.state()
    return EngineState(store.config(), st["model"], rel, st["thresholds"], EngineSettings())


def live_input(applicant_id):
    return _s().get("inputs", {}).get(applicant_id)


def session_state():
    """The engine as it stands in this session: the learned model and thresholds, plus every
    source-reliability update made by reviews and reported outcomes since the session started."""
    from .engine import EngineSettings, EngineState
    st = store.state()
    return EngineState(store.config(), st["model"], _s()["reliability"], st["thresholds"], EngineSettings())


def lookup(applicant_id):
    aid = applicant_id.strip().upper()
    return store.traces().get(aid) or _s()["live"].get(aid)


def _case(t):
    faults = store.faults().get(t["applicant_id"], [])
    disputes = []
    for c in t["conflicts"]:
        disputes.append({"field": c["field"], "label": c["label"], "engine_trusted": c["trusted"],
                         "confidence": c["confidence"],
                         "candidates": [{"source": x["source"],
                                         "source_label": store.config()["sources"][x["source"]]["label"],
                                         "value": x["value"], "reliability": x["reliability"], "basis": x["basis"]}
                                        for x in c["candidates"]],
                         "quotes": [{"source": e["source"], "line": e["line"], "quote": e["quote"]}
                                    for e in t["evidence"] if e["field"] == c["field"]]})
    return {"applicant_id": t["applicant_id"], "month": t["month"], "p_default": t["model"]["p_default"],
            "reasons": t["reasons"],
            "triggers": [x["detail"] for x in sorted(t["triggers"], key=lambda x: x["kind"] != "security")], "disputes": disputes,
            "amount": t["reconciled"].get("amount", {}).get("value"),
            "value_of_information": t["value_of_information"]["expected_value_of_information"],
            "planted_faults": faults, "live": bool(t.get("live"))}


def queue(limit=12):
    s = _s()
    rows = [t for t in store.traces().values() if t["decision"] == "REFER" and t["conflicts"]]
    rows.sort(key=lambda t: (-t["month"], t["applicant_id"]))
    rows = [t for t in reversed(list(s["live"].values())) if t["decision"] == "REFER"] + rows   # new cases first
    out = []
    for t in rows:
        if t["applicant_id"] in s["reviewed"]:
            continue
        out.append(_case(t))
        if len(out) >= limit:
            break
    return {"queue": out, "reviewed": list(s["reviewed"].values())[-10:],
            "ledger": s["ledger"].verify()}


def submit(applicant_id, decision, right_source):
    """right_source: {field: source the reviewer found correct}."""
    if decision not in {"APPROVE", "REJECT"}:
        raise ValueError("decision must be APPROVE or REJECT")
    t = lookup(applicant_id)
    if not t or t["decision"] != "REFER":
        raise KeyError(applicant_id)
    cfg = store.config()
    with _lock:
        s = _s()
        rel = s["reliability"]
        changes = []
        for c in t["conflicts"]:
            fld, spec = c["field"], cfg["fields"][c["field"]]
            chosen = right_source.get(fld)
            vals = {x["source"]: x["value"] for x in c["candidates"]}
            if chosen not in vals:
                continue
            truth = vals[chosen]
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
        planted = {(f["source"], f["field"]) for f in store.faults().get(applicant_id, [])}
        agreed_with_truth = all((src, fld) not in planted for fld, src in right_source.items()) if right_source else None
        entry = s["ledger"].append("human_review", t["month"], {
            "applicant_id": applicant_id, "engine_decision": "REFER", "final_decision": decision,
            "right_source": right_source, "reliability_changes": changes})
        result = {"applicant_id": applicant_id, "decision": decision, "changes": changes,
                  "matches_planted_truth": agreed_with_truth,
                  "planted_faults": store.faults().get(applicant_id, []),
                  "ledger_entry": {k: entry[k] for k in ("index", "type", "hash", "prev_hash")},
                  "ledger": s["ledger"].verify()}
        s["reviewed"][applicant_id] = result
        return result
