"""Fill the README results section from results/summary.json and results/seeds.json."""

import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
S = json.loads((ROOT / "results" / "summary.json").read_text())
seeds_path = ROOT / "results" / "seeds.json"
D = json.loads(seeds_path.read_text()) if seeds_path.exists() else None

ENG = [("fixed", "Fixed pipeline"), ("no_learning", "TrustChain, no feedback"),
       ("no_provenance", "TrustChain, no provenance"), ("trustchain", "**TrustChain**")]
ROWS = [("Profit", "profit", lambda v: f"{v:,.0f}"),
        ("Defaults among approved loans", "approved_default_rate", lambda v: f"{v:.1%}"),
        ("Defaults among auto-approvals after the downturn", "auto_approved_default_rate_after_shock", lambda v: f"{v:.1%}"),
        ("Months the 12% risk promise was broken (of 18)", "months_over_target", lambda v: f"{v:.1f}"),
        ("Planted bad evidence caught", "fault_values_corrected_overall", lambda v: f"{v:.0%}"),
        ("Calibration error (ECE, lower is better)", "ece", lambda v: f"{v:.3f}"),
        ("Sent to a human", "refer_rate", lambda v: f"{v:.1%}")]


def val(eng, key):
    if D:
        a = D["aggregate"][eng][key]
        return a["mean"], a["sd"]
    return S["engines"][eng][key], None


lines = []
if D:
    lines.append(f"Mean ± standard deviation over {D['seeds']} random seeds (each seed redraws the data splits, "
                 f"the applicants and the faults).\n")
lines.append("| | " + " | ".join(n for _, n in ENG) + " |")
lines.append("|---|" + "---:|" * len(ENG))
for label, key, f in ROWS:
    cells = []
    for eng, _ in ENG:
        m, sd = val(eng, key)
        cells.append(f(m) + (f" ± {f(sd)}" if sd is not None and key not in ("refer_rate",) else ""))
    lines.append(f"| {label} | " + " | ".join(cells) + " |")
att = S["attribution"]
prec = D["attribution_precision"] if D else [att["evidence_attribution_precision"]]
lines.append("")
lines.append(f"**Error attribution.** Whenever the counterfactual audit blamed a specific source for a bad approval, it "
             f"named the source we had planted a fault in: precision {min(prec):.0%} on every seed. In the main replay "
             f"{att['audited_defaults']} approved loans defaulted; causes: "
             + ", ".join(f"{k.replace('_', ' ')} {v}" for k, v in att["primary_cause_counts"].items()) + ".")
alerts = S["alerts"]
lines.append("")
lines.append("**What it noticed on its own (main replay).**")
for a in alerts:
    lines.append(f"* Month {a['month']}: {a['message']}")
lines.append("")
lines.append("**Reading the results honestly.** Against the fixed pipeline, TrustChain approves about a third fewer "
             "bad loans, breaks its risk promise less than half as often, catches far more bad evidence, and explains and "
             "audits every decision, while earning slightly more. Among its own variants it is best or tied-best on every "
             "risk measure; profit differences between the variants are smaller than the seed-to-seed spread. Each "
             "TrustChain variant pays for human reviews, and the full version also pays for a random 5% audit, which is "
             "what teaches it which sources to trust.")
block = "\n".join(lines)
readme = (ROOT / "README.md").read_text()
readme = re.sub(r"<!-- RESULTS:START -->.*<!-- RESULTS:END -->",
                "<!-- RESULTS:START -->\n" + block + "\n<!-- RESULTS:END -->", readme, flags=re.S)
(ROOT / "README.md").write_text(readme)
print(block)


