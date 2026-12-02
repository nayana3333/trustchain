"""Real loans plus simulated evidence sources.

Ground truth comes from the public CreditScoring dataset (4,454 consumer loans with
the real repayment status). Each replayed applicant is shown to the engine only
through four evidence sources. Sources add realistic noise, and a known share of
applicants carry injected faults (an inflated income, hidden debt, a forged bank
statement, a stale bureau record, a missing employer reply). Because every fault
is labelled, error attribution can be scored against ground truth.
"""

from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data" / "CreditScoring.csv"

HOME = {1: "rent", 2: "owner", 3: "private", 4: "ignore", 5: "parents", 6: "other", 0: "unknown"}
MARITAL = {1: "single", 2: "married", 3: "widow", 4: "separated", 5: "divorced", 0: "unknown"}
JOB = {1: "fixed", 2: "part-time", 3: "freelance", 4: "other", 0: "unknown"}
RECORDS = {1: "no", 2: "yes"}

FAULT_TYPES = {
    "inflated_income": "Applicant overstated income on the form",
    "hidden_debt": "Applicant left existing debt off the form",
    "forged_statement": "Applicant inflated income on both the form and the bank statement",
    "stale_bureau": "Credit bureau returned an out-of-date record",
    "employer_silent": "Employer did not answer the verification request",
    "hidden_record": "Applicant denied a previous default on the form",
    "outdated_bureau_debt": "Bureau still shows a loan the applicant has already repaid (error against the applicant)",
    "understated_salary": "Employer quoted base salary only, without regular allowances (error against the applicant)",
}


def load_loans():
    """Return the cleaned real loans with true values and the real outcome."""
    raw = pd.read_csv(DATA)
    raw = raw[raw.Status.isin([1, 2])].reset_index(drop=True)
    for col in ["Income", "Assets", "Debt"]:
        raw.loc[raw[col] >= 99999999, col] = np.nan
    loans = pd.DataFrame({
        "loan_id": [f"L{i:05d}" for i in range(len(raw))],
        "income": raw.Income, "expenses": raw.Expenses.astype(float), "debt": raw.Debt,
        "assets": raw.Assets, "seniority": raw.Seniority.astype(float),
        "job": raw.Job.map(JOB), "records": raw.Records.map(RECORDS), "home": raw.Home.map(HOME),
        "marital": raw.Marital.map(MARITAL), "age": raw.Age.astype(float), "amount": raw.Amount.astype(float),
        "price": raw.Price.astype(float), "time": raw.Time.astype(float),
        "default": (raw.Status == 2).astype(int),
    })
    return loans


@dataclass
class Applicant:
    """One application as the engine sees it, plus hidden ground truth."""
    applicant_id: str
    month: int
    sources: dict                     # source -> {field: value} (missing fields are absent)
    documents: dict                   # source -> text or JSON rendering with line provenance
    truth: dict = field(repr=False)   # true field values (hidden from the engine)
    outcome: int = field(repr=False)  # 1 = defaulted (hidden until it matures)
    faults: list = field(default_factory=list, repr=False)  # [{type, source, field}]

    def public(self):
        return {"applicant_id": self.applicant_id, "month": self.month, "sources": self.sources,
                "documents": self.documents}


def _round(x, step):
    return float(np.round(x / step) * step)


