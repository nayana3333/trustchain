"""Evidence extraction, provenance and reconciliation.

Every fact the engine uses is read from a document line, so the audit trail can
quote the exact source line. Facts about the same field are reconciled using
learned source reliability and source independence. Disagreements become
explicit conflicts instead of being silently averaged away.
"""

from dataclasses import dataclass, asdict
import re

# Document label -> field, per source. Parsing is deterministic and offline.
LABELS = {
    "application_form": {"Amount requested": "amount", "Term in months": "time", "Price of goods": "price",
                         "Monthly income": "income", "Monthly expenses": "expenses", "Existing debt": "debt",
                         "Assets": "assets", "Job type": "job", "Years with employer": "seniority",
                         "Home": "home", "Marital status": "marital", "Age": "age",
                         "Previous loan default": "records"},
    "bank_statement": {"Average monthly credits (salary)": "income", "Average monthly debits": "expenses"},
    "credit_bureau": {"Outstanding debt": "debt", "Previous default on record": "records"},
    "employer": {"Employment type": "job", "Years employed": "seniority", "Monthly salary": "income"},
}


@dataclass
class Fact:
    field: str
    source: str
    value: object
    line: int
    quote: str


def extract(documents, config):
    """Read facts from document lines. Returns facts and per-source notes (e.g. no reply)."""
    facts, notes = [], {}
    for source, lines in documents.items():
        labels = LABELS.get(source, {})
        for i, text in enumerate(lines, start=1):
            if "No reply received" in text:
                notes[source] = text
            m = re.match(r"^(.+?):\s*(.+)$", text)
            if not m or m.group(1) not in labels:
                continue
            fld, raw = labels[m.group(1)], m.group(2).strip()
            if raw == "not provided":
                continue
            spec = config["fields"][fld]
            value = float(raw.replace(",", "")) if spec["type"] == "numeric" else raw
            facts.append(Fact(fld, source, value, i, text))
    return facts, notes


@dataclass
class Reconciled:
    field: str
    value: object          # most probable value (shown to people, used by policy rules)
    status: str            # agreed | single_source | resolved_conflict | unresolved_conflict | missing
    chosen: list           # sources supporting the most probable value
    rejected: list         # sources whose value is probably wrong
    candidates: list       # [{source, value, reliability, basis}]
    hypotheses: list       # [{value, sources, probability}] - posterior over competing values
    confidence: float      # probability of the most probable value

    def to_dict(self):
        return asdict(self)


def _close(a, b, spec):
    if spec["type"] != "numeric":
        return a == b
    tol = max(spec.get("abs_tol", 0), spec.get("rel_tol", 0) * max(abs(a), abs(b)))
    return abs(a - b) <= tol + 1e-9


def effective_reliability(source, fld, config, reliability, direction=None, use_provenance=True):
    """Probability that this source's report is the true one. Applicant-controlled sources are
    pulled toward 0.5 (a coin flip): the applicant has a reason to shade them."""
    if not use_provenance:
        return 0.75
    r = reliability.mean(source, fld, direction)
    if config["sources"][source]["controlled_by"] == "applicant":
        r = 0.5 + (r - 0.5) * config.get("applicant_controlled_weight", 0.6)
    return min(max(r, 0.02), 0.98)


def directions(values, spec):
    """values: {source: value}. If the sources disagree, say for each source whether it reports
    a higher or lower (riskier or safer) value than the others. None if all agree."""
    items = list(values.items())
    if len(items) < 2 or all(_close(items[0][1], v, spec) for _, v in items[1:]):
        return None
    out = {}
    for src, v in items:
        others = [w for s, w in items if s != src and not _close(v, w, spec)]
        if not others:
            out[src] = None
        elif spec["type"] != "numeric" and spec.get("risk_value") is not None:
            out[src] = "higher" if v == spec["risk_value"] else "lower"   # higher = reports the riskier value
        elif spec["type"] != "numeric":
            out[src] = "differs"
        elif v > max(others):
            out[src] = "higher"
        elif v < min(others):
            out[src] = "lower"
        else:
            out[src] = "differs"
    return out


def reconcile(facts, config, reliability, *, use_provenance=True, resolved_at=0.8):
    """Bayesian evidence fusion, field by field.

    Competing values form hypotheses. With each source's learned probability of being right
    in this situation (r), the posterior of a hypothesis is proportional to
    prod(r for sources that support it) * prod(1 - r for sources that contradict it)."""
    by_field = {}
    for f in facts:
        by_field.setdefault(f.field, []).append(f)
    result = {}
    for fld, spec in config["fields"].items():
        items = by_field.get(fld, [])
        if not items:
            result[fld] = Reconciled(fld, None, "missing", [], [], [], [], 0.0)
            continue
        dirs = directions({f.source: f.value for f in items}, spec) or {}
        cands = []
        for f in items:
            d = dirs.get(f.source)
            r = effective_reliability(f.source, fld, config, reliability, d, use_provenance)
            cands.append({"source": f.source, "value": f.value, "reliability": round(r, 4),
                          "basis": f"when it reports a {d} value than the others" if d else "overall"})
        clusters = []
        for c in cands:
            for cl in clusters:
                if _close(cl["members"][0]["value"], c["value"], spec):
                    cl["members"].append(c)
                    break
            else:
                clusters.append({"members": [c]})
        for cl in clusters:
            vals = [m["value"] for m in cl["members"]]
            if spec["type"] == "numeric":
                ws = [m["reliability"] for m in cl["members"]]
                cl["value"] = round(sum(v * w for v, w in zip(vals, ws)) / sum(ws), 2)
            else:
                cl["value"] = vals[0]
            like = 1.0
            for c in cands:
                like *= c["reliability"] if c in cl["members"] else (1 - c["reliability"])
            cl["like"] = like
        total = sum(cl["like"] for cl in clusters) or 1.0
        hyps = sorted(({"value": cl["value"], "sources": [m["source"] for m in cl["members"]],
                        "probability": round(cl["like"] / total, 4)} for cl in clusters),
                      key=lambda h: -h["probability"])
        top = hyps[0]
        if len(hyps) == 1:
            status = "agreed" if len(cands) > 1 else "single_source"
        else:
            status = "resolved_conflict" if top["probability"] >= resolved_at else "unresolved_conflict"
        result[fld] = Reconciled(fld, top["value"], status, top["sources"],
                                 [s for h in hyps[1:] for s in h["sources"]], cands, hyps, top["probability"])
    return result


def facts_as_dicts(facts, config, reliability):
    return [{**asdict(f), "reliability": round(reliability.mean(f.source, f.field), 3),
             "controlled_by": config["sources"][f.source]["controlled_by"]} for f in facts]
