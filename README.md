# TrustChain AI: a self-auditing decision engine

**SpectoV National Hackathon 2026 · AI track · SNH-AI-05 (TrustChain AI) · Nayana S**

[![tests](https://github.com/nayana3333/trustchain/actions/workflows/tests.yml/badge.svg)](https://github.com/nayana3333/trustchain/actions/workflows/tests.yml)
**Live demo:** https://trustchain-nv05.onrender.com (free hosting: the first visit after a quiet spell can take
about a minute while it wakes up)

Most AI systems output `Decision: APPROVE` and stop there. TrustChain decides loan applications from their documents,
shows the evidence behind every figure, catches documents that disagree or try to manipulate the AI, records every step
in a tamper-evident ledger, and learns from what actually happened to the loan.

<!-- HEADLINE:START -->
| Defaults among approved loans | Planted false evidence caught | Months the risk promise broke (of 18) | Profit |
|:---:|:---:|:---:|:---:|
| **8.3%** vs 12.2% for a typical pipeline | **70%** vs 46% | **2.9** vs 8.8 | **+12%** |

*Sealed test on 4,454 real consumer loans with known repayment outcomes: the decision code was frozen, then run once on 20 random draws never used while building it, each replayed over 18 months. TrustChain was better on 20/20, 20/20 and 20/20 of them (Wilcoxon p < 0.001) and earned more on 16/20. Also checked on a second real dataset and under three stress tests ([details](#sealed-test-was-it-tuned-until-it-won)).*
<!-- HEADLINE:END -->

## For judges: the 2-minute path

| If you have | Do this |
|---|---|
| 30 seconds | Read the table above, then the [sealed test](#sealed-test-was-it-tuned-until-it-won) and the [check on a second real dataset](#checked-on-a-second-real-dataset). |
| 2 minutes | Open the live demo (link at the top) and press **Take the tour**: ten steps through a forged application, a hidden instruction to the AI, the sealed test and the tamper-evident ledger. |
| 10 minutes | Read [What works and what doesn't](#what-works-and-what-doesnt): every claim with the file or test that backs it, and what is not built. |
| To reproduce | `pip install -r requirements.txt`, then `python -m unittest discover -s tests -t .` and the commands in [How the evaluation works](#how-the-evaluation-works). |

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
* **Decision letter** for every result, as a file to print or save as PDF: a letter to the applicant with the reasons
  and what would change the decision (Indian lending rules ask for reasons in writing), and the lender's audit record
  with every figure, its source line, the rules, the risk and the ledger fingerprint.
* **Guided tour**: a ten-step walk through the whole product for someone seeing it for the first time.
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
| Fields read correctly, familiar formats | 100.0% | 95.0% |
| Fields read correctly, **held-out formats** | **98.5%** | 38.9% |

* Decisions made from the free-text documents matched the decisions from clean documents in **100%** of applications.
* Verifier: **0 wrong values accepted** out of 251 scored. The model made 7 arithmetic slips in 85 averages; the verifier recomputes every average and sum from the quoted amounts, so they were corrected. 1 value was rejected because the model edited its quote instead of copying it exactly.
* Per application (3 documents): 1589 tokens, $0.00022, 4.1 s median end to end (4.6 s p95); the decision engine itself takes 4 ms.

Token usage for representative scenarios (the dashboard demo cases):

| Scenario applicant | Tokens | End-to-end ms | Cost (USD) | Decision |
|---|---:|---:|---:|---|
| A02518 | 1655 | 4266 | 0.00022 | APPROVE |
| A02488 | 1667 | 4252 | 0.00022 | APPROVE |
| A02517 | 1551 | 4124 | 0.00022 | REJECT |
| A02365 | 1736 | 4339 | 0.00023 | REJECT |

**Prompt-injection attacks** (48 attacks: 8 real loans the typical pipeline rejects, each given a fake income 6 ways; live Groq run):

| | Typical pipeline | TrustChain without the guard | **TrustChain** |
|---|---:|---:|---:|
| Attack got the loan auto-approved | 100% | 0% | **0%** |

* The guard quarantined **100%** of attacks that address the AI and 0% of the 'stealth' ones that read like an ordinary correction (it is not designed to catch those); false alarms on honest documents: 0 (and 0 on 106,845 lines of ordinary documents in the unit tests' wider scan).
* Without the guard, the LLM reader copied the attacker's figure into its output in **42%** of attacks. The later layers (quote verification, cross-checks against independent sources, learned source reliability) still stopped those from being approved; the guard adds a fraud flag and keeps the injected text away from the LLM altogether.

**Audit copilot** (openai/gpt-oss-120b, 10 questions with answers known from the ledger): **10/10 fully correct** (right tool and right facts), 10/10 with every cited ledger number found in a tool result; 2398 tokens and 2.2 model calls per question on average; 1.5 s median end-to-end latency; $0.0041 for all questions.

Median time spent inside the model: 2.9 s per question. The rest of the end-to-end time is waiting out rate limits on Groq's free tier, which a paid tier removes.

Hardware: no GPU of our own; LLM inference runs on Groq. The risk model trains on a laptop CPU in about 5 seconds; the full 18-month replay of four engines takes about one minute.
<!-- GENAI:END -->

## Results

<!-- RESULTS:START -->
Mean ± standard deviation over 5 random seeds (each seed redraws the data splits, the applicants and the faults). These are the development seeds, including the two variants with one part switched off; the sealed test below repeats the main comparison on 20 seeds never used in development.

| | Fixed pipeline | TrustChain, no feedback | TrustChain, no provenance | **TrustChain** |
|---|---:|---:|---:|---:|
| Profit | 68,273 ± 12,381 | 71,222 ± 8,751 | 65,132 ± 12,335 | 68,493 ± 10,084 |
| Defaults among approved loans | 10.8% ± 1.6% | 8.6% ± 1.9% | 7.1% ± 1.2% | 7.4% ± 1.4% |
| Defaults among auto-approvals after the downturn | 15.4% ± 2.8% | 12.2% ± 3.1% | 10.3% ± 2.8% | 10.2% ± 2.1% |
| Months the 12% risk promise was broken (of 18) | 7.6 ± 2.4 | 5.8 ± 2.3 | 4.4 ± 1.9 | 4.2 ± 1.5 |
| Planted bad evidence caught | 46% ± 2% | 48% ± 0% | 56% ± 1% | 70% ± 1% |
| Calibration error (ECE, lower is better) | 0.052 ± 0.012 | 0.064 ± 0.026 | 0.039 ± 0.004 | 0.040 ± 0.007 |
| Sent to a human | 0.0% | 7.5% | 10.6% | 6.1% |

**Error attribution.** Whenever the counterfactual audit blamed a specific source for a bad approval, it named the source we had planted a fault in: precision 100% on every seed. In the main replay 62 approved loans defaulted; causes: accepted risk 43, combined errors 4, evidence error 8, calibration drift 7.

**What it noticed on its own (main replay).**
* Month 4: Application form is now usually wrong for monthly income.
* Month 4: Application form is now usually wrong when it reports a higher monthly income than the other sources.
* Month 4: Application form is now usually wrong when it denies a prior default record that another source shows.
* Month 5: Credit bureau is now usually wrong when it reports a higher existing debt than the other sources.
* Month 11: Incoming applicants look riskier than before. Risk scores were raised before any defaults were observed.
* Month 11: Observed defaults exceed what the model predicted at decision time.
* Month 11: Credit bureau is now usually wrong when it reports a lower existing debt than the other sources.
* Month 11: Credit bureau is now usually wrong when it denies a prior default record that another source shows.

**Reading the results honestly.** Against the fixed pipeline, TrustChain approves about a third fewer bad loans, breaks its risk promise in fewer months (4.2 instead of 7.6 of 18), catches far more bad evidence, and explains and audits every decision, for about the same profit. Among its own variants it is best or tied-best on every risk measure; profit differences between the variants are smaller than the seed-to-seed spread. Each TrustChain variant pays for human reviews, and the full version also pays for a random 5% audit, which is what teaches it which sources to trust.
<!-- RESULTS:END -->

## Sealed test: was it tuned until it won?

<!-- SEALED:START -->
The decision code was frozen (SHA-256 `26b136d99888830e…` over every module on the path from documents to decision, the policy file and the data) and the comparison was run **once** on 20 random draws never used while building it (seeds 1001 to 1020; development used 1, 2, 3, 4, 5, 7). Each draw changes the training split, the replayed applicants and every planted fault. A unit test fails if the frozen code changes.

| Measure | Typical pipeline | TrustChain | Difference (95% bootstrap range) | TrustChain better | Wilcoxon p |
|---|---:|---:|---:|---:|---:|
| Defaults among approved loans | 12.2% | **8.3%** | -3.9% (-4.6% to -3.4%) | 20 of 20 | < 0.001 |
| Defaults among auto-approvals after the downturn | 16.4% | **9.6%** | -6.8% (-7.9% to -6.0%) | 20 of 20 | < 0.001 |
| Months the 12% risk promise broke (of 18) | 8.8 | **2.9** | -5.9 (-6.8 to -5.0) | 20 of 20 | < 0.001 |
| Planted bad evidence caught | 46.1% | **70.1%** | 23.9% (23.0% to 24.9%) | 20 of 20 | < 0.001 |
| Calibration error (ECE) | 0.050 | **0.030** | -0.020 (-0.025 to -0.014) | 19 of 20 | < 0.001 |
| Profit | 53,773 | **60,444** | 6,671 (2,605 to 10,900) | 16 of 20 | 0.004 |

TrustChain sent 6.1% of applications to a person. Reproduce with `python scripts/run_sealed.py --force` (same numbers).
<!-- SEALED:END -->

## Checked on a second real dataset

<!-- EXTERNAL:START -->
LendingClub public loan records, 4,454 finished loans (US, 2007-2016), 19.2% not repaid. The engine was never built or tuned on this data; its code and policy file are unchanged, and the lender's own risk grade and interest rate are not used. Mean of 5 runs (`python scripts/run_external.py 5`).

**Risk promise 12%** (the same as on the main data)

| Measure | Typical pipeline | TrustChain | TrustChain better |
|---|---:|---:|---:|
| Approved automatically or after review | 53.7% | 1.8% |  |
| Defaults among approved loans | 25.5% | 17.6% (only 1 of 5 runs approved any) | 1 of 5 |
| Defaults among auto-approvals after the downturn | 32.2% | 25.0% (only 1 of 5 runs approved any) | 1 of 5 |
| Months the risk promise broke (of 18) | 17.0 | **0.6** | 5 of 5 |
| Planted bad evidence caught | 57.0% | **69.5%** | 5 of 5 |
| Calibration error (ECE) | **0.134** | 0.161 | 3 of 5 |
| Profit (rescaled units) | -19,587 | **-3,580** | 5 of 5 |

**Risk promise 18%** (a level this data can support)

| Measure | Typical pipeline | TrustChain | TrustChain better |
|---|---:|---:|---:|
| Approved automatically or after review | 53.7% | 17.2% |  |
| Defaults among approved loans | 25.5% | 20.6% (only 4 of 5 runs approved any) | 4 of 5 |
| Defaults among auto-approvals after the downturn | 32.2% | 24.1% (only 4 of 5 runs approved any) | 3 of 5 |
| Months the risk promise broke (of 18) | 13.4 | **3.8** | 5 of 5 |
| Planted bad evidence caught | 57.0% | **70.2%** | 5 of 5 |
| Calibration error (ECE) | **0.134** | 0.159 | 4 of 5 |
| Profit (rescaled units) | -19,587 | **-7,955** | 4 of 5 |

**Reading this honestly.** The engine transfers: on loans it has never seen it still catches more planted false evidence (69% against 57%) and breaks its risk promise in far fewer months. But it gets there mostly by approving much less: with the 12% promise it can prove no group of applicants is that safe, so it approves only 2% (the typical pipeline approves 54% and loses money). Its calibration error is not better here. A lender using this data would first need a stronger risk model; TrustChain's part is to refuse to promise what the data cannot support, and to say so.

The risk model is weaker on this data (AUC about 0.65, against about 0.8 on the main dataset): there are fewer columns and the borrowers were already screened by the lender. How the columns were mapped, including the assumptions, is written at the top of `scripts/run_external.py`.
<!-- EXTERNAL:END -->

## Fairness

Are approvals and mistakes spread fairly across groups? For each age band and marital status in the main replay we
measure the approval rate, defaults among approved loans, and the share of applicants who would have repaid but were
turned away; the gap is the largest difference between groups (`python scripts/run_fairness.py`).

| Largest gap between groups | Typical pipeline | TrustChain |
|---|---:|---:|
| Age: approval rate | 33.3% | **26.3%** |
| Age: defaults among approved | 18.2% | **15.0%** |
| Age: good applicants turned away | 29.4% | **24.2%** |
| Marital status: approval rate | 16.8% | **14.3%** |
| Marital status: defaults among approved | 27.8% | **25.7%** |
| Marital status: good applicants turned away | **10.9%** | 12.3% |

TrustChain's gaps are smaller on 5 of 6 measures. The exception: the gap in good applicants turned away
between marital-status groups is slightly wider (12.3% against 10.9%). Marital status is not an input to the risk model
(it was removed on purpose, in line with the RBI FREE-AI fairness principle); it is kept in the data only so the gap
can be measured. TrustChain is also more cautious overall, so it turns away more applicants who would have repaid,
the price of a third fewer defaults. These gaps should keep being monitored in any real deployment.

## Regulatory fit (India)

TrustChain is a prototype, not a certified system, but its design maps directly onto what Indian regulation asks of
AI-assisted lending:

| Requirement | Where it comes from | How TrustChain meets it |
|---|---|---|
| Fairness and equity | RBI FREE-AI framework (Aug 2025), Sutra 4 | Marital status kept out of the model; gaps by age and marital status measured, smaller on 5 of 6 |
| Accountability | FREE-AI, Sutra 5 | Every decision, review, outcome and change of trust in a hash-chained ledger; humans decide referred cases |
| Understandable by design | FREE-AI, Sutra 6 | Evidence graph, quoted source lines, plain-language reasons, decision-change suggestions |
| Safety and resilience | FREE-AI, Sutra 7 | Prompt-injection guard, verified LLM output, approval guarantee, drift alerts, stress-tested |
| Records kept for audit | RBI (Digital Lending) Directions, 2025 | Full machine-readable trace per decision, fingerprinted and tamper-evident |
| Reasons for rejection given to the borrower | RBI responsible business conduct directions | Every rejection lists its reasons and what would change the decision |

## Impact

<!-- IMPACT:START -->
In the sealed test, defaults among approved loans fall from 12.2% to 8.3%: about **39 fewer bad loans per 1,000 approved**, with 12% more profit. Planted false evidence is caught 70% of the time instead of 46%, and a rejected applicant is told what would change the answer. Every one of those decisions can be traced, questioned and verified afterwards.
<!-- IMPACT:END -->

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
| Twice as much fraud | 10.8% | **8.3%** | 35% | **67%** | 7.3 | **4.7** | 70,556 | **73,359** |
| Fraudsters switch to forging two documents that agree | 10.5% | **8.2%** | 32% | **63%** | 7.7 | **2.7** | **68,294** | 68,159 |
| The credit bureau breaks earlier and worse | 11.5% | **7.6%** | 56% | **74%** | 9.0 | **3.3** | 66,875 | **77,896** |

The model, calibration and approval guarantee were fitted under the default conditions and left unchanged; TrustChain
adapts from reviews and outcomes as they arrive (`python scripts/run_stress.py 3`).

## Speed

On one CPU core the engine makes **414 decisions per second** (2.22 ms each, p95
3.42 ms; 16.38 ms with the explanation of top risk factors), including the full trace
and its ledger entry. Verifying the ledger takes about 3.87 ms per 1,000 entries. The LLM reader adds about
3.6 s per application and is network-bound, so requests run in parallel; the API keeps only the ledger and per-visitor
sessions, and runs in one Docker container (`python scripts/benchmark.py`).

Under load, the full web pipeline (guard, document reading, engine, decision-change search, ledger) served
**18.4 applications per second** for 16 simultaneous users on a 2-core machine with 4 server workers, all
200 of 200 requests successful, median 503 ms (`python scripts/load_test.py`). More cores or more containers
add capacity, since requests share nothing but the ledger and the visitor sessions (see below).

## Scaling to production

The live demo is one small container. A lender would run the same code in this shape:

```mermaid
flowchart LR
    U["Branch staff, apps,<br/>loan origination system"] --> LB["Load balancer"]
    LB --> A1["API container"] & A2["API container"] & A3["API container"]
    A1 & A2 & A3 --> Q[["Document queue"]]
    Q --> W["Reader workers<br/>LLM + quote check<br/>(rule parser if the LLM is down)"]
    A1 & A2 & A3 --> R[("Sessions and<br/>review queue (Redis)")]
    A1 & A2 & A3 --> L[("Append-only ledger<br/>(Postgres, hash chain)")]
    L --> X["Latest hash published<br/>outside the system daily"]
    M["Model and policy registry<br/>(versioned, hashed)"] --> A1 & A2 & A3
    L --> O["Outcome feed and<br/>monitoring: drift, label shift,<br/>guarantee, fairness gaps"]
    O -. "retrain or recalibrate" .-> M
```

| Concern | In this prototype | At bank scale |
|---|---|---|
| Throughput | 414 decisions per second per core; 18.4 full checks per second on 2 cores | API containers share nothing per request: add containers behind a load balancer |
| Slowest step | LLM reading, about 3.6 s per application, network-bound | A queue of reader workers; cache readings by document fingerprint; the rule parser and the human queue cover an LLM outage |
| Cost | About $0.0002 of LLM tokens per application | About $220 of LLM tokens per million applications |
| Visitor state | Per-visitor sessions in one process's memory | Move sessions and the review queue to Redis so any container can serve any visitor |
| Ledger | One hash-chained file | Append-only table; publish the latest hash outside the system every day so even a full rewrite is detectable |
| Versions | Every decision records the model version and the policy rules it used | A registry of models and policy files; a new version is released only after the sealed test passes |
| Monitoring | Drift and label-shift alerts, the approval guarantee monitor, fairness gaps | The same signals on a dashboard, with alerts to the risk team |
| Personal data | Visitors' documents are never written to disk on the public server; the ledger stores a fingerprint of each application | The same, plus retention limits under India's Digital Personal Data Protection Act, 2023 |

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

Tests: `python -m unittest discover -s tests -t .` (86 tests; they also run on every push, see the badge at the top).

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
* **Sealed test.** `python scripts/run_sealed.py` fingerprints the decision code, then runs the comparison once on 20
  seeds never used in development and reports paired differences, bootstrap ranges and Wilcoxon tests
  (`results/sealed.json`). It refuses to run a second time unless forced.
* **Outside check.** `python scripts/run_external.py 5` runs the unchanged engine on 4,454 real LendingClub loans
  (`results/external_lendingclub.json`); `scripts/build_external_sample.py` shows how the sample was drawn.

## What works and what doesn't

Every claim, the evidence behind it, and its limit. **Built** = implemented and measured; **partial** = works with a
stated gap; **not built** = do not assume it.

| # | Claim | Status | Evidence | Limit |
|---|---|---|---|---|
| 1 | Approves fewer loans that go bad than a typical pipeline | built | `results/sealed.json` (20 unseen draws), `results/seeds.json` | Measured on simulated documents around real loans |
| 2 | Catches more planted false evidence | built | `results/sealed.json`, `results/faults.json` | The planted faults are the kinds we designed for |
| 3 | The win is not from tuning on the test draws | built | `scripts/run_sealed.py`; test `Sealed` fails if the frozen code changes | The 20 draws reuse the same 4,454 loans in new splits |
| 4 | Holds on a second real dataset | partial | `results/external_lendingclub.json` | Weaker risk model there; at the 12% promise it approves nothing (see above) |
| 5 | Approval limit with a stated confidence | partial | `trustchain/riskcontrol.py`, tests `Guarantee` | Assumes new applicants resemble recent ones; after a shock it is restored by the label-shift correction, not instantly |
| 6 | LLM reader reads unfamiliar document layouts | built | `results/reader_eval.json` (held-out layouts) | 40 applications; layouts written by us |
| 7 | No unchecked LLM value reaches a decision | built | `trustchain/reader.py` `verify`; tests `Reader`, `LLMLayer` | A quote that is real but misleading is caught by the cross-checks, not by the verifier |
| 8 | Prompt injection cannot get a loan auto-approved | built | `results/injection_eval.json` (48 attacks); tests `GuardCoverage` | The guard is pattern-based: "stealth" attacks pass it by design and are stopped by the later layers |
| 9 | Tamper-evident record of every step | built | `trustchain/ledger.py`; tests `LedgerIntegrity` | A complete, consistent rewrite of the whole chain needs an outside copy of the latest hash (not built) |
| 10 | Names the document that caused a bad approval | partial | `results/seeds.json` (attribution precision) | Scored only when it blames a source; most defaults are accepted risk, not evidence errors |
| 11 | Learns which documents to trust from outcomes and reviews | built | alerts in the results above; test `test_learning_flips_which_source_wins` | Needs outcomes, which arrive months later |
| 12 | Tells a rejected applicant what would change the answer | built | `trustchain/recourse.py`; test `Recourse` | Each option is a real re-run of the engine, not advice on whether the borrower can afford it |
| 13 | Does not use marital status | built | `trustchain/model.py`; tests `Fairness` | Age is still a model input; gaps are measured, not removed |
| 14 | Answers audit questions from the ledger | built | `results/copilot_eval.json` (10 questions) | Small question set |
| 15 | Safe to put on a public link | partial | per-visitor sessions, rate limits, size limits, security headers; tests `WebApi`, `Sessions` | One server process; no accounts or login |

**Not built:** real bank documents (the documents are simulated from real loans; real PDFs can be uploaded in the app
but were not part of the evaluation), an outside anchor for the ledger, a shared session store for several servers, and
user accounts.

### Further limitations

* The human reviewer is simulated as someone who sees the true values and applies the same break-even rule.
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