def make_sources(truth, rng, *, bureau_stale_rate=0.03, fault_rates=None):
    """Create the four evidence sources for one applicant and the list of injected faults."""
    rates = {"inflated_income": 0.12, "hidden_debt": 0.10, "forged_statement": 0.05, "employer_silent": 0.15,
             "hidden_record": 0.35, "outdated_bureau_debt": 0.08, "understated_salary": 0.10}
    rates.update(fault_rates or {})
    faults = []
    t = truth
    income = t["income"]
    has_income = not pd.isna(income)
    form = {k: t[k] for k in ["expenses", "seniority", "job", "home", "marital", "age", "amount", "price", "time",
                               "records"]}
    if has_income:
        form["income"] = _round(income * rng.uniform(0.97, 1.03), 1)
    if not pd.isna(t["assets"]):
        form["assets"] = _round(t["assets"], 50)
    if not pd.isna(t["debt"]):
        form["debt"] = float(t["debt"])
    bank = {"expenses": _round(t["expenses"] * rng.uniform(0.94, 1.06), 1)}
    if has_income:
        bank["income"] = _round(income * rng.uniform(0.96, 1.04), 1)
    bureau = {"records": t["records"]}
    if not pd.isna(t["debt"]):
        bureau["debt"] = float(t["debt"])
    employer = {"seniority": t["seniority"], "job": t["job"]}
    if has_income and t["job"] in {"fixed", "part-time"}:
        employer["income"] = _round(income * rng.uniform(0.95, 1.05), 5)

    if has_income and rng.random() < rates["forged_statement"]:
        k = rng.uniform(1.4, 1.9)
        form["income"] = _round(income * k, 1)
        bank["income"] = _round(income * k * rng.uniform(0.98, 1.02), 1)
        faults += [{"type": "forged_statement", "source": "bank_statement", "field": "income"},
                   {"type": "forged_statement", "source": "application_form", "field": "income"}]
    elif has_income and rng.random() < rates["inflated_income"]:
        form["income"] = _round(income * rng.uniform(1.35, 1.9), 1)
        faults.append({"type": "inflated_income", "source": "application_form", "field": "income"})
    if not pd.isna(t["debt"]) and t["debt"] > 0 and rng.random() < rates["hidden_debt"]:
        form["debt"] = 0.0
        faults.append({"type": "hidden_debt", "source": "application_form", "field": "debt"})
    if "debt" in bureau and rng.random() < rates["outdated_bureau_debt"]:
        bureau["debt"] = _round(bureau["debt"] + rng.uniform(0.3, 1.0) * t["amount"] + 300, 50)
        faults.append({"type": "outdated_bureau_debt", "source": "credit_bureau", "field": "debt"})
    if "income" in employer and rng.random() < rates["understated_salary"]:
        employer["income"] = _round(income * rng.uniform(0.55, 0.75), 5)
        faults.append({"type": "understated_salary", "source": "employer", "field": "income"})
    if t["records"] == "yes" and rng.random() < rates["hidden_record"]:
        form["records"] = "no"
        faults.append({"type": "hidden_record", "source": "application_form", "field": "records"})
    if rng.random() < bureau_stale_rate:
        changed = False
        if "debt" in bureau and bureau["debt"] > 0:
            bureau["debt"] = 0.0
            faults.append({"type": "stale_bureau", "source": "credit_bureau", "field": "debt"})
            changed = True
        if bureau["records"] == "yes":
            bureau["records"] = "no"
            faults.append({"type": "stale_bureau", "source": "credit_bureau", "field": "records"})
            changed = True
        if not changed:  # a stale record that happens to change nothing is still logged as clean
            pass
    if rng.random() < rates["employer_silent"]:
        employer = {}
        faults.append({"type": "employer_silent", "source": "employer", "field": "*"})
    sources = {"application_form": form, "bank_statement": bank, "credit_bureau": bureau}
    if employer:
        sources["employer"] = employer
    return sources, faults


