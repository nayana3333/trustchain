"""Evaluation metrics computed against ground truth that the engine never saw."""

from collections import defaultdict

import numpy as np
import pandas as pd


def ece(p, y, bins=10):
    p, y = np.asarray(p, float), np.asarray(y, float)
    edges = np.linspace(0, 1, bins + 1)
    total = 0.0
    for lo, hi in zip(edges[:-1], edges[1:]):
        m = (p >= lo) & (p < hi) if hi < 1 else (p >= lo)
        if m.any():
            total += m.mean() * abs(p[m].mean() - y[m].mean())
    return float(total)


def summarize(run, config, shock_from):
    df = pd.DataFrame(run.rows)
    target = config["risk_control"]["target_default_rate_approved"]
    appr = df[df.final == "APPROVE"]
    auto = df[(df.decision == "APPROVE")]
    out = {
        "engine": run.name,
        "applications": int(len(df)),
        "auto_approve_rate": round(float((df.decision == "APPROVE").mean()), 4),
        "refer_rate": round(float((df.decision == "REFER").mean()), 4),
        "auto_reject_rate": round(float((df.decision == "REJECT").mean()), 4),
        "final_approve_rate": round(float((df.final == "APPROVE").mean()), 4),
        "approved_default_rate": round(float(appr.y.mean()), 4) if len(appr) else None,
        "auto_approved_default_rate": round(float(auto.y.mean()), 4) if len(auto) else None,
        "profit": round(float(df.profit.sum()), 1),
        "profit_per_application": round(float(df.profit.mean()), 2),
        "ece": round(ece(df.p, df.y), 4),
        "brier": round(float(np.mean((df.p - df.y) ** 2)), 4),
    }
    pre, post = df[df.month < shock_from], df[df.month >= shock_from]
    for tag, part in [("before_shock", pre), ("after_shock", post)]:
        a = part[part.decision == "APPROVE"]
        out[f"auto_approved_default_rate_{tag}"] = round(float(a.y.mean()), 4) if len(a) else None
        out[f"ece_{tag}"] = round(ece(part.p, part.y), 4)
    monthly = []
    for m, part in df.groupby("month"):
        a = part[part.decision == "APPROVE"]
        f = part[part.final == "APPROVE"]
        monthly.append({"month": int(m), "auto_approved": int(len(a)),
                        "auto_approved_default_rate": round(float(a.y.mean()), 4) if len(a) else None,
                        "approved_default_rate": round(float(f.y.mean()), 4) if len(f) else None,
                        "refer_rate": round(float((part.decision == "REFER").mean()), 4),
                        "profit": round(float(part.profit.sum()), 1),
                        "mean_p": round(float(part.p.mean()), 4), "default_rate": round(float(part.y.mean()), 4)})
    out["months_over_target"] = int(sum(1 for r in monthly if r["auto_approved_default_rate"] is not None
                                        and r["auto_approved"] >= 20 and r["auto_approved_default_rate"] > target))
    faults = defaultdict(lambda: [0, 0])
    for row in run.rows:
        for f in row["fault_fields_ok"]:
            faults[f["type"]][0] += f["ok"]
            faults[f["type"]][1] += 1
    out["fault_values_corrected"] = {k: {"corrected": v[0], "cases": v[1], "rate": round(v[0] / v[1], 4)}
                                     for k, v in sorted(faults.items())}
    tot = [sum(v[0] for v in faults.values()), sum(v[1] for v in faults.values())]
    out["fault_values_corrected_overall"] = round(tot[0] / max(tot[1], 1), 4)
    return out, monthly


def attribution_quality(attributions):
    """Score counterfactual attribution against the injected (known) faults."""
    evidence_faults = lambda a: {(f["source"], f["field"]) for f in a["injected_faults"] if f["field"] != "*"}
    tp = fp = fn = tn = 0
    by_cause = defaultdict(int)
    examples = []
    for a in attributions:
        prim = a["primary"]
        by_cause[prim["cause"]] += 1
        truth = evidence_faults(a)
        named = prim["cause"] == "evidence_error"
        if named and (prim["source"], prim["field"]) in truth:
            tp += 1
        elif named:
            fp += 1
        elif truth and any(c["cause"] == "evidence_error" and c["flips_decision"] and (c["source"], c["field"]) in truth
                           for c in a["causes"]):
            tp += 1  # ranked first among flipping causes is not required when a higher-ranked flip is also true
        elif truth:
            fn += 1
        else:
            tn += 1
        if named and len(examples) < 5:
            examples.append({"applicant_id": a["applicant_id"], "primary": prim, "injected": a["injected_faults"]})
    precision = tp / max(tp + fp, 1)
    return {"audited_defaults": len(attributions), "primary_cause_counts": dict(by_cause),
            "evidence_attribution_precision": round(precision, 4),
            "true_positive": tp, "false_positive": fp, "missed": fn, "no_fault_cases": tn,
            "note": ("A missed case is a default with an injected fault where correcting that fault alone would not "
                     "have changed the decision; the fault was not the reason the loan went bad."),
            "examples": examples}


def fixed_frontier(fixed_run, econ, max_default_rate):
    """Best profit the fixed pipeline could have made with ANY single cutoff (chosen with
    hindsight) while keeping its approved default rate at or below max_default_rate."""
    df = pd.DataFrame(fixed_run.rows).sort_values("p")
    gain = np.where(df.y == 0, econ["margin"] * df.amount, -econ["loss_given_default"] * df.amount)
    cum_profit = np.cumsum(gain)
    cum_bad = np.cumsum(df.y.values)
    n = np.arange(1, len(df) + 1)
    rate = cum_bad / n
    ok = rate <= max_default_rate
    if not ok.any():
        return {"profit": 0.0, "cutoff": None, "approved": 0, "default_rate": None}
    i = int(np.argmax(np.where(ok, cum_profit, -np.inf)))
    return {"profit": round(float(cum_profit[i]), 1), "cutoff": round(float(df.p.iloc[i]), 4),
            "approved": int(n[i]), "default_rate": round(float(rate[i]), 4)}


def frontier_curve(fixed_run, econ, points=40):
    df = pd.DataFrame(fixed_run.rows).sort_values("p")
    gain = np.where(df.y == 0, econ["margin"] * df.amount, -econ["loss_given_default"] * df.amount)
    cum_profit, cum_bad = np.cumsum(gain), np.cumsum(df.y.values)
    n = np.arange(1, len(df) + 1)
    idx = np.unique(np.linspace(len(df) * 0.05, len(df) - 1, points).astype(int))
    return [{"approved_share": round(float(n[i] / len(df)), 4), "default_rate": round(float(cum_bad[i] / n[i]), 4),
             "profit": round(float(cum_profit[i]), 1), "cutoff": round(float(df.p.iloc[i]), 4)} for i in idx]
