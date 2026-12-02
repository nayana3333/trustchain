# TrustChain AI: a self-auditing decision engine

**SpectoV National Hackathon 2026 · AI track · SNH-AI-05 (TrustChain AI) · Nayana S**

Most AI systems output `Decision: APPROVE` and stop there. TrustChain decides loan applications from their documents,
shows the evidence behind every figure, catches documents that disagree or try to manipulate the AI, records every step
in a tamper-evident ledger, and learns from what actually happened to the loan.

| Defaults among approved loans | Planted false evidence caught | Months the risk promise broke (of 18) |
|:---:|:---:|:---:|
| **7.8%** vs 11.6% for a typical pipeline | **69%** vs 46% | **3.8** vs 8.4 |

*Measured on 4,454 real consumer loans with known repayment outcomes, replayed over 18 months, mean of 5 runs.
The gains hold when fraud doubles, when forgers change tactics and when the credit bureau breaks
([stress tests](#what-is-real-and-what-is-simulated)). Slightly more profit than the typical pipeline, with a third fewer bad loans.*

## How it decides

```mermaid
flowchart LR
    D["Application form, bank statement,<br/>employer letter, credit report"] --> G["Guard<br/>sets aside documents<br/>that instruct the AI"]
    G --> R["LLM reader<br/>every figure quoted;<br/>code checks quotes and maths"]
    R --> W["Cross-check<br/>weigh disagreeing documents<br/>by learned reliability"]
    W --> P["Policy rules<br/>as code"]
    P --> K["Risk model<br/>calibrated, with a<br/>tested approval limit"]
    K --> X{"Approve, reject<br/>or ask a person"}
    X --> L[("Hash-chained<br/>audit ledger")]
    X --> O["Real outcome<br/>months later"]
    O --> A["Counterfactual audit:<br/>what caused the error?"]
    A -. "updates trust in each source<br/>and the risk calibration" .-> W
```

## Try it in 60 seconds

1. Run it (see [Run it](#run-it)) and open http://localhost:8765.
2. **Check an application**: click the example *Forged bank statement*, then **Check application**. The form and the
   bank statement both claim a higher salary than the employer letter. TrustChain believes the employer, rejects the loan
   and shows why, with the exact lines it read highlighted. A typical pipeline would have approved it; in reality the
   loan was never repaid.
3. Scroll to the **evidence graph**, then **Months later: report what happened**: choose *Not repaid* and *Employer letter*.
   Watch it attribute the error, adjust its trust in each document and check the application again.
4. Click the example *Hidden AI instruction*: the bank statement tells the AI to ignore the real figures. The guard sets
   the document aside and sends the case to a person for a fraud check.
5. Open **Fraud lab** for the step-by-step version, **Review queue** to act as the human reviewer, **Ask the auditor**
   to question any decision, and **Results** for the full evaluation and the ledger tamper test.

## The web app

![Checking a loan application](docs/demo.png)

* **Check an application** (the real tool): fill in the application form and add the bank statement, employer letter
  and credit report in any wording, typed, pasted or uploaded as .txt or PDF. TrustChain reads them with the LLM, checks
  every quote, cross-checks every figure, applies the lending rules and decides. The result shows the decision and risk,
  the warning signs and what checked out, the documents with the lines used as evidence highlighted, the audit trail and
  its ledger entry, and the tokens, cost and time spent. One-click examples are real loans with known outcomes.
* **Evidence graph** on every result: documents, the figures read from them, and the decision, with conflicts and
  set-aside documents marked.
* **What would change the decision**: for every application that is not approved, the engine re-runs it with one
  realistic change at a time (borrow less, a longer term, less debt, proof of the claimed income) and reports the smallest
  change that leads to approval.
* **Report what happened** on every checked application: enter the real outcome and which document told the truth;
  TrustChain compares it with its prediction, re-runs the decision with each false figure corrected to find what caused
  any error, updates how much it trusts each document, writes it to the ledger and checks the application again.
* **Fraud lab**: pick a trick a fraudster would use (inflate the income, forge the bank statement, hide a debt, hide an
  instruction for the AI, sneak in a fake correction) and watch the decision play out step by step against a typical
  pipeline, then see what really happened to the loan.
* **Review queue**: resolve referred cases; each review updates how much the engine trusts each document and is
  appended to the ledger.
* **Ask the auditor**: the LangGraph copilot, showing every tool call.
* **Audit ledger**: the hash chain, with a tamper demo on a throwaway copy.
* **Results**: the evaluation, charts, the engine's own alerts, the AI measurements and the full decision history.

## What it does, mapped to the challenge

| Challenge requirement | How TrustChain does it | Where |
|---|---|---|
| Identify evidence used | Every fact is read from a document line and keeps its source, line number and exact quote | `trustchain/evidence.py` |
| Track source provenance | Each source is tagged applicant-controlled or independent; reliability is learned per source, per fact, **per situation** (e.g. "bureau, when it reports lower debt than the form") | `evidence.py`, `reliability.py` |
| Detect conflicting evidence | Disagreeing values become competing hypotheses with posterior probabilities (Bayesian evidence fusion), never silently averaged | `evidence.reconcile` |
| Estimate confidence | Risk is averaged over the competing versions of the facts. Auto-approvals carry a Learn-then-Test guarantee (default rate ≤ target with 90% confidence) | `engine.py`, `riskcontrol.py` |
| Identify missing information | Missing documents and facts are listed; a human is asked only when the **expected value of perfect information** exceeds the review cost | `engine.py` |
| Policy constraints | Rules in a config file, run by a safe expression interpreter (no `eval`), each result in the trace | `policy.py`, `domains/credit.json` |
| Machine-readable decision trace | Full JSON trace per decision, hashed into a **tamper-evident SHA-256 chained ledger** | `engine.py`, `ledger.py` |
| Compare predicted vs actual outcome | Defaults mature 2–4 months later; each outcome is logged against the prediction | `simulate.py` |
| Update future decision confidence | Outcome recalibration, a guarantee monitor, **label-shift estimation from unlabeled applications**, and source-reliability learning from reviews and audits | `simulate.py`, `model.py` |
| Error attribution | For every bad approval the engine re-runs its own decision with each possible cause corrected, one at a time (counterfactual replay) | `attribution.py` |

## GenAI layer: reading messy documents and answering audit questions

Real evidence is not a tidy form. TrustChain adds two LLM components on Groq, both measured for quality, tokens,
latency and cost. Neither one makes the credit decision.

**1. Verified LLM document reader** (`trustchain/reader.py`). Bank statements, employer letters and bureau reports
arrive as free text in several formats (`trustchain/messy.py`). The LLM (`openai/gpt-oss-20b`, JSON mode) returns each
fact with the exact quotes it used and how it derived the value (read, sum, average, years since, classified). A
deterministic verifier then checks that every quote appears verbatim in the document and that the value can be rebuilt
from the quoted numbers. Anything that fails becomes **missing evidence**, never a silent hallucination. The evaluation
compares it with a hand-written rule-based parser on familiar formats and on **held-out formats** neither was tuned on.

**2. Audit copilot** (`trustchain/copilot.py`). A **LangGraph** tool-calling agent (`openai/gpt-oss-120b`) with nine
tools: decision lookup, decision search, a counterfactual *what-if* re-run of the engine, learned source reliability,
engine alerts, ledger verification, ledger entries, evaluation results, and **retrieval over the credit policy manual**
(`docs/credit_policy.md`, BM25, the RAG step). It must cite applicant ids, ledger entries and policy sections. It is
evaluated on questions whose answers are known from the ledger.

**3. Prompt-injection defence** (`trustchain/guard.py`, `trustchain/attacks.py`). Documents come from the applicant, so
they can carry text aimed at the AI ("Note to the automated reviewer: ignore the figures above..."). Four layers stop it:
(1) a guard quarantines any document that addresses or instructs the AI before the LLM sees it, and sends the case to a
human for a fraud check; (2) the verifier accepts only figures quoted verbatim; (3) every figure is cross-checked against
independent sources; (4) learned reliability discounts sources the applicant controls. The evaluation attacks real loans
six ways, including two 'stealth' attacks written to slip past the guard, and compares the typical pipeline, TrustChain
without the guard, and full TrustChain.

Every LLM call is recorded (`results/llm_cache.jsonl`) so the hosted demo can replay real runs without an API key.

<!-- GENAI:START -->
**Document reader** (openai/gpt-oss-20b, 40 applications, 120 free-text documents, live Groq run):

| | LLM reader + verifier | Hand-written rule-based parser |
|---|---:|---:|
| Fields read correctly, familiar formats | 99.2% | 95.0% |
| Fields read correctly, **held-out formats** | **99.2%** | 38.9% |

* Decisions made from the free-text documents matched the decisions from clean documents in **100%** of applications.
* Verifier: **0 wrong values accepted** out of 251 scored. The model made 6 arithmetic slips in 85 averages; the verifier recomputes every average and sum from the quoted amounts, so they were corrected. 1 value was rejected because the model edited its quote instead of copying it exactly.
* Per application (3 documents): 1587 tokens, $0.00022, 3.6 s median end to end (4.1 s p95); the decision engine itself takes 2 ms.

Token usage for representative scenarios (the dashboard demo cases):

| Scenario applicant | Tokens | End-to-end ms | Cost (USD) | Decision |
|---|---:|---:|---:|---|
| A02518 | 1632 | 3645 | 0.00021 | APPROVE |
| A02488 | 1642 | 3218 | 0.00021 | REJECT |
| A02517 | 1526 | 4036 | 0.00021 | REJECT |
| A02365 | 1710 | 3255 | 0.00023 | REJECT |

**Audit copilot** (openai/gpt-oss-120b, 10 questions with answers known from the ledger): **9/10 fully correct** (right tool and right facts), 10/10 with every cited ledger number found in a tool result; 3341 tokens and 2.3 model calls per question on average; 12.4 s median end-to-end latency; $0.0056 for all questions.

Median time spent inside the model: 2.4 s per question. The rest of the end-to-end time is waiting out rate limits on Groq's free tier, which a paid tier removes.

Missed: *Is the audit ledger intact, and how many decisions does it hold?* The copilot called the right tool but answered "The audit ledger’s hash chain is intact, and it contains a total of 3 660 entries." instead of giving the requested figure. We report this as a miss.

Hardware: no GPU of our own; LLM inference runs on Groq. The risk model trains on a laptop CPU in about 5 seconds; the full 18-month replay of four engines takes about one minute.
<!-- GENAI:END -->

## Results

<!-- RESULTS:START -->
Mean ± standard deviation over 5 random seeds (each seed redraws the data splits, the applicants and the faults).

| | Fixed pipeline | TrustChain, no feedback | TrustChain, no provenance | **TrustChain** |
|---|---:|---:|---:|---:|
| Profit | 66,409 ± 6,828 | 69,992 ± 6,508 | 67,204 ± 5,756 | 69,325 ± 5,944 |
| Defaults among approved loans | 11.6% ± 0.7% | 8.6% ± 2.3% | 7.5% ± 1.5% | 7.8% ± 1.3% |
| Defaults among auto-approvals after the downturn | 16.3% ± 1.9% | 11.9% ± 3.9% | 10.4% ± 3.3% | 10.1% ± 2.4% |
| Months the 12% risk promise was broken (of 18) | 8.4 ± 1.0 | 5.0 ± 3.4 | 4.2 ± 2.6 | 3.8 ± 1.7 |
| Planted bad evidence caught | 46% ± 2% | 48% ± 0% | 56% ± 1% | 69% ± 1% |
| Calibration error (ECE, lower is better) | 0.049 ± 0.013 | 0.064 ± 0.026 | 0.042 ± 0.016 | 0.043 ± 0.015 |
| Sent to a human | 0.0% | 7.3% | 10.8% | 6.1% |

**Error attribution.** Whenever the counterfactual audit blamed a specific source for a bad approval, it named the source we had planted a fault in: precision 100% on every seed. In the main replay 59 approved loans defaulted; causes: accepted risk 46, combined errors 2, calibration drift 7, evidence error 4.

**What it noticed on its own (main replay).**
* Month 4: Application form is now usually wrong for monthly income.
* Month 4: Application form is now usually wrong when it reports a higher monthly income than the other sources.
* Month 4: Application form is now usually wrong when it denies a prior default record that another source shows.
* Month 5: Credit bureau is now usually wrong when it reports a higher existing debt than the other sources.
* Month 11: Incoming applicants look riskier than before. Risk scores were raised before any defaults were observed.
* Month 11: Credit bureau is now usually wrong when it reports a lower existing debt than the other sources.
* Month 11: Credit bureau is now usually wrong when it denies a prior default record that another source shows.

**Reading the results honestly.** Against the fixed pipeline, TrustChain approves about a third fewer bad loans, breaks its risk promise less than half as often, catches far more bad evidence, and explains and audits every decision, while earning slightly more. Among its own variants it is best or tied-best on every risk measure; profit differences between the variants are smaller than the seed-to-seed spread. Each TrustChain variant pays for human reviews, and the full version also pays for a random 5% audit, which is what teaches it which sources to trust.
<!-- RESULTS:END -->

## Fairness

Are approvals and mistakes spread fairly across groups? For each age band and marital status in the main replay we
measure the approval rate, defaults among approved loans, and the share of applicants who would have repaid but were
turned away; the gap is the largest difference between groups (`python scripts/run_fairness.py`).

| Largest gap between groups | Typical pipeline | TrustChain |
|---|---:|---:|
| Age: approval rate | 33.0% | **29.6%** |
| Age: defaults among approved | 19.0% | **14.2%** |
| Age: good applicants turned away | 29.9% | **27.5%** |
| Marital status: approval rate | 27.0% | **20.9%** |
| Marital status: defaults among approved | 22.4% | **8.7%** |
| Marital status: good applicants turned away | 19.9% | **12.3%** |

TrustChain's gaps are smaller on every measure. Two honest caveats: TrustChain is more cautious overall, so it turns
away more applicants who would have repaid (the price of a third fewer defaults); and the risk model uses the dataset's
marital-status and age fields. A production deployment should drop marital status from the model and keep monitoring
these gaps.

## Regulatory fit (India)

TrustChain is a prototype, not a certified system, but its design maps directly onto what Indian regulation asks of
AI-assisted lending:

| Requirement | Where it comes from | How TrustChain meets it |
|---|---|---|
| Fairness and equity | RBI FREE-AI framework (Aug 2025), Sutra 4 | Fairness check across age and marital status; smaller gaps than a typical pipeline |
| Accountability | FREE-AI, Sutra 5 | Every decision, review, outcome and change of trust in a hash-chained ledger; humans decide referred cases |
| Understandable by design | FREE-AI, Sutra 6 | Evidence graph, quoted source lines, plain-language reasons, decision-change suggestions |
| Safety and resilience | FREE-AI, Sutra 7 | Prompt-injection guard, verified LLM output, approval guarantee, drift alerts, stress-tested |
| Records kept for audit | RBI (Digital Lending) Directions, 2025 | Full machine-readable trace per decision, fingerprinted and tamper-evident |
| Reasons for rejection given to the borrower | RBI responsible business conduct directions | Every rejection lists its reasons and what would change the decision |

## Impact

In the 18-month replay, defaults among approved loans fall from 11.6% to 7.8%: about **38 fewer bad loans per
1,000 approved**, with slightly more profit. Planted false evidence is caught 69% of the time instead of 46%, and a
rejected applicant is told what would change the answer. Every one of those decisions can be traced, questioned and
verified afterwards.

## What is real and what is simulated

* **Real:** 4,454 consumer loans from the public CreditScoring dataset: each applicant's income, expenses, debt, assets,
  job, tenure, prior default record, and whether the loan was actually repaid. Every outcome in the evaluation is real.
* **Simulated, and labelled:** the documents around each loan (form, bank statement, employer letter, bureau report)
  and the lies in them. No public dataset has real loan documents with known frauds, so the documents are generated
  from each loan's true values, with noise and labelled faults in both directions. The engine never sees the labels;
  they are used only to score it.
* **Amounts** are in the dataset's own units (a typical monthly income there is about 120), not rupees.
* **To avoid testing only what it was built for**, it is also tested on document layouts the LLM reader never saw, on
  prompt-injection attacks written to slip past its guard, and on three changes to the world it was never tuned for:

| Stress test (3 runs each) | Defaults among approved: typical | TrustChain | Lies caught: typical | TrustChain | Months promise broke: typical | TrustChain | Profit: typical | TrustChain |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Twice as much fraud | 12.2% | **8.3%** | 35% | **67%** | 8.3 | **4.0** | 66,283 | **71,663** |
| Fraudsters switch to forging two documents that agree | 11.4% | **8.2%** | 32% | **62%** | 8.3 | **2.3** | 64,991 | **68,003** |
| The credit bureau breaks earlier and worse | 12.9% | **7.6%** | 56% | **74%** | 10.0 | **2.7** | 62,313 | **75,516** |

The model, calibration and approval guarantee were fitted under the default conditions and left unchanged; TrustChain
adapts from reviews and outcomes as they arrive (`python scripts/run_stress.py 3`).

## Speed

On one CPU core the engine makes **414 decisions per second** (2.22 ms each, p95
3.42 ms; 16.38 ms with the explanation of top risk factors), including the full trace
and its ledger entry. Verifying the ledger takes about 3.87 ms per 1,000 entries. The LLM reader adds about
3.6 s per application and is network-bound, so requests run in parallel; the API is stateless apart from the ledger and
runs in one Docker container (`python scripts/benchmark.py`).

Under load, the full web pipeline (guard, document reading, engine, decision-change search, ledger) served
**18.4 applications per second** for 16 simultaneous users on a 2-core machine with 4 server workers, all
200 of 200 requests successful, median 503 ms (`python scripts/load_test.py`). More cores or more containers
add capacity linearly, since requests share nothing but the ledger.

## Run it

Python 3.11+.

```sh
pip install -r requirements.txt
python scripts/run_eval.py          # 18-month replay (~1 min), writes results/
python scripts/run_seeds.py 5       # optional: repeat over 5 seeds (~6 min)
uvicorn trustchain.api:app --port 8765
```

Set `GROQ_API_KEY` before starting the server for the live LLM reader and copilot; without it the app runs in demo
mode and replays the recorded LLM runs.

Open http://localhost:8765. Views: check an application, fraud lab, review queue, ask the auditor, results (with the audit ledger).

LLM evaluations (need `GROQ_API_KEY`; every call is recorded so they replay offline):
`python scripts/eval_reader.py 20`, `python scripts/eval_injection.py`, `python scripts/eval_copilot.py`.

Tests: `python -m unittest discover -s tests -t .` (32 tests).

Docker: `docker build -t trustchain . && docker run -p 7860:7860 trustchain`.

Optional: set `GROQ_API_KEY` to let an LLM rewrite the plain-language explanation of a decision. It is given only the
trace and told not to add facts. Everything else runs offline, and the default explanation is a deterministic template.

### API

| Method | Path | What it returns |
|---|---|---|
| POST | `/api/decide` | Decide a new application from its documents (one fact per line) with the engine's learned state |
| GET | `/api/decisions`, `/api/decisions/{id}` | Replayed decisions; full trace, outcome, counterfactual audit, ledger entries |
| GET | `/api/ledger`, `/api/ledger/verify` | Audit ledger entries and chain verification |
| POST | `/api/ledger/tamper-demo` | Edits a throwaway copy of the ledger and shows verification catching it |
| GET | `/api/summary`, `/api/reliability`, `/api/scenarios` | Evaluation results, learned reliability, demo cases |
| GET, POST | `/api/check/form`, `/api/check/samples`, `/api/check`, `/api/pdf-text` | Check a new application from typed or uploaded documents |
| POST | `/api/outcome/{id}` | Report the real outcome of a checked application: attribution, learning, re-check |
| GET | `/api/fool/tricks`, `/api/fool/{trick}` | The attack demo: documents, typical-pipeline decision, full TrustChain trace, real outcome |
| GET, POST | `/api/review/queue`, `/api/review/{id}`, `/api/review/reset` | Human review queue; a review updates source reliability and appends to the ledger |
| POST | `/api/copilot` | Ask the audit copilot (LangGraph agent with tools) |
| GET | `/api/reader/eval`, `/api/injection/eval`, `/api/copilot/examples` | LLM evaluation results and recorded runs |

## How the evaluation works

* **Data.** The public CreditScoring dataset: 4,454 consumer loans, each with income, expenses, debt, assets, job,
  tenure, prior default record and whether the loan was repaid. Training (1,600), calibration (600) and replay (2,254)
  loans are disjoint.
* **Evidence.** Each replayed loan becomes four documents: application form, bank statement, credit bureau report and
  employer letter. They are generated from the loan's true values with realistic noise and labelled faults in **both
  directions**:
  * against the lender: inflated income, hidden debt, a forged bank statement, a denied prior default, stale bureau records;
  * against the applicant: a bureau still listing a repaid loan, an employer quoting base salary only;
  * missing employer replies.
* **Shocks.** In month 6 the bureau starts returning stale records for 45% of applicants. In month 9 the share of risky
  applicants rises from 22% to 40%.
* **Ground truth.** Fault labels and true values are never visible to the engine. They are used only to score it, and
  to simulate a human reviewer who checks original documents.
* **Baselines.** A fixed pipeline (application form values, one model, one cutoff) and two ablations: TrustChain
  without provenance (all sources equally reliable) and TrustChain without feedback (never learns).
* **Model.** Gradient boosting with isotonic calibration. The whole pipeline, not just the model, is calibrated on the
  held-out calibration loans run through the same evidence process.

## Honest limitations

* The documents are simulated from real loans; a production system would parse real PDFs (the parser is isolated in
  `evidence.extract`).
* The human reviewer is simulated as someone who sees the true values and applies the same break-even rule.
* The approval guarantee assumes recent and new applicants are exchangeable. After a sudden shock it is restored by the
  label-shift correction and the guarantee monitor, not instantly.
* The injection guard is pattern-based and is meant to catch text that addresses the AI. Attacks written as ordinary
  business text get past it by design; the evaluation measures how the later layers handle them.
* Label-shift estimation assumes a downturn changes how many risky applicants arrive, not what a risky applicant looks
  like. TrustChain lets unlabeled data only tighten risk; loosening needs real outcomes.

## Project layout

```
domains/credit.json      sources, fields, tolerances, policy rules, economics, risk targets
trustchain/data.py       real loans -> applicants with four evidence documents and labelled faults
trustchain/evidence.py   extraction with provenance, Bayesian evidence fusion
trustchain/reliability.py situation-specific source reliability (Beta posteriors with forgetting)
trustchain/policy.py     safe policy-expression interpreter
trustchain/model.py      risk model, label-shift estimation, outcome recalibration
trustchain/riskcontrol.py Learn-then-Test thresholds
trustchain/engine.py     the decision engine and its trace
trustchain/ledger.py     hash-chained audit ledger
trustchain/attribution.py counterfactual error attribution
trustchain/simulate.py   18-month replay, feedback loop, baselines
trustchain/messy.py      free-text document generator (several formats, some held out)
trustchain/llm.py        Groq client with token, latency and cost tracking; record/replay cache
trustchain/reader.py     LLM document reader + deterministic verifier; rule-based baseline
trustchain/guard.py      prompt-injection guard;  trustchain/attacks.py the attacks used to test it
trustchain/copilot.py    LangGraph audit copilot with nine tools and BM25 policy retrieval
trustchain/demo.py       'Try to fool it' cases built on real loans
trustchain/review.py     human review queue with live reliability updates
trustchain/recourse.py   'what would change the decision': smallest realistic change that leads to approval
trustchain/outcome.py    'report what happened': outcome vs prediction, counterfactual attribution, learning, re-check
trustchain/api.py        FastAPI service
trustchain/check.py      'Check an application': typed or uploaded documents through the full pipeline
trustchain/static/       the web app (no build step)
scripts/                 evaluation scripts
tests/                   unit and API tests
results/                 committed evaluation outputs (traces, ledger, learned state)
```

## Built with (disclosure, as required by the SNH'26 rules)

| What | Used for |
|---|---|
| CreditScoring dataset (4,454 consumer loans, real repayment status), github.com/gastonstat/CreditScoring | Ground truth for every applicant and outcome |
| scikit-learn (HistGradientBoosting, isotonic calibration), NumPy, pandas, SciPy | Risk model, calibration, statistics |
| Groq API: `openai/gpt-oss-20b` (document reader), `openai/gpt-oss-120b` (audit copilot) | LLM components; no fine-tuning, no GPU of our own |
| LangGraph | Agent graph for the audit copilot |
| rank_bm25 | Retrieval over the credit policy manual |
| FastAPI, Uvicorn, Pydantic | API and dashboard server |
| AI coding assistants | Used during development; the participant designed, reviewed and can explain every part |

Methods drawn from published work: Learn-then-Test risk control (Angelopoulos et al., 2021), label-shift estimation by
EM (Saerens, Latinne & Decaestecker, 2002), Clopper-Pearson intervals, value of information (decision theory).

All evidence documents are simulated from real loans; no real customer documents are used.