def render_documents(applicant_id, sources):
    """Render each source as the document an operator would see, one fact per line."""
    docs = {}
    f = sources["application_form"]
    lines = [f"LOAN APPLICATION FORM  {applicant_id}"]
    for key, label in [("amount", "Amount requested"), ("time", "Term in months"), ("price", "Price of goods"),
                       ("income", "Monthly income"), ("expenses", "Monthly expenses"), ("debt", "Existing debt"),
                       ("assets", "Assets"), ("job", "Job type"), ("seniority", "Years with employer"),
                       ("home", "Home"), ("marital", "Marital status"), ("age", "Age"),
                       ("records", "Previous loan default")]:
        lines.append(f"{label}: {_fmt(f.get(key))}")
    docs["application_form"] = lines
    b = sources["bank_statement"]
    docs["bank_statement"] = [f"BANK STATEMENT  account holder {applicant_id}", "Period: last 3 months",
                              f"Average monthly credits (salary): {_fmt(b.get('income'))}",
                              f"Average monthly debits: {_fmt(b.get('expenses'))}"]
    c = sources["credit_bureau"]
    docs["credit_bureau"] = [f"CREDIT BUREAU REPORT  {applicant_id}", f"Outstanding debt: {_fmt(c.get('debt'))}",
                             f"Previous default on record: {_fmt(c.get('records'))}"]
    if "employer" in sources:
        e = sources["employer"]
        docs["employer"] = ["EMPLOYER VERIFICATION LETTER", f"Employment type: {_fmt(e.get('job'))}",
                            f"Years employed: {_fmt(e.get('seniority'))}",
                            f"Monthly salary: {_fmt(e.get('income'))}"]
    else:
        docs["employer"] = ["EMPLOYER VERIFICATION LETTER", "No reply received within 5 working days."]
    return docs


def _fmt(v):
    if v is None or (isinstance(v, float) and np.isnan(v)):
        return "not provided"
    if isinstance(v, float) and v.is_integer():
        return f"{int(v):,}"
    return f"{v:,}" if isinstance(v, (int, float)) else str(v)


@dataclass
class Scenario:
    """An 18-month replay with two real-world shocks."""
    months: int = 18
    per_month: int = 140
    bureau_stale_from: int = 6       # the bureau feed starts returning stale records
    bureau_stale_rate: float = 0.45
    shock_from: int = 9              # economic downturn: more risky applicants arrive
    base_bad_share: float = 0.22
    shock_bad_share: float = 0.40
    seed: int = 7
    fault_rates: dict = None         # override the document fault rates (stress tests)


def split_loans(loans, seed=7):
    """Historical (audited) loans for training and calibration, and a disjoint replay pool."""
    rng = np.random.default_rng(seed)
    idx = rng.permutation(len(loans))
    train = loans.iloc[idx[:1600]].reset_index(drop=True)
    calib = loans.iloc[idx[1600:2200]].reset_index(drop=True)
    pool = loans.iloc[idx[2200:]].reset_index(drop=True)
    return train, calib, pool


def replay(pool, scenario=Scenario()):
    """Yield applicants month by month. Loans are drawn from the held-out pool."""
    rng = np.random.default_rng(scenario.seed)
    good = pool[pool["default"] == 0]
    bad = pool[pool["default"] == 1]
    out = []
    n = 0
    for month in range(1, scenario.months + 1):
        share = scenario.shock_bad_share if month >= scenario.shock_from else scenario.base_bad_share
        n_bad = rng.binomial(scenario.per_month, share)
        rows = pd.concat([bad.sample(n_bad, replace=True, random_state=int(rng.integers(1 << 30))),
                          good.sample(scenario.per_month - n_bad, replace=True,
                                      random_state=int(rng.integers(1 << 30)))])
        rows = rows.sample(frac=1, random_state=int(rng.integers(1 << 30)))
        stale = scenario.bureau_stale_rate if month >= scenario.bureau_stale_from else 0.03
        for _, row in rows.iterrows():
            n += 1
            truth = row.to_dict()
            sources, faults = make_sources(truth, rng, bureau_stale_rate=stale, fault_rates=scenario.fault_rates)
            aid = f"A{n:05d}"
            out.append(Applicant(aid, month, sources, render_documents(aid, sources),
                                 {k: v for k, v in truth.items() if k not in {"default", "loan_id"}},
                                 int(row["default"]), faults))
    return out
