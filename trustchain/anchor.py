"""Outside copies of the ledger's latest hash ("anchors").

A hash chain catches an edit to one entry. Someone who controls the whole system could still edit an entry and
then recompute every hash after it, giving a chain that is consistent again. The defence is to publish the
latest hash somewhere they do not control. Each anchor records the entry index and its hash at a point in time;
the anchors file is committed to the public Git history (and the latest anchor is printed in the README), so a
full rewrite no longer matches the published hash at that index.

    python -m trustchain.anchor            # append an anchor for the current results/ledger.jsonl
"""

import json
from datetime import datetime, timezone
from pathlib import Path

from .ledger import Ledger, _digest

ROOT = Path(__file__).resolve().parent.parent
ANCHORS = ROOT / "anchors" / "ledger_anchors.jsonl"


PUBLISHED_ANCHORS_URL = "https://raw.githubusercontent.com/nayana3333/trustchain/main/anchors/ledger_anchors.jsonl"


def canonical(entry):
    """The exact text an entry's hash covers (the same bytes trustchain.ledger hashes)."""
    body = {k: entry[k] for k in ("index", "type", "month", "payload", "prev_hash")}
    return json.dumps(body, sort_keys=True, default=str)


def export_text(ledger):
    """The ledger exactly as hashed, one entry per line: '<hash> <canonical text>'. Anyone can re-compute every
    hash from these bytes with any SHA-256 tool, without trusting the server that produced them."""
    return "\n".join(f"{e['hash']} {canonical(e)}" for e in ledger.entries) + "\n"


def load_anchors(path=ANCHORS):
    p = Path(path)
    if not p.exists():
        return []
    return [json.loads(line) for line in p.read_text().splitlines() if line.strip()]


def make_anchor(ledger):
    v = ledger.verify()
    if not v["valid"]:
        raise ValueError(f"The ledger is broken at entry {v['broken_at']}; refusing to anchor it.")
    last = ledger.entries[-1]
    return {"index": last["index"], "hash": last["hash"], "entries": len(ledger.entries),
            "anchored_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds")}


def check(ledger, anchors):
    """Chain check plus anchor check. Returns which anchors still match the ledger."""
    chain = ledger.verify()
    results = []
    for a in anchors:
        i = a["index"]
        if i >= len(ledger.entries):
            results.append({**a, "matches": False, "why": "the ledger is shorter than when it was anchored"})
        elif ledger.entries[i]["hash"] != a["hash"]:
            results.append({**a, "matches": False, "why": f"entry #{i} no longer has the published hash"})
        else:
            results.append({**a, "matches": True, "why": None})
    if not chain["valid"]:
        assurance = "broken: the chain itself does not verify"
    elif not results:
        assurance = "chain only: no outside copy of the hash was available, so a full rewrite would not be detected"
    elif all(r["matches"] for r in results):
        assurance = "chain and outside copy: the chain verifies and matches every published hash"
    else:
        assurance = "rewritten: the chain is consistent but no longer matches a published hash"
    ok = chain["valid"] and bool(results) and all(r["matches"] for r in results)
    return {"valid": ok, "assurance": assurance, "chain": chain, "anchors": results, "anchors_checked": len(results)}


def rewrite_chain(ledger, index, field, value):
    """What an insider with full control could do: edit one entry and recompute every hash after it.
    Works on a copy; the input ledger is not changed."""
    led = Ledger()
    led.entries = [dict(e) for e in ledger.entries]
    e = led.entries[index]
    e["payload"] = dict(e["payload"])
    before = e["payload"].get(field)
    e["payload"][field] = value
    prev = led.entries[index - 1]["hash"] if index else "0" * 64
    for e in led.entries[index:]:
        e["prev_hash"] = prev
        e["hash"] = _digest(e)
        prev = e["hash"]
    return led, before


def main():
    led = Ledger.load(ROOT / "results" / "ledger.jsonl")
    anchors = load_anchors()
    a = make_anchor(led)
    if anchors and anchors[-1]["index"] == a["index"] and anchors[-1]["hash"] == a["hash"]:
        print("Already anchored:", a["index"], a["hash"])
        return
    ANCHORS.parent.mkdir(exist_ok=True)
    with ANCHORS.open("a") as fh:
        fh.write(json.dumps(a) + "\n")
    print("Anchored entry", a["index"], a["hash"])


if __name__ == "__main__":
    main()
