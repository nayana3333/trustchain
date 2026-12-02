"""Evaluate the LLM document reader against a rule-based parser, on familiar and held-out
document formats, and measure tokens, latency and cost. Needs GROQ_API_KEY (live calls are
recorded to results/llm_cache.jsonl so the demo can replay them without a key).

    python scripts/eval_reader.py            # 20 familiar + 20 held-out applications
    python scripts/eval_reader.py 10         # quicker
"""

import json
import statistics
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from trustchain import store  # noqa: E402
from trustchain.data import Scenario, load_loans, render_documents, replay, split_loans  # noqa: E402
from trustchain.engine import decide  # noqa: E402
from trustchain.llm import READER_MODEL  # noqa: E402
from trustchain.messy import render_messy  # noqa: E402
from trustchain.reader import llm_read, rule_read  # noqa: E402

SOURCES = ["bank_statement", "employer", "credit_bureau"]


def match(got, want):
    if got is None:
        return False
    if isinstance(want, str):
        return str(got).lower() == want
    return abs(float(got) - float(want)) <= max(0.02 * abs(float(want)), 0.6)


def pct(xs, q):
    xs = sorted(xs)
    return xs[min(len(xs) - 1, int(round(q * (len(xs) - 1))))] if xs else None


def main(n):
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
    loans = load_loans()
    _, _, pool = split_loans(loans)
    apps = replay(pool, Scenario(months=3, per_month=60, seed=99))
    picks = [a for a in apps if a.month == 3][: 2 * n]
    scen = json.loads((ROOT / "results" / "scenarios.json").read_text())
    rows, per_app = [], []
    arith = {"corrected": 0, "scored": 0}
    t_start = time.time()
    jobs = [(a.applicant_id, a.sources, i, i >= n) for i, a in enumerate(picks)]
    for k, s in enumerate(scen):   # the demo scenarios, so the dashboard can replay them
        jobs.append((s["applicant_id"], _sources_from_docs(s["documents"]), 5000 + k, False))
    for aid, sources, seed, held in jobs:
        docs, truth = render_messy(aid, sources, seed=seed, heldout=held)
        app_tokens, app_ms, app_cost, facts, notes = 0, 0.0, 0.0, [], {}
        for src in SOURCES:
            try:
                fs, log = llm_read(src, docs[src])
            except Exception as exc:  # keep going; report the failure
                print("LLM error", aid, src, exc, flush=True)
                fs, log = [], {"usage": {}, "latency_ms": 0, "cost_usd": 0, "accepted": [], "rejected": [], "error": str(exc)}
            got = {f.field: f.value for f in fs}
            if seed < 1000:
                for a_ in log.get("accepted", []):
                    if a_.get("method") in ("average", "sum"):
                        arith["scored"] += 1
                        arith["corrected"] += "model said" in (a_.get("check") or "")
            rejected = {r.get("field"): r.get("value") for r in log.get("rejected", []) if r.get("field")}
            rules = rule_read(src, docs[src])
            for fld in set(truth[src]) | set(got) | set(rejected):
                want = truth[src].get(fld)
                rows.append({"applicant": aid, "heldout": held, "source": src, "field": fld, "truth": want,
                             "llm": got.get(fld), "llm_ok": want is not None and match(got.get(fld), want),
                             "llm_wrong_accepted": fld in got and (want is None or not match(got[fld], want)),
                             "llm_rejected_value": rejected.get(fld),
                             "rejected_was_wrong": fld in rejected and (want is None or not match(rejected[fld], want)),
                             "rules": rules.get(fld), "rules_ok": want is not None and match(rules.get(fld), want),
                             "scenario": seed >= 1000})
            app_tokens += log.get("usage", {}).get("total_tokens", 0)
            app_ms += log.get("latency_ms", 0)
            app_cost += log.get("cost_usd", 0)
            facts += fs
            if src == "employer" and not fs and any("auto-reply" in line.lower() for line in docs[src]):
                notes[src] = "Employer did not answer the verification request (auto-reply)."
        # end to end: decide from LLM-read free text vs from the clean structured documents
        from trustchain.evidence import extract
        form_facts, _ = extract({"application_form": docs["application_form"]}, store.config())
        t0 = time.perf_counter()
        d_llm = decide({"applicant_id": aid, "facts": form_facts + facts, "notes": notes}, store.live_state(), explain=False)
        engine_ms = (time.perf_counter() - t0) * 1000
        d_ref = decide({"applicant_id": aid, "documents": render_documents(aid, _structured(sources))}, store.live_state(), explain=False)
        per_app.append({"applicant": aid, "heldout": held, "scenario": seed >= 1000, "tokens": app_tokens,
                        "llm_ms_sequential": round(app_ms, 1), "engine_ms": round(engine_ms, 1),
                        "end_to_end_ms": round(app_ms + engine_ms, 1), "cost_usd": round(app_cost, 7),
                        "decision_from_free_text": d_llm["decision"], "decision_from_structured": d_ref["decision"]})
        print(f"{aid} held-out={held} tokens={app_tokens} ms={app_ms:.0f} {d_llm['decision']}/{d_ref['decision']}", flush=True)

    def acc(sel, key):
        sel = [r for r in sel if r["truth"] is not None]
        return round(sum(r[key] for r in sel) / max(len(sel), 1), 4)
    main_rows = [r for r in rows if not r["scenario"]]
    main_apps = [a for a in per_app if not a["scenario"]]
    out = {
        "model": READER_MODEL, "applications": len(main_apps), "documents": 3 * len(main_apps),
        "field_accuracy": {
            "familiar_formats": {"llm": acc([r for r in main_rows if not r["heldout"]], "llm_ok"),
                                 "rules": acc([r for r in main_rows if not r["heldout"]], "rules_ok")},
            "held_out_formats": {"llm": acc([r for r in main_rows if r["heldout"]], "llm_ok"),
                                 "rules": acc([r for r in main_rows if r["heldout"]], "rules_ok")}},
        "verifier": {
            "wrong_values_accepted": sum(r["llm_wrong_accepted"] for r in main_rows),
            "values_rejected": sum(r["llm_rejected_value"] is not None for r in main_rows),
            "rejected_values_that_were_wrong": sum(r["rejected_was_wrong"] for r in main_rows),
            "fields_scored": len(main_rows),
            "arithmetic_slips_corrected": arith["corrected"], "averages_and_sums_checked": arith["scored"]},
        "decision_agreement_with_structured_documents": round(
            sum(a["decision_from_free_text"] == a["decision_from_structured"] for a in main_apps) / max(len(main_apps), 1), 4),
        "per_application": {
            "tokens_mean": round(statistics.mean(a["tokens"] for a in main_apps), 1) if main_apps else None,
            "cost_usd_mean": round(statistics.mean(a["cost_usd"] for a in main_apps), 7) if main_apps else None,
            "end_to_end_ms_p50": pct([a["end_to_end_ms"] for a in main_apps], 0.5),
            "end_to_end_ms_p95": pct([a["end_to_end_ms"] for a in main_apps], 0.95),
            "engine_ms_p50": pct([a["engine_ms"] for a in main_apps], 0.5)},
        "scenarios": [a for a in per_app if a["scenario"]],
        "wall_clock_seconds": round(time.time() - t_start, 1),
        "rows": rows, "applications_detail": per_app,
    }
    (ROOT / "results" / "reader_eval.json").write_text(json.dumps(out, indent=1, default=str))
    print(json.dumps({k: v for k, v in out.items() if k not in ("rows", "applications_detail")}, indent=1, default=str))


def _structured(sources):
    s = {k: dict(v) for k, v in sources.items()}
    return s


def _sources_from_docs(documents):
    from trustchain.evidence import extract
    facts, _ = extract(documents, store.config())
    out = {}
    for f in facts:
        out.setdefault(f.source, {})[f.field] = f.value
    out.setdefault("bank_statement", {})
    out.setdefault("credit_bureau", {})
    return out


if __name__ == "__main__":
    main(int(sys.argv[1]) if len(sys.argv) > 1 else 20)
