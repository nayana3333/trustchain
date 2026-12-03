"""Small LLM client for Groq's OpenAI-compatible API, with token, latency and cost
accounting and a record/replay cache.

* live   - call the API (needs GROQ_API_KEY), and save each exchange to the cache
* replay - answer only from the cache; used by tests, the hosted demo and anyone
           without a key, so recorded runs can be inspected exactly
"""

import hashlib
import contextlib
import contextvars
import json
import os
import threading
import time
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parent.parent
CACHE = ROOT / "results" / "llm_cache.jsonl"
ENDPOINT = "https://api.groq.com/openai/v1/chat/completions"

# USD per million tokens (input, output). Groq list prices; override with LLM_PRICES='{"model":[in,out]}'.
PRICES = {"openai/gpt-oss-20b": (0.075, 0.30), "openai/gpt-oss-120b": (0.15, 0.60),
          "llama-3.1-8b-instant": (0.05, 0.08), "llama-3.3-70b-versatile": (0.59, 0.79)}
PRICES.update({k: tuple(v) for k, v in json.loads(os.getenv("LLM_PRICES", "{}")).items()})
READER_MODEL = os.getenv("READER_MODEL", "openai/gpt-oss-20b")
AGENT_MODEL = os.getenv("AGENT_MODEL", "openai/gpt-oss-120b")

_lock = threading.Lock()
_cache = None


class LLMUnavailable(RuntimeError):
    pass


_load_lock = threading.Lock()


def _key(body):
    return hashlib.sha256(json.dumps(body, sort_keys=True).encode()).hexdigest()


def _load():
    """Load the recorded calls once. Built fully before it is published, under a lock, so the parallel document
    readers of the first request after a restart never see a half-loaded cache."""
    global _cache
    if _cache is None:
        with _load_lock:
            if _cache is None:
                loaded = {}
                if CACHE.exists():
                    for line in CACHE.read_text(encoding="utf-8").splitlines():
                        if line.strip():
                            e = json.loads(line)
                            loaded[e["key"]] = e
                _cache = loaded
    return _cache


def cost(model, usage):
    pin, pout = PRICES.get(model, (0.0, 0.0))
    return (usage.get("prompt_tokens", 0) * pin + usage.get("completion_tokens", 0) * pout) / 1e6


def mode():
    m = os.getenv("LLM_MODE")
    if m:
        return m
    return "live" if os.getenv("GROQ_API_KEY") else "replay"


_budget = contextvars.ContextVar("llm_wait_budget", default=None)


@contextlib.contextmanager
def interactive(max_wait_s=12):
    """Inside this block, give up on rate limits after about max_wait_s seconds of waiting
    (used for requests a person is waiting on; evaluation scripts wait as long as needed)."""
    tok = _budget.set(max_wait_s)
    try:
        yield
    finally:
        _budget.reset(tok)


def chat(messages, model=None, json_mode=False, temperature=0.0, max_tokens=1200, reasoning_effort="low", tools=None):
    """Return {'text', 'tool_calls', 'usage', 'latency_ms', 'model', 'cost_usd', 'origin'}."""
    model = model or READER_MODEL
    body = {"model": model, "messages": messages, "temperature": temperature, "max_completion_tokens": max_tokens}
    if tools:
        body["tools"] = tools
        body["tool_choice"] = "auto"
    if json_mode:
        body["response_format"] = {"type": "json_object"}
    if reasoning_effort and model.startswith("openai/gpt-oss"):
        body["reasoning_effort"] = reasoning_effort
    k = _key(body)
    cache = _load()
    if k in cache:   # deterministic (temperature 0): an identical earlier call is replayed, live or not
        return {**cache[k]["result"], "origin": "replay"}
    if mode() == "replay":
        raise LLMUnavailable("No recorded answer for this request, and no GROQ_API_KEY is set.")
    key = os.getenv("GROQ_API_KEY")
    if not key:
        raise LLMUnavailable("GROQ_API_KEY is not set.")
    last, waited, budget = None, 0.0, _budget.get()
    for attempt in range(10):
        t0 = time.perf_counter()
        try:
            r = httpx.post(ENDPOINT, headers={"Authorization": f"Bearer {key}"}, json=body, timeout=60)
            if r.status_code == 429:   # free-tier rate limit: wait as long as Groq asks, then retry
                wait = float(r.headers.get("retry-after") or (3 + 4 * attempt))
                if budget is not None and waited + wait > budget:   # a person is waiting: give up quickly
                    raise LLMUnavailable("The LLM provider is rate-limiting requests right now.")
                print(f"  rate limited, waiting {wait:.0f}s", flush=True)
                time.sleep(min(wait, 65) + 0.5)
                waited += min(wait, 65) + 0.5
                last = "rate limited"
                continue
            r.raise_for_status()
            data = r.json()
            msg = data["choices"][0]["message"]
            text = msg.get("content") or ""
            calls = [{"id": c["id"], "name": c["function"]["name"], "arguments": c["function"].get("arguments") or "{}"}
                     for c in msg.get("tool_calls") or []]
            usage = data.get("usage", {})
            result = {"text": text, "tool_calls": calls, "usage": {k2: usage.get(k2, 0) for k2 in ("prompt_tokens", "completion_tokens", "total_tokens")},
                      "latency_ms": round((time.perf_counter() - t0) * 1000, 1), "model": model,
                      "cost_usd": round(cost(model, usage), 7)}
            with _lock:
                # On a public server (LLM_CACHE_WRITE=0) new calls are kept in memory only, and only a bounded
                # number of them, so visitors' documents are never written to disk and the cache cannot grow forever.
                if os.getenv("LLM_CACHE_WRITE", "1") != "0":
                    cache[k] = {"key": k, "result": result}
                    CACHE.parent.mkdir(exist_ok=True)
                    with CACHE.open("a", encoding="utf-8") as fh:
                        fh.write(json.dumps({"key": k, "result": result}) + "\n")
                elif len(cache) < 20000:
                    cache[k] = {"key": k, "result": result}
            return {**result, "origin": "live"}
        except httpx.HTTPStatusError as exc:
            last = f"HTTP {exc.response.status_code}: {exc.response.text[:200]}"
            if exc.response.status_code in (400, 401, 403, 404):
                break
        except httpx.RequestError as exc:
            last = type(exc).__name__
            time.sleep(1 + attempt)
    raise LLMUnavailable(f"Groq call failed: {last}")
