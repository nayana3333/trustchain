"""Fill the README results section from results/summary.json and results/seeds.json."""

import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
S = json.loads((ROOT / "results" / "summary.json").read_text())
seeds_path = ROOT / "results" / "seeds.json"
D = json.loads(seeds_path.read_text()) if seeds_path.exists() else None

DOCS = [ROOT / "README.md"] + sorted((ROOT / "docs").glob("*.md"))


def _put(marker, block):
    """Write a generated block between its markers, in whichever document holds them."""
    for f in DOCS:
        text = f.read_text()
        if f"<!-- {marker}:START -->" in text:
            text = re.sub(rf"<!-- {marker}:START -->.*<!-- {marker}:END -->",
                          lambda _: f"<!-- {marker}:START -->\n" + block + f"\n<!-- {marker}:END -->", text, flags=re.S)
            f.write_text(text)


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
                 f"the applicants and the faults). These are the development seeds, including the two variants with one part "
                 "switched off; the sealed test above repeats the main comparison on 20 seeds never used in development.\n")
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
             "bad loans, breaks its risk promise in fewer months (4.2 instead of 7.6 of 18), catches far more bad evidence, and "
             "explains and audits every decision, for about the same profit. Among its own variants it is best or tied-best on every "
             "risk measure; profit differences between the variants are smaller than the seed-to-seed spread. Each "
             "TrustChain variant pays for human reviews, and the full version also pays for a random 5% audit, which is "
             "what teaches it which sources to trust.")
block = "\n".join(lines)
_put("RESULTS", block)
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
_put("GENAI", block)
print(block)


# ---- Sealed held-out block


def _fmt(metric, v):
    if metric == "profit":
        return f"{v:,.0f}"
    if metric == "months_over_target":
        return f"{v:.1f}"
    if metric == "ece":
        return f"{v:.3f}"
    return f"{v:.1%}"


def _p(p):
    return "< 0.001" if p < 0.001 else f"{p:.3f}"




s_path = ROOT / "results" / "sealed.json"
if s_path.exists():
    sd = json.loads(s_path.read_text())
    n = len(sd["seeds"])
    b = [f"The decision code was frozen (SHA-256 `{sd['engine_fingerprint_sha256'][:16]}…` over every module on the path "
         f"from documents to decision, the policy file and the data) and the comparison was run **once** on {n} random "
         f"draws never used while building it (seeds {sd['seeds'][0]} to {sd['seeds'][-1]}; development used "
         f"{', '.join(map(str, sd['development_seeds']))}). Each draw changes the training split, the replayed applicants "
         "and every planted fault. A unit test fails if the frozen code changes.", "",
         "| Measure | Typical pipeline | TrustChain | Difference (95% bootstrap range) | TrustChain better | Wilcoxon p |",
         "|---|---:|---:|---:|---:|---:|"]
    for t in sd["tests"]:
        m = t["metric"]
        b.append(f"| {t['label']} | {_fmt(m, t['fixed_mean'])} | **{_fmt(m, t['trustchain_mean'])}** | "
                 f"{_fmt(m, t['mean_difference'])} ({_fmt(m, t['ci95'][0])} to {_fmt(m, t['ci95'][1])}) | "
                 f"{t['trustchain_better']} of {t['seeds']} | {_p(t['wilcoxon_p'])} |")
    b += ["", f"TrustChain sent {sd['refer_rate_trustchain_mean']:.1%} of applications to a person. "
          "Reproduce with `python scripts/run_sealed.py --force` (same numbers)."]
    _put("SEALED", "\n".join(b))

