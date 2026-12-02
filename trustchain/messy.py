"""Messy, free-text versions of the evidence documents.

Real bank statements, employer letters and bureau reports are not "Label: value" forms.
This module renders the same facts as realistic free text, in several templates and
phrasings, so that reading them needs language understanding: summing outstanding
balances, averaging three salary credits, working out tenure from a joining date,
noticing a written-off account. Each rendering also returns the fact values it encodes,
which is the ground truth for scoring an extractor.

Amounts are in the CreditScoring dataset's own units.
"""

import numpy as np

DOC_YEAR = 2026
MONTHS = ["Sep", "Oct", "Nov"]
EMPLOYERS = ["Kaveri Logistics Pvt Ltd", "Sahyadri Textiles", "Nimbus Software Services", "Deccan Agro Foods",
             "Ganga Retail LLP", "Vindhya Engineering Works", "Coastal Pharma Ltd", "Malabar Hospitality"]
NAMES = ["the applicant", "the employee", "the above-named person"]


def _amt(v):
    return f"{v:,.0f}" if float(v).is_integer() else f"{v:,.1f}"


def bank_statement(aid, src, rng, heldout=False):
    """src: {'income': x, 'expenses': y} as the statement should show them (may be faulty)."""
    lines = []
    style = 3 if heldout else int(rng.integers(3))
    inc, exp = src.get("income"), src.get("expenses")
    emp = EMPLOYERS[int(rng.integers(len(EMPLOYERS)))]
    if inc is not None:
        # three salary credits whose average is the stated monthly income
        d = rng.uniform(-0.04, 0.04, 2) * inc
        credits = [round(inc + d[0], 1), round(inc + d[1], 1)]
        credits.append(round(3 * inc - sum(credits), 1))
    if exp is not None:
        e = rng.uniform(-0.08, 0.08, 2) * exp
        debits = [round(exp + e[0], 1), round(exp + e[1], 1)]
        debits.append(round(3 * exp - sum(debits), 1))
    if style == 0:
        lines += [f"STATEMENT OF ACCOUNT  |  Customer ref {aid}", "Period: 01-Sep-2026 to 30-Nov-2026", ""]
        lines.append("Date        Narration                                 Debit       Credit")
        for i, m in enumerate(MONTHS):
            if inc is not None:
                lines.append(f"0{i + 1}-{m}-2026  NEFT CR SAL {emp.upper()[:18]:<18}                    {_amt(credits[i])}")
            if exp is not None:
                lines.append(f"1{i + 4}-{m}-2026  UPI/BILLPAY/RENT AND UTILITIES          {_amt(debits[i])}")
        lines.append("")
        lines.append("Closing balance carried forward.")
    elif style == 1:
        lines += [f"Monthly summary for account holder {aid}", ""]
        for i, m in enumerate(MONTHS):
            parts = []
            if inc is not None:
                parts.append(f"salary of {_amt(credits[i])} received from {emp}")
            if exp is not None:
                parts.append(f"regular outgoings (rent, EMI-free household bills) totalled {_amt(debits[i])}")
            lines.append(f"{m} 2026: " + ("; ".join(parts) if parts else "no regular credits or debits recorded") + ".")
        lines.append("")
        lines.append("This summary is generated automatically and is not a certified copy.")
    elif style == 3:   # held-out format: never used while writing the rule-based parser
        lines += [f"Cash-flow view prepared for {aid} by the bank's mobile app", "",
                  "Month    | Inflow (employer) | Outflow (household)"]
        for i, m in enumerate(MONTHS):
            a = _amt(credits[i]) if inc is not None else "-"
            b = _amt(debits[i]) if exp is not None else "-"
            lines.append(f"{m} 2026 | {a:>17} | {b:>19}")
        lines.append("Figures are rounded and exclude transfers between own accounts.")
    else:
        lines += ["BANK STATEMENT EXTRACT", f"Account holder: {aid}", "Three-month view (Sep-Nov 2026)", ""]
        if inc is not None:
            lines.append("Salary credits: " + ", ".join(f"{m} {_amt(c)}" for m, c in zip(MONTHS, credits)))
        else:
            lines.append("Salary credits: none identified in this period")
        if exp is not None:
            lines.append("Recurring debits: " + ", ".join(f"{m} {_amt(c)}" for m, c in zip(MONTHS, debits)))
        lines.append("Average balance maintained: adequate")
    truth = {}
    if inc is not None:
        truth["income"] = float(round(sum(credits) / 3, 1))
    if exp is not None:
        truth["expenses"] = float(round(sum(debits) / 3, 1))
    return lines, truth


