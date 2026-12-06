<div align="center">
  <img src="docs/assets/logo.svg" width="76" alt="TrustChain logo">
  <h1>TrustChain AI</h1>
  <p><b>Loan decisions that show their evidence, catch forged documents and audit themselves.</b></p>
  <p>
    <a href="https://github.com/nayana3333/trustchain/actions/workflows/tests.yml"><img src="https://github.com/nayana3333/trustchain/actions/workflows/tests.yml/badge.svg" alt="tests"></a>
    <a href="https://trustchain-nv05.onrender.com"><img src="https://img.shields.io/badge/live%20app-online-0f7a52" alt="live app"></a>
    <a href="https://youtu.be/aLlD0aMle3c"><img src="https://img.shields.io/badge/demo%20video-4%3A22-c4302b?logo=youtube&logoColor=white" alt="demo video"></a>
    <a href="docs/TrustChain_AI_slides.pdf"><img src="https://img.shields.io/badge/slides-PDF-1d6b50" alt="slides"></a>
    <img src="https://img.shields.io/badge/python-3.12-0f5c40" alt="python 3.12">
    <img src="https://img.shields.io/badge/tests-116-0f5c40" alt="116 tests">
    <img src="https://img.shields.io/badge/real%20loans-4%2C454%20%2B%204%2C454-0f5c40" alt="real loans">
    <img src="https://img.shields.io/badge/SNH'26-AI%20track%20%C2%B7%20SNH--AI--05-555" alt="SNH'26 AI track">
  </p>
  <p>
    <a href="https://trustchain-nv05.onrender.com"><b>Live app</b></a> &nbsp;·&nbsp;
    <a href="https://youtu.be/aLlD0aMle3c"><b>Demo video</b></a> &nbsp;·&nbsp;
    <a href="docs/TrustChain_AI_slides.pdf"><b>Slides</b></a> &nbsp;·&nbsp;
    <a href="https://trustchain-nv05.onrender.com/docs"><b>API docs</b></a> &nbsp;·&nbsp;
    <a href="#see-it-in-two-minutes">2-minute tour</a> &nbsp;·&nbsp;
    <a href="docs/QUICKSTART.md">Quick start and FAQ</a> &nbsp;·&nbsp;
    <a href="#results-at-a-glance">Results</a> &nbsp;·&nbsp;
    <a href="#how-it-decides">How it decides</a> &nbsp;·&nbsp;
    <a href="docs/EVALUATION.md">Evaluation</a> &nbsp;·&nbsp;
    <a href="docs/ARCHITECTURE.md">Architecture</a>
  </p>
  <sub>SpectoV National Hackathon 2026 · AI track · challenge SNH-AI-05 · built by Nayana S</sub>
</div>

<br>

<p align="center">
  <a href="https://youtu.be/aLlD0aMle3c"><img src="docs/assets/video-thumb.jpg" width="860" alt="Watch the TrustChain AI walkthrough on YouTube (4:22)"></a>
  <br>
  <sub>Click to watch the 4-minute walkthrough on YouTube, or <a href="https://trustchain-nv05.onrender.com">open the live app</a> and try it yourself.</sub>
</p>

## The problem

Lenders now let AI read loan documents and decide. Most such systems return `Decision: APPROVE` and nothing else.

Take one real loan from the dataset. The application form and the bank statement both claim a monthly salary of about
170; the employer's letter says 95. A pipeline that takes the form at its word approves the loan, and the loan is never
repaid. Afterwards nobody can say which document caused the mistake, whether the AI misread anything, or whether the
decision record was changed later.

**Who it's for:** credit and risk teams at banks, NBFCs and lending apps, who must explain every decision; the auditors
who check them; and applicants, who deserve clear reasons.

## What TrustChain does

* **Reads documents in any wording.** An LLM pulls out every figure and must quote the exact line it came from. Code
  checks that the quote is really in the document and redoes the arithmetic, so a made-up number cannot reach a decision.
* **Cross-checks every figure.** When documents disagree, it weighs them by how often each kind of source has been right
  before, in that situation, and never quietly averages them.
* **Sets aside documents that talk to the AI.** A bank statement that says "ignore the figures above" is quarantined and
  the case goes to a person.
