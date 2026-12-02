"""18-month replay: decisions, delayed outcomes, audits, learning, and baselines.

Timeline per month:
  1. outcomes of earlier approvals mature (defaults are visible 2-4 months later)
  2. each default triggers an audit: true values are recovered, sources are scored,
     and the error is attributed by counterfactual replay
  3. TrustChain updates source reliability, its calibration offset and its
     approval threshold from what actually happened
  4. this month's applicants are decided; referrals go to a human reviewer, who
     checks the original documents (which also reveals which sources were wrong)
"""

import copy
import gzip
import hashlib
import json
import math
from collections import defaultdict

import numpy as np

from .attribution import attribute, fact_correct
from .data import make_sources, render_documents
from .evidence import directions
from .engine import EngineSettings, EngineState, decide
from .ledger import Ledger
from .reliability import FrozenReliability, Reliability
from .riskcontrol import thresholds as fit_thresholds, upper_bound


def _logit(p):
    p = min(max(p, 1e-6), 1 - 1e-6)
    return math.log(p / (1 - p))


def _unit(aid, salt):
    return int(hashlib.sha256((aid + salt).encode()).hexdigest()[:8], 16) / 0xFFFFFFFF


def _lag(aid, lo, hi):
    h = int(hashlib.sha256(aid.encode()).hexdigest(), 16)
    return lo + h % (hi - lo + 1)


def _profit(app, approved, referred, econ):
    amt = app.truth["amount"]
    value = 0.0
    if approved:
        value += econ["margin"] * amt if app.outcome == 0 else -econ["loss_given_default"] * amt
    if referred:
        value -= econ["review_cost"]
    return value


