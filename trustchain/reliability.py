"""Learned source reliability.

Two kinds of reliability are learned, each as a Beta posterior:

* base reliability of (source, field): "does this source report this field correctly?"
* conflict reliability of (source, field, direction): "when this source disagrees with
  the others and reports a HIGHER (or LOWER) value, how often is it the one that is
  right?"

The second kind matters because errors hide in the minority case. A stale credit
bureau that reports zero debt is right most of the time overall (most people have no
debt), but when it says zero while the applicant's own form admits debt, it is
usually wrong. Base reliability barely moves; conflict reliability collapses within
a few months and the engine starts siding with the form.

Updates come only from post-decision ground truth: a human review of the original
documents, or an audit after an approved loan defaults. Older evidence is forgotten
exponentially so a source that degrades is noticed quickly.
"""

import copy


class Reliability:
    def __init__(self, config, forgetting=0.95):
        self.config = config
        self.forgetting = forgetting
        self.ab, self.prior = {}, {}
        for src, spec in config["sources"].items():
            for fld, fspec in config["fields"].items():
                if src in fspec["sources"]:
                    self.ab[(src, fld)] = list(map(float, spec["prior"]))
                    self.prior[(src, fld)] = list(map(float, spec["prior"]))
                    for d in ("higher", "lower", "differs"):
                        # conflict priors are weaker so a few audited conflicts can move them
                        p = [spec["prior"][0] / 2, spec["prior"][1] / 2]
                        self.ab[(src, fld, d)] = list(p)
                        self.prior[(src, fld, d)] = list(p)
        self.history = []

    def mean(self, source, fld, direction=None):
        key = (source, fld, direction) if direction else (source, fld)
        a, b = self.ab.get(key, (1.0, 1.0))
        return a / (a + b)

    def update(self, source, fld, correct, direction=None):
        key = (source, fld, direction) if direction else (source, fld)
        a, b = self.ab[key]
        self.ab[key] = [a + (1 if correct else 0), b + (0 if correct else 1)]

    def decay(self):
        """Shrink evidence toward the prior once per period."""
        for key, (a, b) in self.ab.items():
            pa, pb = self.prior[key]
            self.ab[key] = [pa + (a - pa) * self.forgetting, pb + (b - pb) * self.forgetting]

    def snapshot(self, month):
        snap = {".".join(k): round(self.mean(*k), 4) for k in self.ab}
        self.history.append({"month": month, **snap})
        return snap

    def table(self):
        rows = []
        for key in sorted(self.ab, key=lambda k: (k[0], k[1], k[2] if len(k) > 2 else "")):
            a, b = self.ab[key]
            rows.append({"source": key[0], "field": key[1], "context": key[2] if len(key) > 2 else "overall",
                         "reliability": round(a / (a + b), 4), "evidence": round(a + b, 1)})
        return rows

    def copy(self):
        return copy.deepcopy(self)


class FrozenReliability(Reliability):
    """Reliability that never learns (used by ablations)."""

    def update(self, *args, **kwargs):
        return None

    def decay(self):
        return None
