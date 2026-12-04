"""Verify the TrustChain ledger without trusting the server or this repository's code.

Standard library only. It downloads the ledger exactly as hashed (or reads a local copy), re-computes every SHA-256
fingerprint, checks that each entry points to the one before it, and compares the result with the fingerprint
published in the public Git history (anchors/ledger_anchors.jsonl).

    python scripts/verify_ledger.py                                  # the live demo + the hash published on GitHub
    python scripts/verify_ledger.py --export saved_export.txt         # a saved copy of /api/ledger/export
    python scripts/verify_ledger.py --anchors anchors/ledger_anchors.jsonl   # anchors from a local clone
"""

import argparse
import hashlib
import json
import sys
import urllib.request

LIVE = "https://trustchain-nv05.onrender.com/api/ledger/export"
PUBLISHED = "https://raw.githubusercontent.com/nayana3333/trustchain/main/anchors/ledger_anchors.jsonl"


def fetch(url):
    with urllib.request.urlopen(url, timeout=120) as r:
        return r.read().decode("utf-8")


def verify(text):
    prev, hashes = "0" * 64, []
    for i, line in enumerate(l for l in text.splitlines() if l.strip()):
        claimed, _, body = line.partition(" ")
        if hashlib.sha256(body.encode("utf-8")).hexdigest() != claimed:
            return hashes, f"entry #{i}: its text does not match its fingerprint"
        entry = json.loads(body)
        if entry["index"] != i or entry["prev_hash"] != prev:
            return hashes, f"entry #{i}: it does not point to entry #{i - 1}"
        hashes.append(claimed)
        prev = claimed
    return hashes, None


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--export", help="a saved ledger export (default: download from the live demo)")
    ap.add_argument("--url", default=LIVE, help="where to download the export from")
    ap.add_argument("--anchors", help="a local anchors file (default: download from GitHub)")
    a = ap.parse_args()

    text = open(a.export, encoding="utf-8").read() if a.export else fetch(a.url)
    hashes, problem = verify(text)
    if problem:
        print(f"BROKEN: {problem}. Checked {len(hashes)} entries before it.")
        return 1
    print(f"Chain: all {len(hashes)} fingerprints re-computed and linked.")

    try:
        raw = open(a.anchors, encoding="utf-8").read() if a.anchors else fetch(PUBLISHED)
    except OSError as e:
        print(f"Could not read the published fingerprints ({e}). The chain is consistent, but a full rewrite would not be caught.")
        return 2
    anchors = [json.loads(l) for l in raw.splitlines() if l.strip()]
    ok = True
    for anc in anchors:
        i, h = anc["index"], anc["hash"]
        if i >= len(hashes):
            print(f"Entry #{i}: published {h[:16]}..., but the ledger now has only {len(hashes)} entries.")
            ok = False
        elif hashes[i] != h:
            print(f"Entry #{i}: published {h[:16]}..., ledger has {hashes[i][:16]}... -> history was rewritten.")
            ok = False
        else:
            print(f"Entry #{i}: matches the fingerprint published on {anc.get('anchored_at_utc', '?')} ({h[:16]}...).")
    print("VERIFIED: chain and published fingerprint agree." if ok else "NOT VERIFIED.")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