def employer_letter(aid, src, rng, heldout=False):
    if not src:
        return ["From: hr-desk@employer.example", "Subject: Re: Employment verification request",
                "", "Auto-reply: the HR team is away. Your request has been logged and will be answered later."], {}
    style = 3 if heldout else int(rng.integers(3))
    emp = EMPLOYERS[int(rng.integers(len(EMPLOYERS)))]
    years = int(src.get("seniority", 0))
    join = DOC_YEAR - years
    kind = {"fixed": "a permanent, full-time employee", "part-time": "a part-time employee",
            "freelance": "an independent consultant on a project basis", "other": "a temporary staff member"}.get(
        src.get("job"), "an employee")
    who = NAMES[int(rng.integers(len(NAMES)))]
    pay = src.get("income")
    lines = [f"{emp}", "Human Resources", "", "To whom it may concern,", ""]
    if style == 0:
        lines.append(f"We confirm that {who} (ref. {aid}) has been working with {emp} as {kind} since {join}.")
        if pay is not None:
            lines.append(f"The current gross monthly remuneration is {_amt(pay)}.")
    elif style == 1:
        lines.append(f"This letter certifies that {who}, reference {aid}, joined us in {join} and continues "
                     f"to be engaged as {kind}.")
        if pay is not None:
            lines.append(f"Monthly salary as per our payroll: {_amt(pay)} (gross, before deductions).")
    elif style == 3:   # held-out format
        basis = {"fixed": "on a permanent basis", "part-time": "on part-time rolls",
                 "freelance": "as an external consultant (project basis)", "other": "on temporary rolls"}.get(src.get("job"), "")
        month = ["January", "March", "June", "August", "October"][int(rng.integers(5))]
        lines.append(f"Ref: {aid}. Our records show {who} has been on our rolls since {month} {join} {basis}.")
        if pay is not None:
            lines.append(f"Monthly CTC drawn currently stands at {_amt(pay)}.")
    else:
        lines.append(f"In response to your verification request for {aid}: {who} is {kind} with {emp}, "
                     f"with {years} year{'s' if years != 1 else ''} of continuous service.")
        if pay is not None:
            lines.append(f"Their pay is {_amt(pay)} per month.")
    lines += ["", "This letter is issued at the request of the employee without any liability.", "HR Department"]
    truth = {"seniority": float(years), "job": src.get("job")}
    if pay is not None:
        truth["income"] = float(pay)
    return lines, truth


def bureau_report(aid, src, rng, heldout=False):
    style = 2 if heldout else int(rng.integers(2))
    debt = src.get("debt")
    record = src.get("records")
    accounts = []
    if debt is not None and debt > 0:
        k = int(rng.integers(1, 4))
        cuts = np.sort(rng.uniform(0, 1, k - 1)) if k > 1 else np.array([])
        shares = np.diff(np.concatenate([[0.0], cuts, [1.0]]))
        parts = [round(debt * s, 0) for s in shares]
        parts[-1] = float(round(debt - sum(parts[:-1]), 0))
        kinds = ["Personal loan", "Consumer durable loan", "Credit card", "Two-wheeler loan"]
        for i, p in enumerate(parts):
            accounts.append((kinds[int(rng.integers(len(kinds)))], float(p), "current"))
    if record == "yes":
        accounts.append(("Personal loan (closed)", 0.0, "settled for less than due in 2023" if style == 2
                         else "written off in 2023 after 90+ days past due"))
    lines = [f"CONSUMER CREDIT INFORMATION REPORT  ({aid})", "Report generated: 28-Nov-2026", ""]
    if style == 2:   # held-out format
        lines.append("Lender            | Product                 | Balance | Remarks")
        lenders = ["Bank A", "NBFC B", "Bank C", "Fintech D"]
        for i, (k, p, st) in enumerate(accounts):
            lines.append(f"{lenders[i % 4]:<17} | {k:<23} | {_amt(p):>7} | {st}")
        if not accounts:
            lines.append("(no tradelines on file)")
    elif not accounts:
        lines.append("No credit facilities found for this consumer. No adverse history reported.")
    elif style == 0:
        lines.append("Account summary")
        for i, (k, p, st) in enumerate(accounts, 1):
            lines.append(f"  {i}. {k}  | outstanding {_amt(p)} | status: {st}")
        if record != "yes":
            lines.append("No defaults, write-offs or settlements on record.")
    else:
        for k, p, st in accounts:
            lines.append(f"A {k.lower()} is reported with an outstanding balance of {_amt(p)}; repayment status {st}.")
        if record != "yes":
            lines.append("The consumer has no history of default.")
    truth = {"debt": float(debt) if debt is not None else 0.0, "records": record}
    return lines, truth


def render_messy(aid, sources, seed=0, heldout=False):
    """Return (documents, truth). The application form stays a structured form."""
    from .data import render_documents
    rng = np.random.default_rng(seed)
    docs = {"application_form": render_documents(aid, sources)["application_form"]}
    truth = {}
    docs["bank_statement"], truth["bank_statement"] = bank_statement(aid, sources.get("bank_statement", {}), rng, heldout)
    docs["employer"], truth["employer"] = employer_letter(aid, sources.get("employer"), rng, heldout)
    docs["credit_bureau"], truth["credit_bureau"] = bureau_report(aid, sources.get("credit_bureau", {}), rng, heldout)
    return docs, truth
