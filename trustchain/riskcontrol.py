"""Confidence with a statistical guarantee (Learn-then-Test risk control).

Thresholds are chosen on matured loans so that, with the configured confidence,
the default rate among auto-approved loans stays below the target, and the share
of good applicants among auto-rejections stays below its cap. Everything in
between goes to a human. The scan is a fixed-sequence test, so the guarantee holds
for the chosen threshold (under exchangeability of recent and new applicants).
"""

import numpy as np
from scipy.stats import beta


def upper_bound(k, n, confidence):
    """Clopper-Pearson one-sided upper confidence bound for a binomial rate."""
    if n == 0:
        return 1.0
    return float(beta.ppf(confidence, k + 1, n - k)) if k < n else 1.0


def thresholds(scores, outcomes, target_default, max_good_rejected, confidence, min_n=100):
    """min_n: the fixed sequence starts at the first threshold that approves at least min_n calibration
    loans, so one unlucky handful of the very safest-looking loans cannot shut approvals off."""
    s = np.asarray(scores, float)
    y = np.asarray(outcomes, int)
    grid = np.unique(np.round(np.quantile(s, np.linspace(0.01, 0.99, 99)), 4)) if len(s) else np.array([])
    t_approve = 0.0
    approve_bound = None
    for t in grid:  # low to high; stop at the first failure (fixed-sequence testing)
        sel = s <= t
        n = int(sel.sum())
        if n < min_n:
            continue
        ub = upper_bound(int(y[sel].sum()), n, confidence)
        if ub > target_default:
            break
        t_approve, approve_bound = float(t), ub
    t_reject = 1.0
    reject_bound = None
    for t in grid[::-1]:  # high to low
        sel = s >= t
        n = int(sel.sum())
        if n < min_n:
            continue
        ub = upper_bound(int((1 - y[sel]).sum()), n, confidence)
        if ub > max_good_rejected:
            break
        t_reject, reject_bound = float(t), ub
    t_reject = max(t_reject, t_approve + 1e-4)
    return {"approve_below": round(t_approve, 4), "reject_above": round(t_reject, 4),
            "approve_default_ucb": None if approve_bound is None else round(approve_bound, 4),
            "reject_good_ucb": None if reject_bound is None else round(reject_bound, 4),
            "n": int(len(s)), "confidence": confidence, "target_default": target_default,
            "max_good_rejected": max_good_rejected}


def region(p, th):
    if p <= th["approve_below"]:
        return "APPROVE"
    if p >= th["reject_above"]:
        return "REJECT"
    return "REFER"