class TrustChainRun:
    def __init__(self, name, config, model, calib, *, learn=True, settings=None, keep_traces=False, qc_rate=0.05):
        self.name, self.config, self.learn = name, config, learn
        self.model = copy.deepcopy(model)
        self.model.offset = 0.0
        self.reliability = Reliability(config) if learn else FrozenReliability(config)
        rc = config["risk_control"]
        self.rc = rc
        self.settings = settings or EngineSettings(name=name)
        # Calibrate the whole pipeline, not just the model: run the held-out calibration loans through
        # the same evidence process (noisy, sometimes faulty documents) and fit the starting correction
        # and the guaranteed threshold on the engine's own risk estimates.
        self.calib_raw, self.calib_y = self._pipeline_scores(calib, rc)
        self.r0 = self.model.residual
        self.thresholds = fit_thresholds(self.calib_raw, self.calib_y, rc["target_default_rate_approved"],
                                         rc["max_good_rate_rejected"], rc["confidence"])
        self.base_thresholds = dict(self.thresholds)
        self.ledger = Ledger()
        self.pending = defaultdict(list)       # reveal month -> [(app, decision record)]
        self.matured = []                      # {month_decided, month_revealed, raw, p, y}
        self.snapshots = {}                    # month -> EngineState used that month
        self.rows, self.monthly, self.attributions, self.alerts = [], [], [], []
        self.keep_traces = keep_traces
        self.qc_rate = qc_rate if learn else 0.0
        self.seen = defaultdict(list)          # month -> applications (no labels) for label-shift estimation
        self.prior_history = []
        self.cohort_offset = {}                # month -> label-shift offset of that month's applicants
        self.traces = []
        self.ledger.append("config", 0, {"engine": name, "model": self.model.version,
                                         "thresholds": self.thresholds, "policy": [r["id"] for r in config["policy"]]})

    def state(self):
        return EngineState(self.config, self.model, self.reliability, self.thresholds, self.settings)

    def _pipeline_scores(self, calib, rc):
        rng = np.random.default_rng(12345)
        probe = {"approve_below": 1.0, "reject_above": 1.0, "target_default": rc["target_default_rate_approved"],
                 "confidence": rc["confidence"], "n": 0}
        st = EngineState(self.config, self.model, FrozenReliability(self.config), probe, self.settings)
        ps, ys = [], []
        for i, row in enumerate(calib.to_dict("records")):
            srcs, _ = make_sources(row, rng)
            aid = f"C{i:05d}"
            t = decide({"applicant_id": aid, "documents": render_documents(aid, srcs)}, st, explain=False)
            ps.append(t["model"]["p_default"])
            ys.append(int(row["default"]))
        self.model.recalibrate([_logit(p) for p in ps], ys, prior_weight=0)
        return [1 / (1 + math.exp(-(_logit(p) + self.model.residual))) for p in ps], np.array(ys)

    def _score_sources(self, app, month, why):
        if not self.learn:
            return
        changes = []
        for fld, spec in self.config["fields"].items():
            vals = {src: f[fld] for src, f in app.sources.items() if fld in f}
            dirs = directions(vals, spec) or {}
            for src, d in dirs.items():
                if d is None:
                    continue
                ok = fact_correct(vals[src], app.truth.get(fld), spec)
                if ok is not None:
                    self.reliability.update(src, fld, ok, d)
        for src, fields in app.sources.items():
            for fld, val in fields.items():
                ok = fact_correct(val, app.truth.get(fld), self.config["fields"][fld])
                if ok is None:
                    continue
                before = self.reliability.mean(src, fld)
                self.reliability.update(src, fld, ok)
                if not ok:
                    changes.append({"source": src, "field": fld, "before": round(before, 4),
                                    "after": round(self.reliability.mean(src, fld), 4)})
        if changes:
            self.ledger.append("reliability_update", month, {"applicant_id": app.applicant_id, "trigger": why,
                                                             "changes": changes})

    def _learn_from_outcomes(self, month):
        recent = [m for m in self.matured if m["month_revealed"] > month - 6]
        if len(recent) >= 60:
            old = self.model.residual
            # Explain outcomes first by the label shift of each loan's own cohort (estimated in hindsight
            # from that month's applications); only what is left becomes the outcome correction.
            base = [m["base_logit"] + self.cohort_offset.get(m["month_decided"], 0.0) for m in recent]
            self.model.recalibrate(base, [m["y"] for m in recent])
            # Tighten fast, loosen slowly. Outcomes may undo an over-reaction of the label-shift estimate,
            # but cannot loosen the engine more than a little below its normal stance.
            self.model.residual = max(self.r0 - max(0.25, self.model.prior_offset),
                                      min(self.r0 + 1.0, self.model.residual))
            if abs(self.model.residual - old) > 1e-3:
                self.ledger.append("recalibration", month, {"residual_before": round(old, 4),
                                                            "residual_after": round(self.model.residual, 4),
                                                            "matured_loans": len(recent)})
        # Guarantee monitor: if recent auto-approvals breach the target with confidence, tighten the
        # approve threshold; when they are comfortably inside it again, relax back toward the original.
        auto = [m for m in self.matured if m["month_revealed"] > month - 3 and m["decided_by"] == "engine"]
        target = self.rc["target_default_rate_approved"]
        before = self.thresholds["approve_below"]
        new = before
        if len(auto) >= 40:
            k = sum(m["y"] for m in auto)
            lcb = 1 - upper_bound(len(auto) - k, len(auto), self.rc["confidence"])  # lower bound on default rate
            ucb = upper_bound(k, len(auto), self.rc["confidence"])
            if lcb > target:
                new = round(before * 0.8, 4)
            elif ucb < target:
                new = round(min(self.base_thresholds["approve_below"], before * 1.1), 4)
        if abs(new - before) > 1e-4:
            self.thresholds = {**self.thresholds, "approve_below": new}
            self.ledger.append("threshold_update", month, {"approve_below_before": before, "approve_below_after": new,
                                                           "recent_auto_approvals": len(auto)})

    def _label_shift(self, month):
        recent = self.seen.get(month - 1, []) + self.seen.get(month - 2, [])
        if len(recent) < 100:
            return
        prior = self.model.estimate_prior([a.truth_free_values for a in recent])
        old = self.model.prior_offset
        # Unlabeled applications may only tighten risk. Loosening needs real outcomes (the residual),
        # because corrupted evidence (e.g. a stale bureau) can make applicants look safer than they are.
        self.model.prior_offset = max(0.0, self.model.prior_shift_offset(prior))
        self.prior_history.append({"month": month, "estimated_default_rate": round(prior, 4)})
        if abs(self.model.prior_offset - old) > 0.05:
            self.ledger.append("label_shift", month, {"estimated_default_rate": round(prior, 4),
                                                      "offset_before": round(old, 4),
                                                      "offset_after": round(self.model.prior_offset, 4),
                                                      "applications": len(recent)})
        base = [h["estimated_default_rate"] for h in self.prior_history[:-1]]
        if len(base) >= 2 and prior - sum(base) / len(base) > 0.10 and not any(a.get("kind") == "label_shift"
                                                                                for a in self.alerts):
            alert = {"month": month, "kind": "label_shift", "estimated_default_rate": round(prior, 4),
                     "previous": round(sum(base) / len(base), 4),
                     "message": "Incoming applicants look riskier than before. Risk scores were raised before "
                                "any defaults were observed."}
            self.alerts.append(alert)
            self.ledger.append("drift_alert", month, alert)

    def _drift_check(self, month):
        cohort = [m for m in self.matured if m["month_revealed"] == month]
        if len(cohort) < 25:
            return
        pred = float(np.mean([m["p"] for m in cohort]))
        obs = float(np.mean([m["y"] for m in cohort]))
        se = math.sqrt(max(pred * (1 - pred), 1e-6) / len(cohort))
        z = (obs - pred) / se
        if z > 2.0:
            alert = {"month": month, "kind": "outcome_drift", "predicted": round(pred, 4), "observed": round(obs, 4), "z": round(z, 2),
                     "loans": len(cohort), "message": "Observed defaults exceed what the model predicted at decision time."}
            self.alerts.append(alert)
            self.ledger.append("drift_alert", month, alert)
        for key, (a, b) in self.reliability.ab.items():
            src, fld = key[0], key[1]
            ctx = key[2] if len(key) > 2 else None
            r = a / (a + b)
            if not self.config["fields"][fld].get("critical") or a + b < 8:
                continue
            if (ctx is None and r < 0.7) or (ctx in {"higher", "lower"} and r < 0.45):
                if key not in {tuple(x["key"]) for x in self.alerts if "key" in x}:
                    label = self.config["fields"][fld]["label"].lower()
                    if self.config["fields"][fld]["type"] != "numeric" and ctx:
                        what = ("when it reports a " if ctx == "higher" else "when it denies a ") + label + \
                               " that another source " + ("does not show" if ctx == "higher" else "shows")
                    else:
                        what = f"when it reports a {ctx} {label} than the other sources" if ctx else f"for {label}"
                    alert = {"month": month, "kind": "source_reliability", "key": list(key), "source": src,
                             "field": fld, "context": ctx, "reliability": round(r, 4),
                             "message": f"{self.config['sources'][src]['label']} is now usually wrong {what}."}
                    self.alerts.append(alert)
                    self.ledger.append("drift_alert", month, alert)

    def step(self, month, apps):
        econ = self.config["economics"]
        # 1-2. outcomes mature, defaults are audited
        for app, rec in self.pending.pop(month, []):
            self.matured.append({"month_decided": rec["month"], "month_revealed": month, "raw": rec["raw"],
                                 "base_logit": rec["base_logit"], "p": rec["p"], "y": app.outcome,
                                 "decided_by": rec["decided_by"]})
            out = {"applicant_id": app.applicant_id, "decision_month": rec["month"], "predicted_p_default": rec["p"],
                   "actual": "default" if app.outcome else "repaid"}
            self.ledger.append("outcome", month, out)
            if app.outcome == 1:
                self._score_sources(app, month, "default audit")
                if rec["decided_by"] == "engine":
                    att = attribute(app, "APPROVE", self.snapshots[rec["month"]], self.state(), self.config)
                    att.update({"applicant_id": app.applicant_id, "decision_month": rec["month"], "audit_month": month,
                                "injected_faults": app.faults})
                    self.attributions.append(att)
                    self.ledger.append("attribution", month, {"applicant_id": app.applicant_id,
                                                              "primary": att["primary"], "causes": att["causes"]})
        # 3. learn: label shift from unlabeled applications (fast), then outcomes (slow, but ground truth)
        if self.learn:
            self._label_shift(month)
            self._learn_from_outcomes(month)
        self._drift_check(month)
        self.snapshots[month] = EngineState(self.config, copy.deepcopy(self.model), self.reliability.copy(),
                                            dict(self.thresholds), self.settings)
        # 4. decide
        counts = defaultdict(int)
        p_star = econ["margin"] / (econ["margin"] + econ["loss_given_default"])
        for app in apps:
            trace = decide(app.public(), self.state(), month, explain=self.keep_traces)
            decision = trace["decision"]
            approved, referred, by = decision == "APPROVE", decision == "REFER", "engine"
            human = None
            if referred:
                # Human reviewer pulls original documents, so they see true values.
                p_true = float(self.model.predict([app.truth])[0])
                hard_fail = any(t["decision"] == "REJECT" for t in trace["triggers"])
                human = "APPROVE" if (p_true < p_star and not hard_fail) else "REJECT"
                approved, by = human == "APPROVE", "human"
                self._score_sources(app, month, "human review")
            values = {f: r["value"] for f, r in trace["reconciled"].items()}
            self.seen[month].append(_Seen(values))
            qc = (not referred) and _unit(app.applicant_id, "qc") < self.qc_rate
            if qc:
                # Random quality-control audit of the documents, as lenders do; it does not change the decision.
                self._score_sources(app, month, "random quality-control audit")
            if approved:
                lag = _lag(app.applicant_id, *self.config["outcome_lag_months"])
                self.pending[month + lag].append((app, {"month": month, "raw": trace["model"]["raw_score"],
                                                        "p": trace["model"]["p_default"],
                                                        "base_logit": _logit(trace["model"]["p_default"]) - self.model.offset,
                                                        "decided_by": by}))
            digest = hashlib.sha256(json.dumps(trace, sort_keys=True, default=str).encode()).hexdigest()
            self.ledger.append("decision", month, {"applicant_id": app.applicant_id, "decision": decision,
                                                   "final": "APPROVE" if approved else "REJECT", "decided_by": by,
                                                   "p_default": trace["model"]["p_default"], "reasons": trace["reasons"],
                                                   "trace_sha256": digest})
            if self.keep_traces:
                trace["final"] = {"decision": "APPROVE" if approved else "REJECT", "decided_by": by, "human": human}
                trace["trace_sha256"] = digest
                self.traces.append(trace)
            self.rows.append({"applicant_id": app.applicant_id, "month": month, "decision": decision,
                              "amount": app.truth["amount"],
                              "final": "APPROVE" if approved else "REJECT", "decided_by": by,
                              "p": trace["model"]["p_default"], "y": app.outcome,
                              "profit": _profit(app, approved, referred or qc, econ),
                              "faults": [f["type"] for f in app.faults],
                              "fault_fields_ok": _fault_fields_ok(app, values, self.config)})
            counts[decision] += 1
        if self.learn and len(self.seen[month]) >= 60:
            pi = self.model.estimate_prior([x.truth_free_values for x in self.seen[month]])
            self.cohort_offset[month] = self.model.prior_shift_offset(pi)
        self.reliability.decay()
        self.reliability.snapshot(month)
        self.monthly.append({"month": month, **counts, "approve_below": self.thresholds["approve_below"],
                             "offset": round(self.model.offset, 4)})