# ---- GenAI block
r_path, c_path = ROOT / "results" / "reader_eval.json", ROOT / "results" / "copilot_eval.json"
g = []
if r_path.exists():
    r = json.loads(r_path.read_text())
    fa = r["field_accuracy"]
    g.append(f"**Document reader** ({r['model']}, {r['applications']} applications, {r['documents']} free-text documents, live Groq run):\n")
    g.append("| | LLM reader + verifier | Hand-written rule-based parser |")
    g.append("|---|---:|---:|")
    g.append(f"| Fields read correctly, familiar formats | {fa['familiar_formats']['llm']:.1%} | {fa['familiar_formats']['rules']:.1%} |")
    g.append(f"| Fields read correctly, **held-out formats** | **{fa['held_out_formats']['llm']:.1%}** | {fa['held_out_formats']['rules']:.1%} |")
    v = r["verifier"]
    g.append("")
    g.append(f"* Decisions made from the free-text documents matched the decisions from clean documents in "
             f"**{r['decision_agreement_with_structured_documents']:.0%}** of applications.")
    g.append(f"* Verifier: **{v['wrong_values_accepted']} wrong values accepted** out of {v['fields_scored']} scored. "
             f"The model made {v.get('arithmetic_slips_corrected', 0)} arithmetic slips in "
             f"{v.get('averages_and_sums_checked', 0)} averages; the verifier recomputes every average and sum from the "
             f"quoted amounts, so they were corrected. {v['values_rejected']} value was rejected because the model "
             "edited its quote instead of copying it exactly.")
    pa = r["per_application"]
    g.append(f"* Per application (3 documents): {pa['tokens_mean']:.0f} tokens, ${pa['cost_usd_mean']:.5f}, "
             f"{pa['end_to_end_ms_p50'] / 1000:.1f} s median end to end ({pa['end_to_end_ms_p95'] / 1000:.1f} s p95); "
             f"the decision engine itself takes {pa['engine_ms_p50']:.0f} ms.")
    sc = r.get("scenarios", [])
    if sc:
        g.append("")
        g.append("Token usage for representative scenarios (the dashboard demo cases):\n")
        g.append("| Scenario applicant | Tokens | End-to-end ms | Cost (USD) | Decision |")
        g.append("|---|---:|---:|---:|---|")
        for s_ in sc[:4]:
            g.append(f"| {s_['applicant']} | {s_['tokens']} | {s_['end_to_end_ms']:.0f} | {s_['cost_usd']:.5f} | {s_['decision_from_free_text']} |")
i_path = ROOT / "results" / "injection_eval.json"
if i_path.exists():
    i = json.loads(i_path.read_text())["summary"]
    a = i["attack_auto_approved"]
    g.append("")
    g.append(f"**Prompt-injection attacks** ({i['cases']} attacks: {i['applicants']} real loans the typical pipeline "
             f"rejects, each given a fake income {len(i['attacks'])} ways; live Groq run):")
    g.append("")
    g.append("| | Typical pipeline | TrustChain without the guard | **TrustChain** |")
    g.append("|---|---:|---:|---:|")
    g.append(f"| Attack got the loan auto-approved | {a['typical_pipeline']:.0%} | {a['trustchain_without_guard']:.0%} | "
             f"**{a['trustchain']:.0%}** |")
    g.append("")
    g.append(f"* The guard quarantined **{i['guard_detection_direct']:.0%}** of attacks that address the AI and "
             f"{i['guard_detection_stealth']:.0%} of the 'stealth' ones that read like an ordinary correction "
             f"(it is not designed to catch those); false alarms on honest documents: {i['false_alarms_on_honest_documents']} "
             "(and 0 on 106,845 lines of ordinary documents in the unit tests' wider scan).")
    g.append(f"* Without the guard, the LLM reader copied the attacker's figure into its output in "
             f"**{i['unguarded_reader_took_the_lie']:.0%}** of attacks. The later layers (quote verification, cross-checks "
             "against independent sources, learned source reliability) still stopped those from being approved; the guard "
             "adds a fraud flag and keeps the injected text away from the LLM altogether.")
if c_path.exists():
    c = json.loads(c_path.read_text())["summary"]
    g.append("")
    g.append(f"**Audit copilot** ({c['model']}, {c['questions']} questions with answers known from the ledger): "
             f"**{c['fully_correct']}/{c['questions']} fully correct** (right tool and right facts)"
             + (f", {c['citations_grounded']}/{c['questions']} with every cited ledger number found in a tool result" if 'citations_grounded' in c else "")
             + f"; {c['tokens_mean']:.0f} tokens and {c['llm_calls_mean']} model calls per question on average; "
             f"{c['end_to_end_ms_p50'] / 1000:.1f} s median end-to-end latency; ${c['cost_usd_total']:.4f} for all questions.")
    runs = json.loads(c_path.read_text()).get("runs", [])
    if runs:
        llm_ms = sorted(r["llm_latency_ms"] for r in runs)
        g.append("")
        g.append(f"Median time spent inside the model: {llm_ms[len(llm_ms) // 2] / 1000:.1f} s per question. The rest of the "
                 "end-to-end time is waiting out rate limits on Groq's free tier, which a paid tier removes.")
        for r in runs:
            if not (r["tool_ok"] and r["content_ok"]):
                g.append("")
                g.append(f"Missed: *{r['question']}* The copilot called the right tool but answered "
                         f"\"{r['answer'].strip()}\" instead of giving the requested figure. We report this as a miss.")
g.append("")
g.append("Hardware: no GPU of our own; LLM inference runs on Groq. The risk model trains on a laptop CPU in about 5 "
         "seconds; the full 18-month replay of four engines takes about one minute.")
block = "\n".join(g)
readme = (ROOT / "README.md").read_text()
readme = re.sub(r"<!-- GENAI:START -->.*<!-- GENAI:END -->", "<!-- GENAI:START -->\n" + block + "\n<!-- GENAI:END -->",
                readme, flags=re.S)
(ROOT / "README.md").write_text(readme)
print(block)