* **Decides with a tested limit.** Lending rules run as code, a calibrated risk model estimates the chance of default,
  and automatic approvals carry a stated statistical guarantee. A person is asked only when their answer is worth more
  than the review costs.
* **Explains itself.** Plain-language reasons, the evidence graph, what would change the decision, live what-if sliders
  that re-decide in milliseconds, and a decision letter for the applicant and the auditor.
* **Proves and learns.** Every step goes into a hash-chained ledger that nobody can quietly edit, and anyone can
  re-verify it in their own browser (or with `scripts/verify_ledger.py`) against the fingerprint published in this
  repository, without trusting the server. When the real outcome arrives months later, it works out which document
  misled it and adjusts how much it trusts each source.

### Every SNH-AI-05 requirement, and where to see it

| The challenge asks the system to… | See it in the live app | Code | Checked by tests |
|---|---|---|---|
| Identify evidence used | Check an application → **Documents**: every line the AI used is highlighted | `reader.py`, `check.py` | `Reader`, `LLMLayer`, `Evidence` |
| Track source provenance | Each figure carries its document, line and exact quote; the **evidence graph** links them to the decision | `evidence.py`, `reader.py` | `Evidence.every_fact_has_a_line_and_quote` |
| Detect conflicting evidence | **Documents disagree** in the evidence graph; conflicting figures marked in red | `evidence.py` | `Evidence.inflated_income_is_overruled`, `forged_statement_is_doubted` |
| Estimate confidence | Risk gauge, probability for each version of a disputed figure, the stated 12% guarantee | `model.py`, `riskcontrol.py`, `engine.py` | `Guarantee`, `RiskControl`, `Model` |
| Identify missing information | "… is missing" signals and **Not found in any document** in the graph; a person is asked when that is worth it | `engine.py`, `evidence.py` | `Engine.missing_employer_is_reported`, `Policy.missing_input_is_reported` |
| Generate a machine-readable decision trace | **Download the decision trace (JSON)** under every decision; `/api/decisions/{id}`; the ledger export | `engine.py`, `ledger.py` | `Engine.trace_has_required_parts`, `LedgerIntegrity` |
| Compare predicted with actual outcome | **Months later: report what happened** under every decision; Results → 18-month replay | `outcome.py`, `metrics.py` | `Outcome`, `OutcomeReports` |
| Update future decision confidence | Fraud lab → **Learning changes a later decision**; trust per source and situation | `reliability.py`, `attribution.py` | `Evidence.learning_flips_which_source_wins`, `Review` |
| Error attribution (expected output) | The outcome report names the document that misled it; Results → 193 of 194 found | `attribution.py` | `Attribution.blames_the_planted_source` |
| Audit trail (expected output) | **Audit trail, fingerprint and AI cost** under every decision; Results → **Verify it in your browser** | `ledger.py`, `anchor.py` | `LedgerIntegrity`, `WebApi` |

## Results at a glance

<!-- HEADLINE:START -->
| Defaults among approved loans | Planted false evidence caught | Months the risk promise broke (of 18) | Profit |
|:---:|:---:|:---:|:---:|
| **8.3%** vs 12.2% for a typical pipeline | **70%** vs 46% | **2.9** vs 8.8 | **+12%** |