a_path = ROOT / "results" / "audit_checks.json"
if a_path.exists():
    ad = json.loads(a_path.read_text())
    tgt = ad["target_default_rate"]
    g, at = ad["guarantee"], ad["attribution"]
    b = [f"Two more questions on the same {len(ad['seeds'])} sealed draws, with the same frozen engine "
         f"(fingerprint `{ad['engine_fingerprint_sha256'][:16]}…`). Reproduce with `python scripts/run_audit_checks.py`.", "",
         f"**Does the {tgt:.0%} approval promise hold?** Default rate among loans approved automatically:", "",
         f"| Period | Typical pipeline: draws within {tgt:.0%} | TrustChain: draws within {tgt:.0%} | TrustChain mean | TrustChain worst draw |",
         "|---|---:|---:|---:|---:|"]
    for key, label in (("whole_period", "All 18 months"), ("before_downturn", "Before the downturn"),
                       ("after_downturn", "After the downturn")):
        f_, t_ = g["fixed"][key], g["trustchain"][key]
        b.append(f"| {label} | {f_['draws_within_promise']} of {f_['draws']} | **{t_['draws_within_promise']} of {t_['draws']}** "
                 f"| {t_['mean']:.1%} | {t_['worst']:.1%} |")
    c = at["counts"]
    b += ["", "**Does the audit blame the right thing?** Every approved loan that defaulted was audited by deciding it "
          "again with the true facts. If that would have rejected it, the evidence was to blame.", "",
          "| Audited defaults | Evidence to blame | Named the exact document | Several errors together | Missed | Blamed a document with no planted lie |",
          "|---:|---:|---:|---:|---:|---:|",
          f"| {at['audited_defaults']:,} | {at['evidence_to_blame']} | {c['named_exact_document']} | "
          f"{c['several_errors_together']} | {c['missed_evidence_error']} | {c['wrongly_blamed_document']} |", "",
          f"When the evidence was to blame, the audit found it {at['found_when_evidence_to_blame']:.0%} of the time "
          f"({at['named_exact_document_share']:.0%} with the exact document, the rest as several errors that only "
          f"together flip the decision). When it named a document, that document held a planted lie "
          f"{at['precision_when_naming_a_document']:.0%} of the time. The other {c['not_evidence']:,} defaults were "
          "risk the engine accepted knowingly or calibration drift, and were reported as such."]
    ce_path = ROOT / "results" / "combined_errors.json"
    if ce_path.exists():
        ce = json.loads(ce_path.read_text())["summary"]
        sizes = ce["by_set_size"]
        b += ["", f"**The \"several errors together\" cases, taken apart** (`python scripts/run_combined_errors.py`). For each of "
              f"the {ce['cases']}, every combination of corrections was tried, smallest first, with the decision-time state. "
              f"All {ce['resolved']} flip with a small set: {sizes.get('2', 0)} with a pair of corrections"
              + (f", {sizes.get('3', 0)} with three" if sizes.get('3') else "") + ". "
              f"Only {ce['resolved_including_a_planted_lie']} of those sets include a planted lie; in the rest, two small, ordinary "
              "inaccuracies (within the usual tolerance, not lies) on a loan close to the approval line together tipped the "
              "decision. The audit reports these as accepted inaccuracy, not as fraud."]
    _put("AUDIT", "\n".join(b))

