# Architecture

[← Back to the README](../README.md) · [Evaluation](EVALUATION.md) · [The AI layer](GENAI.md) · [Architecture](ARCHITECTURE.md)

## The challenge, mapped to the code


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

## Scaling to production


The live app is one small container. A lender would run the same code in this shape:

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
| Throughput | 414 decisions per second per core; 18.4 full checks per second on 2 cores; the live free server (0.1 CPU) answered 100 visitors at once in 9.3 s and 30 full checks at once, none failed ([`live_burst.json`](../results/live_burst.json)) | API containers share nothing per request: add containers behind a load balancer |
| Slowest step | LLM reading, about 4 s per application, network-bound | A queue of reader workers; cache readings by document fingerprint; the rule parser and the human queue cover an LLM outage |
| Cost | About $0.0002 of LLM tokens per application | About $220 of LLM tokens per million applications |
| Visitor state | Per-visitor sessions in one process's memory | Move sessions and the review queue to Redis so any container can serve any visitor |
| Ledger | One hash-chained file; its latest hash is published in the public Git history (`anchors/`), so even a full rewrite is caught | Append-only table; publish the latest hash outside the system every day so even a full rewrite is detectable |
| Versions | Every decision records the model version and the policy rules it used | A registry of models and policy files; a new version is released only after the sealed test passes |
| Monitoring | Drift and label-shift alerts, the approval guarantee monitor, fairness gaps | The same signals on a dashboard, with alerts to the risk team |
| Personal data | Visitors' documents are never written to disk on the public server; the ledger stores a fingerprint of each application | The same, plus retention limits under India's Digital Personal Data Protection Act, 2023 |

## API


| Method | Path | What it returns |
|---|---|---|
| POST | `/api/decide` | Decide a new application from its documents (one fact per line) with the engine's learned state |
| GET | `/api/decisions`, `/api/decisions/{id}` | Replayed decisions; full trace, outcome, counterfactual audit, ledger entries |
| GET | `/api/ledger`, `/api/ledger/verify` | Audit ledger entries; chain verification plus the check against the published hash |
| POST | `/api/ledger/tamper-demo` | Edits a throwaway copy of the ledger (optionally recomputing every later hash, as an insider could) and shows which check catches it |
| GET | `/api/summary`, `/api/reliability`, `/api/scenarios` | Evaluation results, learned reliability, demo cases |
| GET, POST | `/api/check/form`, `/api/check/samples`, `/api/check`, `/api/pdf-text` | Check a new application from typed or uploaded documents |
| POST | `/api/outcome/{id}` | Report the real outcome of a checked application: attribution, learning, re-check |
| GET | `/api/fool/tricks`, `/api/fool/{trick}` | The attack demo: documents, typical-pipeline decision, full TrustChain trace, real outcome |
| GET, POST | `/api/review/queue`, `/api/review/{id}`, `/api/review/reset` | Human review queue; a review updates source reliability and appends to the ledger |
| POST | `/api/copilot` | Ask the audit copilot (LangGraph agent with tools) |
| GET | `/api/reader/eval`, `/api/injection/eval`, `/api/copilot/examples` | LLM evaluation results and recorded runs |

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
trustchain/anchor.py       outside copies of the ledger's latest hash; catches a full rewrite of the chain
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
anchors/                 published ledger hashes (the outside copy)
results/                 committed evaluation outputs (traces, ledger, learned state)
```
