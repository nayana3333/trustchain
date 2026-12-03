"""Read-only access to the evaluation results (traces, ledger, learned state), shared by
the API and the audit copilot."""

import gzip
import json
import pickle
from functools import lru_cache
from pathlib import Path

from .engine import EngineSettings, EngineState, load_config
from .ledger import Ledger

ROOT = Path(__file__).resolve().parent.parent
RESULTS = ROOT / "results"


@lru_cache
def config():
    return load_config("credit")


@lru_cache
def state():
    try:
        # state.pkl is produced by scripts/run_eval.py inside this repository; the app never loads
        # pickles from users, so deserialising it is safe.
        with open(RESULTS / "state.pkl", "rb") as fh:
            return pickle.load(fh)  # nosec B301
    except Exception as exc:  # usually a scikit-learn version mismatch
        raise RuntimeError("Could not load results/state.pkl. Install the versions in requirements.txt, "
                           "or rebuild it with: python scripts/run_eval.py") from exc


def live_state():
    s = state()
    return EngineState(config(), s["model"], s["reliability"], s["thresholds"], EngineSettings())


@lru_cache
def ledger():
    return Ledger.load(RESULTS / "ledger.jsonl")


@lru_cache
def faults():
    p = RESULTS / "faults.json"
    return json.loads(p.read_text()) if p.exists() else {}


@lru_cache
def summary():
    return json.loads((RESULTS / "summary.json").read_text())


@lru_cache
def traces():
    out = {}
    with gzip.open(RESULTS / "traces.jsonl.gz", "rt") as fh:
        for line in fh:
            t = json.loads(line)
            out[t["applicant_id"]] = t
    for e in ledger().entries:
        aid = e["payload"].get("applicant_id")
        if aid not in out:
            continue
        if e["type"] == "outcome":
            out[aid]["outcome"] = {**e["payload"], "ledger_index": e["index"], "month": e["month"]}
        elif e["type"] == "attribution":
            out[aid]["attribution"] = {**e["payload"], "ledger_index": e["index"], "month": e["month"]}
        elif e["type"] == "decision":
            out[aid]["ledger_index"] = e["index"]
    return out