q_path = ROOT / "results" / "same_approval.json"
if q_path.exists():
    qd = json.loads(q_path.read_text())["summary"]
    ar, ty, tc = qd["as_run_approval_rate"], qd["at_typical_rate"], qd["trustchain_as_run_vs_typical_same_count"]
    b = [f"In the sealed test the typical pipeline approves {ar['typical']:.1%} of applicants and TrustChain "
         f"{ar['trustchain']:.1%}. So part of the gap in defaults could simply be approving fewer. To separate the two, both "
         "systems were made to approve the same number of applicants on the same 20 sealed draws "
         "(`python scripts/run_same_approval.py`).", "",
         "| Both approve the same number | Approval rate | Defaults: typical | Defaults: TrustChain | TrustChain better | Profit: typical | Profit: TrustChain | TrustChain better |",
         "|---|---:|---:|---:|---:|---:|---:|---:|",
         f"| As many as the typical pipeline approves; TrustChain takes its lowest-risk applicants | {ty['approval_rate_mean']:.1%} "
         f"| {ty['default_rate']['typical_mean']:.1%} | **{ty['default_rate']['trustchain_mean']:.1%}** | "
         f"{ty['default_rate']['trustchain_better']} of {ty['default_rate']['draws']} | {ty['profit']['typical_mean']:,.0f} | "
         f"**{ty['profit']['trustchain_mean']:,.0f}** | {ty['profit']['trustchain_better']} of {ty['profit']['draws']} |",
         f"| As many as TrustChain approves; the typical pipeline's cut-off is picked with hindsight | {ar['trustchain']:.1%} "
         f"| {tc['default_rate']['typical_mean']:.1%} | {tc['default_rate']['trustchain_mean']:.1%} | "
         f"{tc['default_rate']['trustchain_better']} of {tc['default_rate']['draws']} (p = {tc['default_rate']['wilcoxon_p']:.2f}) | "
         f"**{tc['profit']['typical_mean']:,.0f}** | {tc['profit']['trustchain_mean']:,.0f} | "
         f"{tc['profit']['trustchain_better']} of {tc['profit']['draws']} |", "",
         "", "**Same approvals and the same review budget**, per 1,000 applicants (the typical pipeline sends its "
         "borderline cases to the same kind of reviewer, who sees the true values):", "",
         "| Per 1,000 applicants | Approved | Defaults among them | Would-be repayers turned away | Reviews used |",
         "|---|---:|---:|---:|---:|"]
    eq = qd.get("same_approvals_and_reviews_per_1000")
    if eq:
        for who, label in (("typical_no_reviews", "Typical pipeline, no reviews"),
                           ("typical_same_reviews", "Typical pipeline, same reviews as TrustChain"),
                           ("trustchain", "**TrustChain**")):
            e = eq[who]
            b.append(f"| {label} | {e['approved']:.0f} | {e['defaults']:.1f} | {e['repayers_turned_away']:.1f} | {e['reviews']:.0f} |")
        dc = eq["defaults_compared"]
        b += ["", f"At the same volume and review budget TrustChain had fewer defaults in {dc['trustchain_better']} of "
              f"{dc['draws']} draws, {abs(dc['mean_difference']):.1f} fewer per 1,000 applicants (95% range "
              f"{dc['ci95'][0]:.1f} to {dc['ci95'][1]:.1f}, p = {dc['wilcoxon_p']:.2f}): a small difference that is not "
              "statistically clear. At this volume the two systems choose almost the same loans."]
    b += ["",
         "**Reading this honestly.** Most of the headline gap comes from how many loans each system approves. The typical "
         f"pipeline trusts the application form, so it believes about {ar['typical']:.0%} of applicants are safe and ends at "
         f"{ty['default_rate']['typical_mean']:.1%} defaults, over its own 12% target. TrustChain works out by itself, from "
         f"checked evidence and its approval guarantee, that only about {ar['trustchain']:.0%} can be approved within the promise. "
         f"At the same approval rate its ranking is still better (first row: {ty['default_rate']['trustchain_better']} of 20 draws). "
         "A typical pipeline told the right approval rate in hindsight reaches about the same default rate "
         "and more profit, partly because TrustChain pays for human reviews (second row). A lender does not have that "
         "hindsight; finding the safe approval rate without it is what the approval guarantee is for. The measured gains "
         "that do not depend on volume are the ones above it: lies caught, the promise kept, and every decision traceable."]
    _put("SAME", "\n".join(b))

r_path = ROOT / "results" / "reviewer_errors.json"
if r_path.exists():
    rd = json.loads(r_path.read_text())
    sm = rd["summary"]
    n = len(rd["seeds"])
    b = [f"In the main evaluation the human reviewer sees the true values. Here a share of reviews and audits goes wrong: "
         "the reviewer believes the applicant's own form, and TrustChain also learns the wrong lesson from it. Frozen "
         f"engine, first {n} sealed draws (`python scripts/run_reviewer_errors.py`).", "",
         "| Reviews that go wrong | Defaults among approved | Profit | Fewer defaults than typical | More profit than typical | Review cost at which profit falls to typical's |",
         "|---:|---:|---:|---:|---:|---:|"]
    for k in [str(x) for x in rd["error_rates"]]:
        e = sm[k]
        b.append(f"| {float(k):.0%} | {e['defaults_among_approved']:.1%} | {e['profit']:,.0f} | {e['draws_fewer_defaults_than_typical']} of {n} "
                 f"| {e['draws_more_profit_than_typical']} of {n} | {e['break_even_review_cost_median']:.0f} (assumed: {rd['review_cost']}) |")
    t = sm["typical"]
    b += ["", f"Typical pipeline on the same draws: {t['defaults_among_approved']:.1%} defaults, profit {t['profit']:,.0f}. "
          "The result barely depends on the reviewer, even when half the reviews go wrong: only about 6% of applications "
          "are reviewed and 5% audited, and the learned trust in each source comes from many cases. Profit stays above the "
          "typical pipeline's until a review costs more than twice the assumed amount."]
    _put("REVIEWER", "\n".join(b))

