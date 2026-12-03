"""Default-risk model: gradient boosting + isotonic calibration + adjustable offset."""

import hashlib
import math

import numpy as np
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.isotonic import IsotonicRegression
from sklearn.metrics import roc_auc_score
from sklearn.model_selection import StratifiedKFold

NUMERIC = ["income", "expenses", "debt", "assets", "seniority", "age", "amount", "price", "time"]
CATEGORICAL = {"job": ["fixed", "part-time", "freelance", "other"],
               "records": ["no", "yes"],
               "home": ["rent", "owner", "private", "parents", "other"]}
# Marital status is in the public dataset but deliberately not used: a lending decision should not
# depend on it (RBI FREE-AI, fairness and equity). Removing it cost almost nothing (see README, Fairness).
COLUMNS = ([c for n in NUMERIC for c in (n, n + "_missing")] +
           ["free_income", "instalment", "burden", "ltv", "debt_to_income"] +
           [f"{c}={lv}" for c, lvs in CATEGORICAL.items() for lv in lvs])


def _num(v):
    try:
        v = float(v)
    except (TypeError, ValueError):
        return math.nan
    return v


def _row(r):
    x = []
    vals = {}
    for c in NUMERIC:
        v = _num(r.get(c))
        vals[c] = v
        x += [v, 1.0 if math.isnan(v) else 0.0]
    free = vals["income"] - vals["expenses"]
    inst = vals["amount"] / vals["time"] if vals["time"] else math.nan
    x += [free, inst, inst / free if free > 0 else math.nan,
          vals["amount"] / vals["price"] if vals["price"] else math.nan,
          vals["debt"] / vals["income"] if vals["income"] and vals["income"] > 0 else math.nan]
    for c, lvs in CATEGORICAL.items():
        x += [1.0 if r.get(c) == lv else 0.0 for lv in lvs]
    return x


def featurize(rows):
    if hasattr(rows, "to_dict"):
        rows = rows.to_dict("records")
    return np.array([_row(r) for r in rows], dtype=float)


def _logit(p):
    p = np.clip(p, 1e-6, 1 - 1e-6)
    return np.log(p / (1 - p))


class RiskModel:
    def __init__(self, seed=7):
        self.seed = seed
        self.prior_offset = 0.0   # from label-shift estimation on unlabeled applications
        self.residual = 0.0       # from matured outcomes
        self.version = None
        self._cache = {}

    def _gbm(self):
        return HistGradientBoostingClassifier(max_iter=250, learning_rate=0.05, max_leaf_nodes=15,
                                              l2_regularization=1.0, random_state=self.seed)

    def fit(self, loans):
        X, y = featurize(loans), loans["default"].values
        oof = np.zeros(len(y))
        for tr, te in StratifiedKFold(5, shuffle=True, random_state=self.seed).split(X, y):
            oof[te] = self._gbm().fit(X[tr], y[tr]).predict_proba(X[te])[:, 1]
        self.iso = IsotonicRegression(out_of_bounds="clip", y_min=0.005, y_max=0.995).fit(oof, y)
        self.gbm = self._gbm().fit(X, y)
        self.train_prior = float(np.mean(y))
        self.medians = {c: float(np.nanmedian(X[:, COLUMNS.index(c)])) for c in NUMERIC}
        self.quantiles = {c: (float(np.nanquantile(X[:, COLUMNS.index(c)], 0.1)),
                              float(np.nanquantile(X[:, COLUMNS.index(c)], 0.9))) for c in NUMERIC}
        self.version = "hgb-iso-" + hashlib.sha256(X.tobytes()).hexdigest()[:10]
        self.columns = COLUMNS
        return self

    def raw(self, rows):
        if hasattr(rows, "to_dict"):
            rows = rows.to_dict("records")
        keys = [tuple(sorted((k, str(v)) for k, v in r.items())) for r in rows]
        todo = [i for i, k in enumerate(keys) if k not in self._cache]
        if todo:
            X = featurize([rows[i] for i in todo])
            p = self.iso.predict(self.gbm.predict_proba(X)[:, 1])
            for i, v in zip(todo, p):
                self._cache[keys[i]] = float(v)
            if len(self._cache) > 200000:
                self._cache.clear()
        return np.array([self._cache[k] for k in keys])

    def predict(self, rows):
        p = self.raw(rows)
        if self.offset:
            p = 1 / (1 + np.exp(-(_logit(p) + self.offset)))
        return p

    @property
    def offset(self):
        return self.prior_offset + self.residual

    @offset.setter
    def offset(self, value):
        self.prior_offset, self.residual = float(value), 0.0

    def estimate_prior(self, rows, iters=100):
        """Label-shift estimation (Saerens, Latinne & Decaestecker, 2002): find the default
        rate of a new batch of applications from model scores alone, with no outcomes."""
        p = np.clip(self.raw(rows), 1e-4, 1 - 1e-4)
        pi0 = self.train_prior
        pi = pi0
        for _ in range(iters):
            a = (pi / pi0) * p
            b = ((1 - pi) / (1 - pi0)) * (1 - p)
            new = float(np.mean(a / (a + b)))
            if abs(new - pi) < 1e-6:
                break
            pi = new
        return pi

    def prior_shift_offset(self, prior):
        pi0 = self.train_prior
        return float(np.log(prior / (1 - prior)) - np.log(pi0 / (1 - pi0)))

    def recalibrate(self, base_logits, outcomes, prior_weight=150):
        """Outcome feedback. Find the residual correction that, added to what the engine believed at
        decision time (its risk before any outcome correction), matches the defaults that actually
        happened. Computed from scratch each time (no accumulation); a pseudo-count toward the
        previous value keeps one noisy month from swinging it."""
        if len(outcomes) == 0:
            return self.residual
        base = np.asarray(base_logits, float)
        y = float(np.sum(outcomes))
        lo, hi = -3.0, 3.0
        for _ in range(60):
            mid = (lo + hi) / 2
            if (1 / (1 + np.exp(-(base + mid)))).sum() > y:
                hi = mid
            else:
                lo = mid
        n = len(outcomes)
        self.residual = float((n * (lo + hi) / 2 + prior_weight * self.residual) / (n + prior_weight))
        return self.residual

    def contributions(self, row, top=4):
        """Occlusion: how much each input moves the risk when replaced by a typical value."""
        base = float(self.predict([row])[0])
        effects = []
        typical = {"job": "fixed", "records": "no", "home": "owner", "marital": "married"}
        for fld in NUMERIC + list(CATEGORICAL):
            if row.get(fld) is None:
                continue
            alt = dict(row)
            alt[fld] = self.medians[fld] if fld in NUMERIC else typical[fld]
            if alt[fld] == row[fld]:
                continue
            effects.append({"field": fld, "value": row[fld], "effect": round(base - float(self.predict([alt])[0]), 4)})
        effects.sort(key=lambda e: -abs(e["effect"]))
        return effects[:top]

    def __deepcopy__(self, memo):
        new = RiskModel(self.seed)
        new.__dict__.update({k: v for k, v in self.__dict__.items() if k != "_cache"})
        new._cache = self._cache          # predictions do not depend on the offset, so the cache is shared
        return new


def auc(model, loans):
    return float(roc_auc_score(loans["default"], model.predict(loans)))
