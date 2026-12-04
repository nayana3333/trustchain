# Evaluation

[← Back to the README](../README.md) · [Evaluation](EVALUATION.md) · [The AI layer](GENAI.md) · [Architecture](ARCHITECTURE.md)

Everything here is reproducible from the repository. Loans and outcomes are real; the documents around them and the
lies in them are simulated and labelled (see [What is real and what is simulated](#what-is-real-and-what-is-simulated-and-stress-tests)).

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

## Sealed draws: does the promise hold, and does the audit blame the right thing?

<!-- AUDIT:START -->
Two more questions on the same 20 sealed draws, with the same frozen engine (fingerprint `26b136d99888830e…`). Reproduce with `python scripts/run_audit_checks.py`.

**Does the 12% approval promise hold?** Default rate among loans approved automatically:

| Period | Typical pipeline: draws within 12% | TrustChain: draws within 12% | TrustChain mean | TrustChain worst draw |
|---|---:|---:|---:|---:|
| All 18 months | 11 of 20 | **20 of 20** | 7.5% | 9.2% |
| Before the downturn | 20 of 20 | **20 of 20** | 5.6% | 7.8% |
| After the downturn | 0 of 20 | **19 of 20** | 9.6% | 13.3% |

**Does the audit blame the right thing?** Every approved loan that defaulted was audited by deciding it again with the true facts. If that would have rejected it, the evidence was to blame.

| Audited defaults | Evidence to blame | Named the exact document | Several errors together | Missed | Blamed a document with no planted lie |
|---:|---:|---:|---:|---:|---:|
| 1,013 | 194 | 162 | 31 | 1 | 0 |

When the evidence was to blame, the audit found it 99% of the time (84% with the exact document, the rest as several errors that only together flip the decision). When it named a document, that document held a planted lie 100% of the time. The other 819 defaults were risk the engine accepted knowingly or calibration drift, and were reported as such.

**The "several errors together" cases, taken apart** (`python scripts/run_combined_errors.py`). For each of the 31, every combination of corrections was tried, smallest first, with the decision-time state. All 31 flip with a small set: 30 with a pair of corrections, 1 with three. Only 4 of those sets include a planted lie; in the rest, two small, ordinary inaccuracies (within the usual tolerance, not lies) on a loan close to the approval line together tipped the decision. The audit reports these as accepted inaccuracy, not as fraud.
<!-- AUDIT:END -->

## Does it choose better loans, or just approve fewer?

<!-- SAME:START -->
In the sealed test the typical pipeline approves 50.8% of applicants and TrustChain 37.5%. So part of the gap in defaults could simply be approving fewer. To separate the two, both systems were made to approve the same number of applicants on the same 20 sealed draws (`python scripts/run_same_approval.py`).

| Both approve the same number | Approval rate | Defaults: typical | Defaults: TrustChain | TrustChain better | Profit: typical | Profit: TrustChain | TrustChain better |
|---|---:|---:|---:|---:|---:|---:|---:|
| As many as the typical pipeline approves; TrustChain takes its lowest-risk applicants | 50.8% | 12.2% | **11.5%** | 20 of 20 | 53,773 | **62,366** | 19 of 20 |
| As many as TrustChain approves; the typical pipeline's cut-off is picked with hindsight | 37.5% | 8.6% | 8.3% | 12 of 20 (p = 0.16) | **64,959** | 60,444 | 6 of 20 |


**Same approvals and the same review budget**, per 1,000 applicants (the typical pipeline sends its borderline cases to the same kind of reviewer, who sees the true values):

| Per 1,000 applicants | Approved | Defaults among them | Would-be repayers turned away | Reviews used |
|---|---:|---:|---:|---:|
| Typical pipeline, no reviews | 375 | 32.5 | 336.6 | 0 |
| Typical pipeline, same reviews as TrustChain | 375 | 32.5 | 336.5 | 61 |
| **TrustChain** | 375 | 31.1 | 335.2 | 61 |

At the same volume and review budget TrustChain had fewer defaults in 13 of 20 draws, 1.3 fewer per 1,000 applicants (95% range -2.8 to 0.1, p = 0.12): a small difference that is not statistically clear. At this volume the two systems choose almost the same loans.

**What this means.** Most of the headline gap comes from how many loans each system approves. The typical pipeline trusts the application form, so it believes about 51% of applicants are safe and ends at 12.2% defaults, over its own 12% target. TrustChain works out by itself, from checked evidence and its approval guarantee, that only about 38% can be approved within the promise. At the same approval rate its ranking is still better (first row: 20 of 20 draws). A typical pipeline told the right approval rate in hindsight reaches about the same default rate and more profit, partly because TrustChain pays for human reviews (second row). A lender does not have that hindsight; finding the safe approval rate without it is what the approval guarantee is for. The measured gains that do not depend on volume are the ones above it: lies caught, the promise kept, and every decision traceable.
<!-- SAME:END -->

## What if the human reviewer is sometimes fooled?

<!-- REVIEWER:START -->
In the main evaluation the human reviewer sees the true values. Here a share of reviews and audits goes wrong: the reviewer believes the applicant's own form, and TrustChain also learns the wrong lesson from it. Frozen engine, first 10 sealed draws (`python scripts/run_reviewer_errors.py`).

| Reviews that go wrong | Defaults among approved | Profit | Fewer defaults than typical | More profit than typical | Review cost at which profit falls to typical's |
|---:|---:|---:|---:|---:|---:|
| 0% | 8.5% | 58,928 | 10 of 10 | 8 of 10 | 68 (assumed: 25) |
| 10% | 8.5% | 57,927 | 10 of 10 | 8 of 10 | 56 (assumed: 25) |
| 25% | 8.4% | 58,531 | 10 of 10 | 8 of 10 | 55 (assumed: 25) |
| 50% | 8.4% | 57,997 | 10 of 10 | 8 of 10 | 52 (assumed: 25) |

Typical pipeline on the same draws: 13.0% defaults, profit 47,984. The result barely depends on the reviewer, even when half the reviews go wrong: only about 6% of applications are reviewed and 5% audited, and the learned trust in each source comes from many cases. Profit stays above the typical pipeline's until a review costs more than twice the assumed amount.
<!-- REVIEWER:END -->

## Grey zone: send the uncertain band to a person?

The frozen engine approves below its approval line and rejects above it; it sends a case to a person only when a
policy rule, a security flag or the value of a review calls for it. A lender might instead send every case in a
"grey zone" just above the approval line to a reviewer. This was tested as an option, outside the sealed engine
(`python scripts/run_grey_zone.py`, 20 sealed draws, frozen engine; a reject with a hard reason is never re-routed;
the reviewer decides as for every other referral and each review costs 25). The unchanged run reproduces the sealed
result exactly.

| Mean of 20 sealed draws | Engine as sealed | Grey zone up to the 20% break-even | Grey zone up to the rejection boundary |
|---|---:|---:|---:|
| Approved | 37.5% | 39.0% | 40.3% |
| Defaults among approved loans | **8.3%** | 8.5% | 8.9% |
| Reviews per 1,000 applicants | **61** | 77 | 267 |
| Profit | 60,444 | **60,879** (better in 5 of 20, not significant) | 49,287 (worse in 20 of 20, p < 0.001) |
| Months the risk promise broke (of 18) | **2.9** | 3.0 | 3.2 |
| Same approvals and reviews as the typical pipeline: defaults per 1,000 | 31.1 vs 32.5 (13 of 20, p = 0.12) | 33.2 vs 35.0 (14 of 20, p = 0.08) | 35.9 vs 35.0 (6 of 20) |

**What this means.** Sending the whole band up to the rejection boundary to people costs far more in reviews than
it recovers: profit falls in every draw. A narrow band up to the break-even risk changes little (it is empty in 13 of
the 20 draws, where the approval line already is the break-even risk). The engine's own rule, which asks a person
only when the review is worth more than it costs, is the better design, so the sealed engine keeps it.

## Development results and ablations


<!-- RESULTS:START -->
Mean ± standard deviation over 5 random seeds (each seed redraws the data splits, the applicants and the faults). These are the development seeds, including the two variants with one part switched off; the sealed test above repeats the main comparison on 20 seeds never used in development.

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

**What this means.** Against the fixed pipeline, TrustChain approves about a third fewer bad loans, breaks its risk promise in fewer months (4.2 instead of 7.6 of 18), catches far more bad evidence, and explains and audits every decision, for about the same profit. Among its own variants it is best or tied-best on every risk measure; profit differences between the variants are smaller than the seed-to-seed spread. Each TrustChain variant pays for human reviews, and the full version also pays for a random 5% audit, which is what teaches it which sources to trust.
<!-- RESULTS:END -->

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

**What this means.** The engine transfers: on loans it has never seen it still catches more planted false evidence (69% against 57%) and breaks its risk promise in far fewer months. But it gets there mostly by approving much less: with the 12% promise it can prove no group of applicants is that safe, so it approves only 2% (the typical pipeline approves 54% and loses money). Its calibration error is not better here. A lender using this data would first need a stronger risk model; TrustChain's part is to refuse to promise what the data cannot support, and to say so.

The risk model is weaker on this data (AUC about 0.65, against about 0.8 on the main dataset): there are fewer columns and the borrowers were already screened by the lender. How the columns were mapped, including the assumptions, is written at the top of `scripts/run_external.py`.
<!-- EXTERNAL:END -->

## What is real and what is simulated, and stress tests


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

## Speed


On one CPU core the engine makes **414 decisions per second** (2.22 ms each, p95
3.42 ms; 16.38 ms with the explanation of top risk factors), including the full trace
and its ledger entry. Verifying the ledger takes about 3.87 ms per 1,000 entries. The LLM reader adds about
about 4 s per application and is network-bound, so requests run in parallel; the API keeps only the ledger and per-visitor
sessions, and runs in one Docker container (`python scripts/benchmark.py`).

Under load, the full web pipeline (guard, document reading, engine, decision-change search, ledger) served
**18.4 applications per second** for 16 simultaneous users on a 2-core machine with 4 server workers, all
200 of 200 requests successful, median 503 ms (`python scripts/load_test.py`). More cores or more containers
add capacity, since requests share nothing but the ledger and the visitor sessions (see below).