e_path = ROOT / "results" / "external_lendingclub.json"
if e_path.exists():
    ex = json.loads(e_path.read_text())
    L = ex["labels"]
    keys = ["final_approve_rate", "approved_default_rate", "auto_approved_default_rate_after_shock", "months_over_target",
            "fault_values_corrected_overall", "ece", "profit"]
    L = dict(L, final_approve_rate="Approved automatically or after review",
             months_over_target="Months the risk promise broke (of 18)")
    b = [f"{ex['dataset']}, {ex['default_rate']:.1%} not repaid. The engine was never built or "
         "tuned on this data; its code and policy file are unchanged, and the lender's own risk grade and interest rate "
         f"are not used. Mean of {ex['seeds']} runs (`python scripts/run_external.py 5`).", ""]
    for run in ex["runs"]:
        A, B, tgt = run["aggregate"], run["trustchain_better_in"], run["target_default_rate_approved"]
        b += [f"**Risk promise {tgt:.0%}**" + (" (the same as on the main data)" if abs(tgt - 0.12) < 1e-9 else
                                                " (a level this data can support)"), "",
              "| Measure | Typical pipeline | TrustChain | TrustChain better |", "|---|---:|---:|---:|"]
        for k in keys:
            f_, t_ = A["fixed"][k], A["trustchain"][k]
            fv = "n/a" if f_ is None else _fmt(k, f_)
            tv = "none approved" if t_ is None else _fmt(k, t_)
            hi = k in ("profit", "fault_values_corrected_overall")
            if k in B and f_ is not None and t_ is not None:
                if (t_ > f_) == hi and t_ != f_:
                    tv = f"**{tv}**"
                else:
                    fv = f"**{fv}**"
            got = sum(r["trustchain"][k] is not None for r in run["per_seed"])
            if got < ex["seeds"]:
                tv = tv.replace("**", "") + f" (only {got} of {ex['seeds']} runs approved any)"
                fv = fv.replace("**", "")
            b.append(f"| {L[k]} | {fv} | {tv} | {('' if k not in B else f'{B[k]} of ' + str(ex['seeds']))} |")
        b.append("")
    r12, r18 = ex["runs"][0]["aggregate"], ex["runs"][1]["aggregate"]
    b += [f"**Reading this honestly.** The engine transfers: on loans it has never seen it still catches more planted false "
          f"evidence ({r12['trustchain']['fault_values_corrected_overall']:.0%} against "
          f"{r12['fixed']['fault_values_corrected_overall']:.0%}) and breaks its risk promise in far fewer months. But it "
          "gets there mostly by approving much less: with the 12% promise it can prove no group of applicants is that "
          f"safe, so it approves only {r12['trustchain']['final_approve_rate']:.0%} (the typical pipeline approves "
          f"{r12['fixed']['final_approve_rate']:.0%} and loses money). Its calibration error is not better here. A lender "
          "using this data would first need a stronger risk model; TrustChain's part is to refuse to promise what the "
          "data cannot support, and to say so.", ""]
    aucs = [r["model_auc_on_calibration"] for r in ex["runs"][0]["per_seed"]]
    b += [f"The risk model is weaker on this data (AUC about {sum(aucs) / len(aucs):.2f}, against about 0.8 on the main "
          "dataset): there are fewer columns and the borrowers were already screened by the lender. How the columns were "
          "mapped, including the assumptions, is written at the top of `scripts/run_external.py`."]
    _put("EXTERNAL", "\n".join(b))


