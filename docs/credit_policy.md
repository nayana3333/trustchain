# Consumer Lending Credit Policy (TrustChain demo lender)

This policy manual is written for the TrustChain demonstration. It is the document the audit copilot retrieves
from when someone asks what a rule means or why it exists.

## 1. Purpose and scope
This policy governs automated and human decisions on unsecured consumer loans for goods (appliances, vehicles,
furniture). Every decision, automated or human, must be explainable from recorded evidence and must be written to
the tamper-evident audit ledger.

## 2. Legal age (rule P1)
Applicants must be at least 18 years old. An applicant below this age is rejected outright; no review can override it.

## 3. Ability to pay (rule P2)
The monthly instalment (loan amount divided by term in months) may not exceed the applicant's free monthly income,
defined as monthly income minus monthly expenses. Applications that fail this test are rejected, because historical
data shows roughly half of such loans default. If income or expenses cannot be established, the rule cannot be checked
and the application is referred to a reviewer.

## 4. Loan-to-value (rule P3)
The loan may not exceed the price of the goods financed. Larger requests are referred to a reviewer, who checks for
bundled charges or errors in the quoted price.

## 5. Prior default record (rule P4)
A previous default, write-off or settlement on the applicant's credit record never leads to automatic approval. Such
applications go to a human reviewer, who may approve them if the default is old and current finances are sound.

## 6. Income evidence (rule P5)
When income sources disagree, the income used must be backed by at least one source the applicant does not control,
such as the employer. The application form and the applicant's own bank statement are applicant-supplied; the credit
bureau and the employer are independent. A forged bank statement can make two applicant-supplied sources agree, which
is why agreement between them alone does not settle a dispute.

## 7. Source reliability
The engine learns, for each source and each fact, how often the source turns out to be right, and separately how often
it is right in a specific kind of disagreement (for example, a bureau reporting lower debt than the applicant's own
form). Reliability is updated only from verified ground truth: human reviews of original documents, random quality
control audits, and audits after a default. When a source becomes unreliable in a situation, an alert is raised and the
engine shifts its trust automatically.

## 8. Confidence and the approval guarantee
Automatic approval is allowed only when the expected default risk is below both the break-even risk (where expected
profit becomes negative) and a guaranteed threshold. The guaranteed threshold is chosen with a Learn-then-Test
procedure so that, with 90% confidence, the default rate among automatic approvals stays below 12%. A guarantee monitor
tightens the threshold when recent automatic approvals breach the target and relaxes it slowly afterwards.

## 9. Referral to a human reviewer
The engine refers an application to a human only when knowing the true value of a disputed or missing fact could
change the decision and the expected value of that information exceeds the cost of a review (25 units). Policy rules
P3, P4 and P5 can also require a referral. Reviewers check original documents; their findings update source reliability.

## 10. Quality-control audits
A random 5% of decisions that were not referred are audited against original documents. These audits cost the same as
a review and exist so that the engine keeps learning about its sources even when it refers few cases.

## 11. Outcomes and error attribution
Repayment outcomes become known two to four months after approval. Every outcome is written to the ledger next to the
prediction made at decision time. For every approved loan that defaults, the engine re-runs its own decision with each
possible cause corrected in turn: a wrong value from one source, a missing source, out-of-date calibration. The cause
whose correction would have changed the decision is recorded as the primary cause. If no single correction changes
the decision, the loss is recorded as an accepted, priced-in risk.

## 12. Economic downturns and label shift
When the mix of applicants changes, the engine estimates the new default rate from the applications themselves, before
any outcomes exist, and raises risk accordingly. Unlabeled data may only make the engine more cautious; becoming less
cautious requires real outcomes.

## 13. Audit ledger
The ledger is append-only. Each entry stores the SHA-256 hash of the previous entry, so changing any past decision,
outcome or reliability update breaks every later hash. Verification must be run before any audit report is issued.

## 14. Use of language models
Language models may read free-text documents and answer audit questions. A fact read by a language model is accepted
only if its quoted evidence appears verbatim in the document and its value can be reproduced from the quoted numbers.
Unverified extractions are treated as missing evidence. Language models never make the credit decision.
