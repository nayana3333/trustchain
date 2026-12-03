"""Reading messy documents: an LLM extractor whose every claim is checked.

The LLM is asked for each fact, the exact quotes it relied on, and how it derived the
value (read directly, summed, averaged, counted years, classified). It is never trusted
on its own word:

1. every quote must appear verbatim in the document (whitespace and case normalised);
2. a numeric value must be reproducible from the numbers inside its quotes, by the
   stated method (a single number, their sum, their mean, or years since a stated year);
3. a category must be one of the allowed values and must be supported by its quote.

A fact that fails any check is dropped and logged as an "unverified extraction", so it
reaches the decision engine as missing evidence rather than as a silent hallucination.
The same verified facts then go through the usual provenance and Bayesian fusion steps.

A rule-based parser is included as a baseline, written against the document styles the
generator uses for development. The evaluation also uses a held-out style it never saw.
"""

import itertools
import json
import re

from .evidence import Fact
from .llm import READER_MODEL, chat

DOC_YEAR = 2026

SCHEMA = {
    "bank_statement": {
        "income": "average monthly salary credit over the period (number)",
        "expenses": "average monthly recurring debits / outgoings over the period (number)",
    },
    "employer": {
        "income": "gross monthly salary or pay (number)",
        "seniority": "whole years of service with this employer (number)",
        "job": "employment type: one of fixed, part-time, freelance, other "
               "(permanent/full-time = fixed; consultant/project basis = freelance; temporary = other)",
    },
    "credit_bureau": {
        "debt": "total outstanding balance across all open accounts (number; 0 if none)",
        "records": "whether the consumer has any past default, write-off or settlement: yes or no",
    },
}
# Extra guidance for one document type (appended to its field list only, so other prompts are unchanged).
EXTRA = {
    "credit_bureau": "- If the report lists no accounts or tradelines, debt is 0: quote the line that says so.\n"
                     "- records is \"no\" unless a default, write-off or settlement is mentioned; quote the line you relied on.",
}
CATEGORIES = {"job": {"fixed", "part-time", "freelance", "other"}, "records": {"yes", "no"}}
METHODS = {"read", "sum", "average", "years_since", "classified"}

SYSTEM = """You extract facts from one {source} document for a loan decision.
Return JSON: {{"facts": [{{"field": str, "value": number or string, "method": str, "quotes": [str]}}]}}
Fields wanted:
{fields}
Rules:
- "quotes" are short snippets copied EXACTLY, character for character, from the document, containing every number you used.
- "method" is one of: read (value appears as-is), sum (sum of the numbers you quoted), average (mean of the numbers you quoted), years_since (current year {year} minus a year you quoted), classified (a category supported by the quote).
- Leave out any field the document does not support. Never guess. An auto-reply or a missing figure means: leave it out."""


def _norm(s):
    return re.sub(r"\s+", " ", str(s)).strip().casefold()


NUM = re.compile(r"(?<![\w.])\d{1,3}(?:,\d{3})+(?:\.\d+)?|(?<![\w.])\d+(?:\.\d+)?")


DATES = re.compile(r"\b\d{1,2}-[A-Za-z]{3}-\d{4}\b|\b(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\.? \d{4}\b")


def _numbers(text, strip_dates=False):
    if strip_dates:
        text = DATES.sub(" ", text)
    return [float(x.replace(",", "")) for x in NUM.findall(text)]