# ---- Headline (from the sealed run when it exists)
if s_path.exists():
    T = {t["metric"]: t for t in json.loads(s_path.read_text())["tests"]}
    d, c, m, pr = (T["approved_default_rate"], T["fault_values_corrected_overall"], T["months_over_target"], T["profit"])
    n = d["seeds"]
    h = ["| Defaults among approved loans | Planted false evidence caught | Months the risk promise broke (of 18) | Profit |",
         "|:---:|:---:|:---:|:---:|",
         f"| **{d['trustchain_mean']:.1%}** vs {d['fixed_mean']:.1%} for a typical pipeline | **{c['trustchain_mean']:.0%}** "
         f"vs {c['fixed_mean']:.0%} | **{m['trustchain_mean']:.1f}** vs {m['fixed_mean']:.1f} | "
         f"**{pr['trustchain_mean'] / pr['fixed_mean'] - 1:+.0%}** |", "",
         f"*Sealed test on 4,454 real consumer loans with known repayment outcomes: the decision code was frozen, then run "
         f"once on {n} random draws never used while building it, each replayed over 18 months. TrustChain was better on "
         f"{d['trustchain_better']}/{n}, {c['trustchain_better']}/{n} and {m['trustchain_better']}/{n} of them "
         f"(Wilcoxon p {_p(max(d['wilcoxon_p'], c['wilcoxon_p'], m['wilcoxon_p']))}) and earned more on "
         f"{pr['trustchain_better']}/{n}. Also checked on a second real dataset and under three stress tests "
         "([details](docs/EVALUATION.md#sealed-test-was-it-tuned-until-it-won)).*"]
    sq = ROOT / "results" / "same_approval.json"
    if sq.exists():
        ar = json.loads(sq.read_text())["summary"]["as_run_approval_rate"]
        h += ["", f"*TrustChain approves {ar['trustchain']:.1%} of applicants and the typical pipeline {ar['typical']:.1%}; "
              "most of the gap in defaults comes from that, because TrustChain works out how many it can approve within its "
              "12% promise and the typical pipeline, trusting the form, overshoots it. How the two compare when made to "
              "approve the same number is [measured here](docs/EVALUATION.md#does-it-choose-better-loans-or-just-approve-fewer).*"]
    _put("HEADLINE", "\n".join(h))


# ---- Impact (sealed run)
if s_path.exists():
    T = {t["metric"]: t for t in json.loads(s_path.read_text())["tests"]}
    d, c, pr = T["approved_default_rate"], T["fault_values_corrected_overall"], T["profit"]
    _put("IMPACT", f"In the sealed test, defaults among approved loans fall from {d['fixed_mean']:.1%} to "
         f"{d['trustchain_mean']:.1%}: about **{round((d['fixed_mean'] - d['trustchain_mean']) * 1000)} fewer bad loans per "
         f"1,000 approved**, with {pr['trustchain_mean'] / pr['fixed_mean'] - 1:.0%} more profit. Planted false evidence is "
         f"caught {c['trustchain_mean']:.0%} of the time instead of {c['fixed_mean']:.0%}, and a rejected applicant is told "
         "what would change the answer. Every one of those decisions can be traced, questioned and verified afterwards.")
    sq = ROOT / "results" / "same_approval.json"
    if sq.exists():
        import statistics as _st
        rows = json.loads(sq.read_text())["per_seed"]

        def _per(r, who):
            a = r[who]
            n = a["approved"] / a["approval_rate"]
            return a["approved"] * 1000 / n, a["approved"] * a["default_rate"] * 1000 / n

        ty = [_per(r, "typical_as_run") for r in rows]
        tc = [_per(r, "trustchain_as_run") for r in rows]
        ta, td = _st.mean(x[0] for x in ty), _st.mean(x[1] for x in ty)
        ca, cd = _st.mean(x[0] for x in tc), _st.mean(x[1] for x in tc)
        extra, bad = ta - ca, td - cd
        _put("IMPACT", f"In the sealed test, defaults among approved loans fall from {d['fixed_mean']:.1%} to "
             f"{d['trustchain_mean']:.1%}, with {pr['trustchain_mean'] / pr['fixed_mean'] - 1:.0%} more profit, and planted false "
             f"evidence is caught {c['trustchain_mean']:.0%} of the time instead of {c['fixed_mean']:.0%}.\n\n"
             f"**Per 1,000 applicants:** the typical pipeline approves **{ta:.0f}** and **{td:.0f}** are not repaid; TrustChain "
             f"approves **{ca:.0f}** and **{cd:.0f}** are not repaid. Approving {extra:.0f} more brings {bad:.0f} more bad loans: "
             f"{bad / extra:.0%} of the extra lending, above the 20% point where lending stops paying, so on balance it loses "
             f"money. The cost is access: on balance about {extra - bad:.0f} more applicants who would have repaid are turned "
             "away. A rejected "
             "applicant is told why and what would change the answer, and every decision can be traced, questioned and "
             "verified afterwards.")
