"""Sealed held-out evaluation: answer "was the method tuned until it won?"

The method was developed and tuned on seeds 1 to 5 (and 7 for the main replay). This script:

1. fingerprints the engine code and settings (SHA-256 of every file that can change a decision),
2. runs the full 18-month comparison once on 20 seeds that were never used during development
   (1001 to 1020: each redraws the training split, the replayed applicants and every planted fault),
3. reports paired differences against the fixed pipeline with 95% bootstrap intervals,
   a Wilcoxon signed-rank test and a win count.

It refuses to run twice: if results/sealed.json exists, the earlier result stands (use --force only to
reproduce it on another machine, which gives the same numbers).

    python scripts/run_sealed.py
"""

import hashlib
import json
import random
import statistics
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from scipy.stats import wilcoxon  # noqa: E402

from trustchain.data import Scenario, load_loans, replay, split_loans  # noqa: E402
from trustchain.engine import load_config  # noqa: E402
from trustchain.metrics import summarize  # noqa: E402
from trustchain.model import RiskModel  # noqa: E402
from trustchain.simulate import run_all  # noqa: E402

SEEDS = list(range(1001, 1021))
# every module on the path from documents to decision; the web app, copilot and scripts are not included
DECISION_MODULES = ["attribution", "data", "engine", "evidence", "guard", "ledger", "metrics", "model", "policy",
                    "reliability", "riskcontrol", "simulate"]
OUT = ROOT / "results" / "sealed.json"

# metric, better direction, label
METRICS = [
    ("approved_default_rate", "lower", "Defaults among approved loans"),
    ("auto_approved_default_rate_after_shock", "lower", "Defaults among auto-approvals after the downturn"),
    ("months_over_target", "lower", "Months the 12% risk promise broke (of 18)"),
    ("fault_values_corrected_overall", "higher", "Planted bad evidence caught"),
    ("ece", "lower", "Calibration error (ECE)"),
    ("profit", "higher", "Profit"),
]
KEYS = [m[0] for m in METRICS] + ["refer_rate"]


def code_fingerprint():
    files = sorted([ROOT / "trustchain" / f"{m}.py" for m in DECISION_MODULES]
                   + list((ROOT / "domains").glob("*.json")) + [ROOT / "data" / "CreditScoring.csv"])
    h = hashlib.sha256()
    for f in files:
        if f.is_file():
            h.update(f.relative_to(ROOT).as_posix().encode())
            h.update(f.read_bytes())
    return h.hexdigest(), [f.relative_to(ROOT).as_posix() for f in files if f.is_file()]


def bootstrap_ci(diffs, reps=10000, seed=0):
    rng = random.Random(seed)
    n = len(diffs)
    means = sorted(statistics.mean(rng.choice(diffs) for _ in range(n)) for _ in range(reps))
    return means[int(0.025 * reps)], means[int(0.975 * reps) - 1]


def main(force=False):
    if OUT.exists() and not force:
        print(f"{OUT} already exists: the sealed run is done once. Use --force only to reproduce it.")
        return
    fingerprint, files = code_fingerprint()
    print("engine fingerprint", fingerprint[:16], flush=True)
    config = load_config("credit")
    loans = load_loans()
    rows = []
    t0 = time.time()
    for seed in SEEDS:
        scen = Scenario(seed=seed)
        train, calib, pool = split_loans(loans, seed=seed)
        model = RiskModel(seed=seed).fit(train)
        runs = run_all(replay(pool, scen), config, model, calib, scen.months)
        row = {"seed": seed}
        for eng in ("fixed", "trustchain"):
            s = summarize(runs[eng], config, scen.shock_from)[0]
            row[eng] = {k: s[k] for k in KEYS}
        rows.append(row)
        print("seed", seed, "fixed", row["fixed"]["approved_default_rate"], "trustchain",
              row["trustchain"]["approved_default_rate"], f"{time.time() - t0:.0f}s", flush=True)

    tests = []
    for key, better, label in METRICS:
        fx = [r["fixed"][key] for r in rows]
        tc = [r["trustchain"][key] for r in rows]
        diffs = [b - a for a, b in zip(fx, tc)]
        lo, hi = bootstrap_ci(diffs)
        wins = sum((d < 0) if better == "lower" else (d > 0) for d in diffs)
        ties = sum(d == 0 for d in diffs)
        try:
            p = float(wilcoxon(tc, fx).pvalue) if any(diffs) else 1.0
        except ValueError:
            p = 1.0
        tests.append({"metric": key, "label": label, "better": better,
                      "fixed_mean": round(statistics.mean(fx), 4), "trustchain_mean": round(statistics.mean(tc), 4),
                      "mean_difference": round(statistics.mean(diffs), 4),
                      "ci95": [round(lo, 4), round(hi, 4)],
                      "trustchain_better": wins, "ties": ties, "seeds": len(rows),
                      "wilcoxon_p": p})
    out = {"what": "Sealed held-out evaluation: engine frozen, run once on seeds never used in development",
           "seeds": SEEDS, "development_seeds": [1, 2, 3, 4, 5, 7],
           "engine_fingerprint_sha256": fingerprint, "fingerprinted_files": files,
           "run_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
           "refer_rate_trustchain_mean": round(statistics.mean(r["trustchain"]["refer_rate"] for r in rows), 4),
           "tests": tests, "per_seed": rows}
    OUT.write_text(json.dumps(out, indent=2))
    for t in tests:
        print(f"{t['label']}: fixed {t['fixed_mean']} vs TrustChain {t['trustchain_mean']}, "
              f"diff {t['mean_difference']} CI {t['ci95']}, better on {t['trustchain_better']}/{t['seeds']}, "
              f"p={t['wilcoxon_p']:.2g}")


if __name__ == "__main__":
    main(force="--force" in sys.argv)