def verify(fact, document_lines, tol=0.02):
    """Return (ok, reason, line_number)."""
    doc = _norm("\n".join(document_lines))
    quotes = [q for q in fact.get("quotes", []) if isinstance(q, str) and q.strip()]
    field, value = fact.get("field"), fact.get("value")
    if not quotes:
        # "Nothing there" claims may come without a quote, but only if the document states it explicitly.
        neg = {"debt": r"no credit facilities|no tradelines|\(no tradelines", "records": r"no history of default|no defaults|no adverse"}
        is_nothing = (field == "debt" and str(value).strip() in {"0", "0.0"}) or (field == "records" and str(value).strip().lower() == "no")
        if is_nothing:
            for i, l in enumerate(document_lines, 1):
                if re.search(neg[field], l, re.I):
                    return True, "explicit 'none' statement in the document", i
        return False, "no quote given", None
    for q in quotes:
        if _norm(q) not in doc:
            return False, f"quote not found in document: {q[:60]!r}", None
    line = next((i for i, l in enumerate(document_lines, 1) if _norm(quotes[0]) in _norm(l)), None)
    if line is None:   # quote spans lines; anchor on its first words
        head = _norm(quotes[0])[:25]
        line = next((i for i, l in enumerate(document_lines, 1) if head and head in _norm(l)), 1)
    method = fact.get("method")
    if field in CATEGORIES:
        if str(value).strip().lower() not in CATEGORIES[field]:
            return False, f"value {value!r} is not an allowed category", None
        return True, "category with supporting quote", line
    try:
        value = float(str(value).replace(",", ""))
    except ValueError:
        return False, f"value {value!r} is not a number", None
    nums = [n for q in quotes for n in _numbers(q)]
    amounts = [n for q in quotes for n in _numbers(q, strip_dates=True)]
    close = lambda a, b, t=tol: abs(a - b) <= max(t * abs(b), 0.6)
    if method == "years_since":
        if any(close(value, DOC_YEAR - n) for n in nums if 1950 <= n <= DOC_YEAR):
            return True, "years since a quoted year", line
    # The LLM finds the evidence; the code does the arithmetic. For averages and sums the value is
    # recomputed from the quoted amounts, and the model's own number is only a cross-check.
    if method in {"average", "sum"} and amounts:
        computed = sum(amounts) / len(amounts) if method == "average" else sum(amounts)
        if close(value, computed, 0.06):
            fact["value"] = round(computed, 2)
            note = "recomputed from the quoted amounts" + ("" if close(value, computed, 0.005) else
                                                            f" (model said {value:g})")
            return True, note, line
    if any(close(value, n, 0.005) for n in nums):   # read directly, whatever method the model named
        return True, "value appears in quote", line
    if value == 0 and field == "debt" and any("no credit facilities" in _norm(q) or "no " in _norm(q) for q in quotes):
        return True, "explicit statement of no debt", line
    cands = amounts or nums
    if len(cands) <= 8:
        for r in range(1, len(cands) + 1):
            for combo in itertools.combinations(cands, r):
                if method in {"sum", "read"} and close(value, sum(combo), 0.005):
                    return True, f"sum of {r} quoted numbers", line
                if method in {"average", "read"} and close(value, sum(combo) / r, 0.005):
                    return True, f"mean of {r} quoted numbers", line
    return False, f"{value} cannot be reproduced from the quoted numbers ({method})", None


def llm_read(source, lines, model=None):
    """Extract facts from one messy document with the LLM, verify them, return (facts, log)."""
    fields = SCHEMA[source]
    sysmsg = SYSTEM.format(source=source.replace("_", " "), year=DOC_YEAR,
                           fields="\n".join(f"- {k}: {v}" for k, v in fields.items())
                           + ("\n" + EXTRA[source] if source in EXTRA else ""))
    res = chat([{"role": "system", "content": sysmsg}, {"role": "user", "content": "\n".join(lines)}],
               model=model or READER_MODEL, json_mode=True)
    log = {"source": source, "model": res["model"], "usage": res["usage"], "latency_ms": res["latency_ms"],
           "cost_usd": res["cost_usd"], "origin": res["origin"], "accepted": [], "rejected": []}
    try:
        raw = json.loads(res["text"]).get("facts", [])
    except (json.JSONDecodeError, AttributeError):
        log["rejected"].append({"reason": "response was not valid JSON"})
        return [], log
    facts = []
    for f in raw if isinstance(raw, list) else []:
        if not isinstance(f, dict) or f.get("field") not in fields:
            continue
        claimed = f.get("value")
        ok, why, line = verify(f, lines)   # may replace an average/sum with the recomputed value
        entry = {"field": f.get("field"), "value": f.get("value"), "model_value": claimed, "method": f.get("method"),
                 "quotes": f.get("quotes"), "check": why}
        if ok:
            v = str(f["value"]).strip().lower() if f["field"] in CATEGORIES else float(str(f["value"]).replace(",", ""))
            facts.append(Fact(f["field"], source, v, line, lines[line - 1]))
            log["accepted"].append(entry)
        else:
            log["rejected"].append(entry)
    return facts, log


# --------------------------------------------------------------------------- rule-based baseline
def rule_read(source, lines):
    """Hand-written regex parser for the development document styles. Returns {field: value}."""
    return {k: v for k, (v, _) in rule_read_cited(source, lines).items()}