*Sealed test on 4,454 real consumer loans with known repayment outcomes: the decision code was frozen, then run once on 20 random draws never used while building it, each replayed over 18 months. TrustChain was better on 20/20, 20/20 and 20/20 of them (Wilcoxon p < 0.001) and earned more on 16/20. Also checked on a second real dataset and under three stress tests ([details](docs/EVALUATION.md#sealed-test-was-it-tuned-until-it-won)).*

*TrustChain approves 37.5% of applicants and the typical pipeline 50.8%; most of the gap in defaults comes from that, because TrustChain works out how many it can approve within its 12% promise and the typical pipeline, trusting the form, overshoots it. How the two compare when made to approve the same number is [measured here](docs/EVALUATION.md#does-it-choose-better-loans-or-just-approve-fewer).*
<!-- HEADLINE:END -->

| Also measured | Result |
|---|---|
| Second real dataset (4,454 LendingClub loans), never used to build it | Still catches more planted lies (69% vs 57%) and breaks its risk promise far less often. With the same 12% promise it approves only 2%, because this data cannot support that promise; with an 18% promise it approves 17% and has fewer defaults than the typical pipeline (20.6% vs 25.5%) with far smaller losses ([full results](docs/EVALUATION.md#checked-on-a-second-real-dataset)) |
| LLM reader on document layouts it never saw | 98.5% of figures right, against 38.9% for a hand-written parser; 0 wrong values accepted |
| 48 prompt-injection attacks | 0 loans auto-approved (a typical pipeline: 48 of 48) |
| Audit copilot on 10 questions with known answers | 10 of 10 right, every cited ledger entry found in a tool result |
| Same approval rate for both | Approves 37.5% against the typical pipeline's 50.8%, and most of the default gap comes from that. At the typical pipeline's volume it still picks better loans: 11.5% vs 12.2% defaults (20 of 20 draws), 16% more profit. At its own volume, with the same review budget for both, the two are about equal ([details](docs/EVALUATION.md#does-it-choose-better-loans-or-just-approve-fewer)) |
| Learning changes a later decision | A real month-17 loan: with its starting trust TrustChain believes a stale credit bureau and approves; with learned trust it believes the applicant's honest form and rejects. The loan was not repaid ([live, Fraud lab](https://trustchain-nv05.onrender.com/#fool)) |
| Human reviewer fooled half the time | Defaults among approved stay at 8.4% (typical pipeline 13.0%), profit almost unchanged ([details](docs/EVALUATION.md#what-if-the-human-reviewer-is-sometimes-fooled)) |
| The 12% approval promise, 20 sealed draws | Kept over all 18 months in 20 of 20 draws (typical pipeline: 11 of 20); after the downturn in 19 of 20 (typical: 0 of 20) |
| Audit of 1,013 bad loans | When wrong evidence caused the loan, found it in 193 of 194; never blamed a document that held no planted lie |
| Fairness | Gaps between age and marital-status groups smaller on 5 of 6 measures; marital status is not a model input |
| Grey zone sent to a person instead of rejected | Tested as an option on the 20 sealed draws. Sending the whole uncertain band to reviewers quadruples reviews (61 to 267 per 1,000 applicants) and lowers profit in 20 of 20 draws; a narrow band up to the 20% break-even adds 1.5 points of approvals with no clear change in profit. So the engine keeps sending a case to a person only when the review is worth its cost ([details](docs/EVALUATION.md#grey-zone-send-the-uncertain-band-to-a-person)) |
| Speed | 414 decisions per second per CPU core; about 4 s per application for the LLM reading (in parallel) |

Full tables, ablations, stress tests and how each number is produced: [docs/EVALUATION.md](docs/EVALUATION.md).

## See it in two minutes

Open the [live app](https://trustchain-nv05.onrender.com) and press **Take the tour**. Eleven steps walk through a
forged application, a hidden instruction to the AI, a decision changed by what it learned, the sealed test and the
tamper-evident ledger.
<sub>Tip: the first page load wakes the server; after that every step runs in seconds.</sub>

<p align="center"><img src="docs/screenshots/tour.gif" width="860" alt="The guided tour: a forged application is rejected, the evidence is shown, the fraud lab, the sealed test and the ledger"></p>

<table>
<tr>
<td width="50%"><img src="docs/screenshots/evidence-graph.png" alt="Evidence graph"><br><b>Evidence graph.</b> Which document said what, which figures agree and which were overruled.</td>
<td width="50%"><img src="docs/screenshots/documents.png" alt="Documents with highlighted evidence"><br><b>Every figure has a source line.</b> The lines the AI used, and the figure that conflicts.</td>
</tr>
<tr>
<td><img src="docs/screenshots/fraud-lab.png" alt="Fraud lab"><br><b>Fraud lab.</b> Try a fraudster's trick on a real loan and watch each step, against a typical pipeline.</td>
<td><img src="docs/screenshots/decision-letter.png" alt="Decision letter"><br><b>Decision letter.</b> Reasons and what would change the answer for the applicant; the full audit record for the lender.</td>
</tr>
<tr>
<td><img src="docs/screenshots/sealed-test.png" alt="Sealed test results"><br><b>Sealed test.</b> Code frozen, run once on 20 draws it never saw, with significance tests.</td>
<td><img src="docs/screenshots/ledger-tamper.png" alt="Ledger tamper test"><br><b>Tamper test.</b> Change one old decision and the chain breaks at exactly that entry.</td>
</tr>
<tr>
<td><img src="docs/screenshots/auditor.png" alt="Ask the auditor"><br><b>Ask the auditor.</b> An agent that answers from the records, showing every tool it called.</td>
<td align="center"><img src="docs/screenshots/phone.png" width="220" alt="Phone layout"><br><b>Works on a phone.</b></td>
</tr>
</table>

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

How each part maps to the challenge, the production architecture and the API: [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).
How the LLM reader, the injection guard and the copilot work and were measured: [docs/GENAI.md](docs/GENAI.md).

## For banks and developers: plug it in

Everything the dashboard does is also a REST API, so a lender can call TrustChain from its own loan system instead of
using the web page.

**Interactive API docs:** [Swagger UI](https://trustchain-nv05.onrender.com/docs) &nbsp;·&nbsp;
[ReDoc](https://trustchain-nv05.onrender.com/redoc) &nbsp;·&nbsp;
[OpenAPI spec](https://trustchain-nv05.onrender.com/openapi.json). Every endpoint can be tried from the browser.

| A lender wants to… | Endpoint |
|---|---|
| Check a new application: documents in, decision and evidence out | `POST /api/check` |
| Read the machine-readable trace of any decision | `GET /api/decisions/{id}` |
| See what would change a decision | `POST /api/whatif/{applicant_id}` |
| Report what really happened months later, so the engine learns | `POST /api/outcome/{id}` |
| Verify that no decision record was changed | `GET /api/ledger/verify` |
| Export the full audit ledger | `GET /api/ledger/export` |
| Ask the audit agent a question about the records | `POST /api/copilot` |

Try it from any terminal. This re-checks the whole audit chain and compares it with the copy published in this
repository:

```sh
curl https://trustchain-nv05.onrender.com/api/ledger/verify
```

How the API fits a bank's production setup: [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md#api).

## Built for Indian lending

TrustChain's design maps directly onto what Indian regulation asks of AI-assisted lending; a lender's own compliance
review would be the next step before production:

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
In the sealed test, defaults among approved loans fall from 12.2% to 8.3%, with 12% more profit, and planted false evidence is caught 70% of the time instead of 46%.

**Per 1,000 applicants:** the typical pipeline approves **508** and **62** are not repaid; TrustChain approves **375** and **31** are not repaid. Approving 133 more brings 31 more bad loans: 24% of the extra lending, above the 20% point where lending stops paying, so on balance it loses money. The cost is access: on balance about 102 more applicants who would have repaid are turned away. A rejected applicant is told why and what would change the answer, and every decision can be traced, questioned and verified afterwards.
<!-- IMPACT:END -->

## Run it

Python 3.12. The recorded evaluation results are in the repository, so the app starts at once.

```sh
pip install -r requirements.txt
uvicorn trustchain.api:app --port 8765          # open http://localhost:8765
```

Set `GROQ_API_KEY` first to have the LLM read new documents live; without it the app replays recorded AI runs and
reads new documents with the rule-based parser. Or with Docker: `docker build -t trustchain . && docker run -p 7860:7860 trustchain`.

| To reproduce | Command | Time |
|---|---|---|
| All tests (116) | `python -m unittest discover -s tests -t .` | seconds |
| 18-month replay | `python scripts/run_eval.py` | about 1 min |
| Development seeds | `python scripts/run_seeds.py 5` | about 6 min |
| Sealed test | `python scripts/run_sealed.py --force` | about 25 min |
| Promise and audit checks on the sealed draws | `python scripts/run_audit_checks.py` | about 22 min |
| Same approval rate comparison | `python scripts/run_same_approval.py` | about 6 min |
| Reviewer who is sometimes fooled | `python scripts/run_reviewer_errors.py` | about 5 min |
| The learning case in the Fraud lab | `python scripts/build_learning_demo.py` | about 1 min |
| Smallest set of corrections for "several errors together" | `python scripts/run_combined_errors.py` | about 3 min |
| Grey zone sent to a person instead of rejected | `python scripts/run_grey_zone.py` | about 5 min |
| Second real dataset | `python scripts/run_external.py 5` | about 12 min |
| Stress tests, fairness | `python scripts/run_stress.py 3`, `python scripts/run_fairness.py` | about 10 min |
| LLM evaluations (need `GROQ_API_KEY`; replay offline once recorded) | `python scripts/eval_reader.py 20`, `scripts/eval_injection.py`, `scripts/eval_copilot.py` | minutes |

Amounts use the units of the public loan dataset (a typical monthly income is about 120), not rupees.

## What is built, and where it stops

Every claim, the evidence behind it, and its limit. **Built** = implemented and measured; **partial** = works with a
stated gap; **not built** = do not assume it.

| # | Claim | Status | Evidence | Limit |
|---|---|---|---|---|
| 1 | Approves fewer loans that go bad than a typical pipeline | built | [`results/sealed.json`](results/sealed.json) (20 unseen draws), [`results/same_approval.json`](results/same_approval.json) | Measured on simulated documents around real loans. Most of the gap comes from approving fewer (37.5% vs 50.8%). At the typical pipeline's volume TrustChain still has fewer defaults (11.5% vs 12.2%, 20 of 20 draws); at TrustChain's volume with the same review budget the two are about equal (31.1 vs 32.5 defaults per 1,000 applicants, not statistically clear) |
| 2 | Catches more planted false evidence | built | `results/sealed.json`, `results/faults.json` | The planted faults are the kinds we designed for |
| 3 | The win is not from tuning on the test draws | built | `scripts/run_sealed.py`; test `Sealed` fails if the frozen code changes | The 20 draws reuse the same 4,454 loans in new splits |
| 4 | Holds on a second real dataset | partial | `results/external_lendingclub.json` | Weaker risk model there (AUC about 0.65); at the 12% promise it approves only about 2%, and calibration is not better |
| 5 | Keeps its 12% approval promise | built | [`results/audit_checks.json`](results/audit_checks.json): within 12% over 18 months in 20 of 20 sealed draws (typical pipeline 11 of 20), and after the downturn in 19 of 20 (typical 0 of 20); `trustchain/riskcontrol.py`, tests `Guarantee` | A 90%-confidence promise, not a certainty: one draw reached 13.3% after the downturn, and single months can go over (2.9 of 18) |
| 6 | LLM reader reads unfamiliar document layouts | built | `results/reader_eval.json` (held-out layouts) | 40 applications; layouts written by us |
| 7 | No unchecked LLM value reaches a decision | built | `trustchain/reader.py` `verify`; tests `Reader`, `LLMLayer` | A quote that is real but misleading is caught by the cross-checks, not by the verifier |
| 8 | Prompt injection cannot get a loan auto-approved | built | `results/injection_eval.json` (48 attacks); tests `GuardCoverage` | The guard is pattern-based: "stealth" attacks pass it by design and are stopped by the later layers |
| 9 | Tamper-evident record of every step, even against an insider | built | `trustchain/ledger.py`, `trustchain/anchor.py`, [`anchors/ledger_anchors.jsonl`](anchors/ledger_anchors.jsonl); tests `LedgerIntegrity`, `WebApi`; re-verify it yourself: **Verify it in your browser** on the Results page, or `python scripts/verify_ledger.py` (standard library only) | The outside copy of the latest hash lives in the public Git history; a bank would also send it daily to an independent party |
| 10 | Finds the document that caused a bad approval | built | [`results/audit_checks.json`](results/audit_checks.json): 1,013 defaults audited; when the evidence was to blame it found it in 193 of 194, and never blamed a document that held no planted lie | 31 of the 193 are reported as several errors together rather than one document; scored on planted lies |
| 11 | Learns which documents to trust from outcomes and reviews | built | alerts in the results above; test `test_learning_flips_which_source_wins` | Needs outcomes, which arrive months later |
| 12 | Tells a rejected applicant what would change the answer | built | `trustchain/recourse.py`; test `Recourse` | Each option is a real re-run of the engine, not advice on whether the borrower can afford it |
| 13 | Does not use marital status | built | `trustchain/model.py`; tests `Fairness` | Age is still a model input; gaps are measured, not removed |
| 14 | Answers audit questions from the ledger | built | `results/copilot_eval.json` (10 questions) | Small question set |
| 15 | Safe to put on a public link | built | per-visitor sessions, rate limits, size limits, security headers, a queue for heavy requests; [`results/live_burst.json`](results/live_burst.json): on the free 512 MB server, 100 visitors opening the site at once (300 requests) all answered within 9.3 s, and 30 full checks at once all answered with the right decisions and a valid ledger; tests `WebApi`, `Sessions` | Runs on one small server without logins today, since visitors' documents are not stored; bank scale is in [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md#scaling-to-production) |

**Not built:** real bank documents (the documents are simulated from real loans; real PDFs can be uploaded in the app
but were not part of the evaluation), a shared session store for several servers, and user
accounts.

### Further limitations

* The human reviewer is simulated as someone who sees the true values and applies the same break-even rule. The
  result barely changes when half the reviews go wrong ([measured](docs/EVALUATION.md#what-if-the-human-reviewer-is-sometimes-fooled)),
  but no real reviewer was involved.
* The risk-control module also computes a rejection boundary (a cap on good applicants turned away). The frozen
  engine does not use it: below the approval line it approves, above it rejects, and it refers a case to a person only
  when a policy rule, a security flag or the value of a review calls for it. Routing the band between the two
  boundaries to people was tested separately on the sealed draws: it quadruples reviews and lowers profit in 20 of
  20 draws, so the sealed engine keeps its rule
  ([details](docs/EVALUATION.md#grey-zone-send-the-uncertain-band-to-a-person)).
* When no single corrected document flips a bad approval, the live audit reports "several errors together" (31 of
  194 cases). A separate analysis finds the smallest set of corrections for each: all 31 flip with two or three, and
  in 27 of them the errors are ordinary small inaccuracies rather than planted lies
  ([details](docs/EVALUATION.md#sealed-draws-does-the-promise-hold-and-does-the-audit-blame-the-right-thing)). The
  live **Months later: report what happened** audit runs the same search over the figures the user marks, and names
  the smallest set that changes the decision.
* The outside copy of the ledger hash lives in the public Git history. Anyone who cloned the repository earlier, or
  received the hash another way, can detect a later rewrite; a lender would also send it to an independent party.
* Label-shift estimation assumes a downturn changes how many risky applicants arrive, not what a risky applicant looks
  like. TrustChain lets unlabeled data only tighten risk; loosening needs real outcomes.

## Documentation

| Document | What is in it |
|---|---|
| [Quick start and FAQ](docs/QUICKSTART.md) | A 90-second path through the live app, how to check each claim yourself, and answers to common questions |
| [Evaluation](docs/EVALUATION.md) | Sealed test, development results and ablations, the second dataset, stress tests, fairness, method, speed |
| [The AI layer](docs/GENAI.md) | The verified LLM reader, the prompt-injection guard and its attacks, the audit copilot, with tokens, latency and cost |
| [Architecture](docs/ARCHITECTURE.md) | The challenge mapped to the code, scaling to production, the API, the project layout |
| [Credit policy](docs/credit_policy.md) | The lending policy the rules and the copilot use |

## Built with

| What | Used for |
|---|---|
| CreditScoring dataset (4,454 consumer loans, real repayment status), github.com/gastonstat/CreditScoring | Ground truth for every applicant and outcome |
| LendingClub public loan records (4,454 finished loans drawn from the 396,030-row `lending_club_loan_two.csv` extract) | Outside check on a second real dataset |
| scikit-learn (HistGradientBoosting, isotonic calibration), NumPy, pandas, SciPy | Risk model, calibration, statistics |
| Groq API: `openai/gpt-oss-20b` (document reader), `openai/gpt-oss-120b` (audit copilot) | LLM components; no fine-tuning, no GPU of our own |
| LangGraph | Agent graph for the audit copilot |
| rank_bm25 | Retrieval over the credit policy manual |
| FastAPI, Uvicorn, Pydantic | API and dashboard server |
| AI coding assistants | Development support |

Methods drawn from published work: Learn-then-Test risk control (Angelopoulos et al., 2021), label-shift estimation by
EM (Saerens, Latinne & Decaestecker, 2002), Clopper-Pearson intervals, value of information (decision theory).

All evidence documents are simulated from real loans; no real customer documents are used.
