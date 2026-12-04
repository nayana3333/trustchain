# For judges: a 90-second path and short answers

## The 90-second path through the live app

Open the [live app](https://trustchain-nv05.onrender.com). The first page load wakes the server; after that every step
runs in seconds. Or press **Take the tour** for the same path in 11 guided steps.

1. **Watch it catch a forged bank statement** (first screen). The form and an edited bank statement both say a salary
   of about 170; the employer says 95. A typical pipeline approves. TrustChain rejects at a 46.4% risk. In reality this
   loan was not repaid.
2. **Evidence graph and Documents** (same page). Which document was overruled, and the exact line behind every figure.
3. **Try a what-if** (same page). Borrow 300 and prove an income of 120: the engine decides again in milliseconds and
   approves. Nothing is recorded.
4. **Fraud lab → Hide an instruction for the AI.** The guard sets the document aside and sends the case to a person.
5. **Fraud lab → Learning changes a later decision.** The same real loan, decided with the starting trust (approve)
   and with the trust learned from outcomes (reject). The loan was not repaid.
6. **Results → Verify it in your browser.** Your own browser recomputes every fingerprint in the decision ledger and
   compares the latest one with the copy published in this repository.

## Check the claims yourself

| Claim | How to check it |
|---|---|
| Every number in the README matches the result files | `python -m unittest tests.test_numbers` re-reads each headline number from `results/*.json` |
| The tested decision code is the code in this repository | test `Sealed` recomputes the SHA-256 fingerprint of the 12 frozen decision files (`26b136d9…`) |
| All behaviour described is tested | `python -m unittest discover -s tests -t .` (116 tests, also run on every push) |
| The ledger has not been edited | **Verify it in your browser** on the Results page, or `python scripts/verify_ledger.py` (standard library only) |
| Each result can be reproduced | the "To reproduce" table in the [README](../README.md#run-it) lists the script and run time for each |

## Questions you may have

**Is most of the gain just from approving fewer loans?**
Partly, and it is measured. TrustChain approves 37.5% of applicants, the typical pipeline 50.8%. Made to approve as
many as the typical pipeline, TrustChain still has fewer defaults (11.5% vs 12.2%, in 20 of 20 draws) and 16% more
profit. Its main strength is working out how many it can safely approve, catching false evidence (70% vs 46%) and
proving every decision.

**Was it tuned until it won?**
No. The decision code was frozen and fingerprinted, then run once on 20 random draws never used while building it.
The fingerprint is checked by a test on every change.

**Can the LLM make up a number?**
It must quote the exact line for every figure. Code checks that the quote is really in the document and redoes every
average and sum. On document layouts it had never seen: 98.5% of figures right, 0 wrong values accepted.

**What stops a document from instructing the AI?**
Four layers: a guard that sets aside documents addressed to the AI, the quote check, cross-checks against
independent sources, and lower weight for documents the applicant controls. Of 48 attacks, none got a loan
auto-approved; the typical pipeline approved all 48.

**Does it really learn, or only on day one?**
It learns which source to trust in which situation from outcomes and reviews. With learning switched off, planted
false evidence caught falls from 70% to 48% (development runs). In the replay it noticed a stale credit bureau by
month 11; its trust in that source, in that situation, fell from 90% to 28%.

**Why does it approve so few on the second dataset?**
LendingClub data supports a weaker risk model (AUC about 0.65). With the same 12% promise it approves only 2%, because
the data cannot support that promise. With an 18% promise it approves 17% and has fewer defaults than the typical
pipeline (20.6% vs 25.5%).

**Why not send every uncertain case to a person?**
Tested on the 20 sealed draws: sending the whole uncertain band to reviewers quadruples reviews and lowers profit in
20 of 20 draws. The engine asks a person only when the review is worth more than it costs (6.1% of applications).

**Could an insider rewrite the whole ledger?**
Editing any entry breaks the hash chain. Rewriting the whole chain is caught by the outside copy of the latest
fingerprint, published in this repository's Git history and re-checked by the browser verification.

**Is the data real?**
The 4,454 loans and their repayment outcomes are real (CreditScoring dataset, plus LendingClub as a second dataset).
The documents are generated from those real loans, so no real customer's bank statement is used.

**How fast and how costly is it?**
The engine makes 414 decisions per second per CPU core. The LLM reading takes about 4 seconds per application and costs
about $0.00022, roughly $220 per million applications.

**Is it fair?**
Marital status is not a model input. Gaps between age and marital-status groups are smaller than the typical
pipeline's on 5 of 6 measures; the gaps are measured, not removed.

**What would a lender need to run it in production?**
A pilot on real, consented documents and Indian bureau data, several servers with a shared session store, and the
latest ledger fingerprint sent daily to an independent party. See [Architecture](ARCHITECTURE.md#scaling-to-production).