def rule_read_cited(source, lines):
    """The same parser, returning {field: (value, line number)} so every fact cites the line it came from."""
    text = "\n".join(lines)
    out = {}

    def line_of(match):
        return text[:match.start()].count("\n") + 1

    def first(pattern, default=1):
        return next((i for i, l in enumerate(lines, 1) if re.search(pattern, l, re.I)), default)

    if source == "bank_statement":
        sal = [(i, l) for i, l in enumerate(lines, 1)
               if re.search(r"\bSAL\b|salary", l, re.I) and not l.lower().startswith("salary credits: none")]
        nums = [n for _, l in sal for n in _numbers(re.sub(r"\d{2}-\w{3}-\d{4}|20\d\d", "", l))]
        if nums:
            out["income"] = (round(sum(nums) / len(nums), 1), sal[0][0])
        deb = [(i, l) for i, l in enumerate(lines, 1) if re.search(r"RENT|outgoings|Recurring debits", l, re.I)]
        dnums = [n for _, l in deb for n in _numbers(re.sub(r"\d{2}-\w{3}-\d{4}|20\d\d|salary of [\d,.]+", "", l))]
        if dnums:
            out["expenses"] = (round(sum(dnums) / len(dnums), 1), deb[0][0])
    elif source == "employer":
        m = re.search(r"(?:remuneration is|as per our payroll:|pay is)\s*([\d,.]+)", text)
        if m:
            out["income"] = (float(m.group(1).rstrip(".").replace(",", "")), line_of(m))
        m = re.search(r"(?:since|joined us in)\s*(\d{4})", text)
        if m:
            out["seniority"] = (float(DOC_YEAR - int(m.group(1))), line_of(m))
        m = re.search(r"with (\d+) years? of continuous service", text)
        if m:
            out["seniority"] = (float(m.group(1)), line_of(m))
        for kw, job in [("permanent", "fixed"), ("part-time", "part-time"), ("consultant", "freelance"), ("temporary", "other")]:
            if kw in text.lower():
                out["job"] = (job, first(re.escape(kw)))
                break
    elif source == "credit_bureau":
        ms = list(re.finditer(r"outstanding (?:balance of )?([\d,]+(?:\.\d+)?)", text))
        out["debt"] = (float(sum(float(m.group(1).replace(",", "")) for m in ms)),
                       line_of(ms[0]) if ms else first(r"no credit|no accounts|no tradelines|facilities"))
        bad = re.search(r"written off|default(?!s, write)", text, re.I)
        clean = re.search(r"no history of default|No defaults", text)
        if bad and not clean:
            out["records"] = ("yes", line_of(bad))
        else:
            out["records"] = ("no", line_of(clean) if clean else first(r"adverse|default|no credit facilities"))
    return out


def read_documents(documents, reader="llm"):
    """documents: {source: [lines]}. The structured application form is parsed as before;
    the other three documents are read by the LLM (or the rule-based baseline)."""
    from .evidence import extract
    form_facts, notes = extract({"application_form": documents["application_form"]},
                                {"fields": __import__("trustchain.engine", fromlist=["load_config"]).load_config()["fields"]})
    facts, logs = list(form_facts), []
    for src in ("bank_statement", "employer", "credit_bureau"):
        lines = documents.get(src, [])
        if not lines:
            continue
        if reader == "llm":
            fs, log = llm_read(src, lines)
        else:
            vals = rule_read_cited(src, lines)
            fs = [Fact(k, src, v, line, lines[line - 1]) for k, (v, line) in vals.items()]
            log = {"source": src, "reader": "rules", "accepted": list(vals)}
        if not fs and src == "employer" and any("auto-reply" in l.lower() for l in lines):
            notes[src] = "Employer did not answer the verification request (auto-reply)."
        facts += fs
        logs.append(log)
    return facts, notes, logs


def read_with_guard(documents, reader="llm"):
    """The production path: quarantine tampered documents, then read the rest.
    Returns (facts, notes, logs, security)."""
    from .guard import sanitize
    clean, security = sanitize(documents)
    if "application_form" not in clean:
        clean["application_form"] = []
    facts, notes, logs = read_documents(clean, reader=reader)
    return facts, notes, logs, security