class _Seen:
    __slots__ = ("truth_free_values",)

    def __init__(self, values):
        self.truth_free_values = values   # what the engine believed; no outcome, no hidden truth


def _fault_fields_ok(app, values, config):
    """For injected faults, was the value the engine used close to the truth?"""
    out = []
    for f in app.faults:
        if f["field"] == "*":
            continue
        ok = fact_correct(values.get(f["field"]), app.truth.get(f["field"]), config["fields"][f["field"]]) \
            if values.get(f["field"]) is not None else False
        out.append({"type": f["type"], "field": f["field"], "ok": bool(ok)})
    return out


class FixedRun:
    """The fixed pipeline most lenders start with: one model, form values, one cutoff, no learning."""

    def __init__(self, config, model):
        self.name = "Fixed pipeline"
        self.config = config
        self.model = copy.deepcopy(model)
        self.model.offset = 0.0
        e = config["economics"]
        self.cutoff = e["margin"] / (e["margin"] + e["loss_given_default"])
        self.rows, self.monthly = [], []

    def step(self, month, apps):
        econ = self.config["economics"]
        counts = defaultdict(int)
        for app in apps:
            values = dict(app.sources["application_form"])
            values["records"] = app.sources["credit_bureau"].get("records")
            p = float(self.model.predict([values])[0])
            approved = p < self.cutoff
            counts["APPROVE" if approved else "REJECT"] += 1
            self.rows.append({"applicant_id": app.applicant_id, "month": month, "amount": app.truth["amount"],
                              "decision": "APPROVE" if approved else "REJECT", "final": "APPROVE" if approved else "REJECT",
                              "decided_by": "engine", "p": p, "y": app.outcome,
                              "profit": _profit(app, approved, False, econ), "faults": [f["type"] for f in app.faults],
                              "fault_fields_ok": _fault_fields_ok(app, values, self.config)})
        self.monthly.append({"month": month, **counts})


def run_all(apps, config, model, calib, months):
    runs = {
        "fixed": FixedRun(config, model),
        "no_learning": TrustChainRun("TrustChain without feedback", config, model, calib, learn=False),
        "no_provenance": TrustChainRun("TrustChain without provenance", config, model, calib, learn=True,
                                       settings=EngineSettings(use_provenance=False, name="TrustChain without provenance")),
        "trustchain": TrustChainRun("TrustChain", config, model, calib, learn=True, keep_traces=True),
    }
    by_month = defaultdict(list)
    for a in apps:
        by_month[a.month].append(a)
    for m in range(1, months + 1):
        for r in runs.values():
            r.step(m, by_month[m])
    return runs


def save_traces(traces, path):
    with gzip.open(path, "wt") as fh:
        for t in traces:
            fh.write(json.dumps(t, default=str) + "\n")
