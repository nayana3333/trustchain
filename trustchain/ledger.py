"""Tamper-evident audit ledger. Every decision, outcome, reliability change and
threshold change is appended as a JSON entry whose hash covers the previous entry.
Editing any past entry breaks every hash after it, and verify() reports where."""

import hashlib
import json
from pathlib import Path


def _digest(entry):
    body = {k: entry[k] for k in ("index", "type", "month", "payload", "prev_hash")}
    return hashlib.sha256(json.dumps(body, sort_keys=True, default=str).encode()).hexdigest()


class Ledger:
    def __init__(self):
        self.entries = []

    def append(self, kind, month, payload):
        prev = self.entries[-1]["hash"] if self.entries else "0" * 64
        entry = {"index": len(self.entries), "type": kind, "month": month, "payload": payload, "prev_hash": prev}
        entry["hash"] = _digest(entry)
        self.entries.append(entry)
        return entry

    def verify(self):
        prev = "0" * 64
        for e in self.entries:
            if e["prev_hash"] != prev or _digest(e) != e["hash"]:
                return {"valid": False, "broken_at": e["index"], "entries": len(self.entries)}
            prev = e["hash"]
        return {"valid": True, "broken_at": None, "entries": len(self.entries),
                "head": prev}

    def find(self, kind=None, **match):
        out = []
        for e in self.entries:
            if kind and e["type"] != kind:
                continue
            if all(e["payload"].get(k) == v for k, v in match.items()):
                out.append(e)
        return out

    def save(self, path):
        Path(path).write_text("\n".join(json.dumps(e, default=str) for e in self.entries))

    @classmethod
    def load(cls, path):
        led = cls()
        led.entries = [json.loads(line) for line in Path(path).read_text().splitlines() if line.strip()]
        return led
