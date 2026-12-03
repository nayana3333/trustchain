# The AI layer

[← Back to the README](../README.md) · [Evaluation](EVALUATION.md) · [The AI layer](GENAI.md) · [Architecture](ARCHITECTURE.md)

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
