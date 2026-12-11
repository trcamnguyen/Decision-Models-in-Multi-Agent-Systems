"""Normalised router output, output validation and transport-only retry (spec rules 5, 8, 9)."""
from __future__ import annotations

import json
import math
import os
import socket
import time
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from typing import Any, Protocol

import data
from router_input import RouterInput

# error_type values. Every one of them counts as a wrong decision; none is retried.
ERRORS = ("parse", "refusal", "missing_option", "invalid_choice", "bad_probabilities",
          "input_truncated", "transport", "reasoning_present")
RETRY_STATUS = {429, 500, 502, 503, 504}
BACKOFF_S = (2, 8, 30)            # at most 3 transport retries
PROB_TOLERANCE = 1e-3


@dataclass
class Decision:
    """What every adapter returns. `choice` is None exactly when `error_type` is set."""
    choice: str | None
    method: str                                   # e.g. "choice_argmax", "logprob_4ids", "freeform_parse"
    probs: dict[str, float] | None = None
    confidence: float | None = None
    error_type: str | None = None
    in_tokens: int | None = None                  # as reported by the router's own API/tokenizer
    out_tokens: int | None = None
    reasoning_tokens: int | None = None
    usd: float | None = None                      # only when the API reports it
    latency_s: float | None = None
    retries: int = 0
    model_version: str | None = None              # resolved model/revision reported by the router
    extra: dict[str, Any] = field(default_factory=dict)
    request: Any = None                           # kept for fixtures only, never written to the decision log
    response: Any = None


class Router(Protocol):
    router_id: str
    def decide(self, inp: RouterInput) -> Decision: ...


def finalize(decision: Decision, inp: RouterInput) -> Decision:
    """Validate probabilities and set choice = argmax over the 4 options (fixed tie-break: canonical order)."""
    if decision.error_type:
        decision.choice = None
        return decision
    probs = decision.probs
    if probs is not None:
        values = list(probs.values())
        if set(probs) != set(inp.order):
            return _fail(decision, "missing_option")
        if any(not isinstance(v, (int, float)) or not math.isfinite(v) or v < 0 for v in values) \
                or abs(sum(values) - 1) > PROB_TOLERANCE:
            return _fail(decision, "bad_probabilities")
        top = max(values)
        winners = [w for w in data.pool() if probs[w] == top]
        decision.extra["prob_tie"] = len(winners) > 1
        api_choice = decision.choice
        # Reported probabilities may be rounded (Laya: 4 decimals); on a tie the model's own
        # choice, made on unrounded values, wins if it is among the tied options.
        decision.choice = api_choice if api_choice in winners else winners[0]
        if api_choice is not None and api_choice != decision.choice:
            decision.extra["api_choice_differs_from_argmax"] = api_choice
    elif decision.choice not in inp.order:
        return _fail(decision, "invalid_choice")
    return decision


def _fail(decision: Decision, error: str) -> Decision:
    decision.error_type, decision.choice = error, None
    return decision


class TransportError(RuntimeError):
    pass


def api_key(env: str) -> str:
    key = os.environ.get(env, "")
    if not key:
        raise SystemExit(f"environment variable {env} is not set")
    return key


def http_json(method: str, url: str, payload: dict | None, headers: dict, timeout: float = 60) -> tuple[Any, int, float]:
    """One JSON request with retry on 429/5xx/network timeouts only.

    Returns (body, retries, latency of the final successful attempt in seconds).
    Any other HTTP error is returned as {"_http_error": status, "body": ...} and NOT retried.
    """
    body = None if payload is None else json.dumps(payload, ensure_ascii=False).encode("utf-8")
    req_headers = {"Content-Type": "application/json", **headers}
    retries = 0
    while True:
        started = time.perf_counter()
        try:
            request = urllib.request.Request(url, data=body, headers=req_headers, method=method)
            with urllib.request.urlopen(request, timeout=timeout) as response:
                raw = response.read().decode("utf-8")
            return json.loads(raw), retries, time.perf_counter() - started
        except urllib.error.HTTPError as exc:
            text = exc.read().decode("utf-8", errors="replace")
            if exc.code not in RETRY_STATUS:
                return {"_http_error": exc.code, "body": text[:2000]}, retries, time.perf_counter() - started
            reason = f"HTTP {exc.code}"
        except (urllib.error.URLError, socket.timeout, TimeoutError, ConnectionError) as exc:
            reason = type(exc).__name__
        if retries >= len(BACKOFF_S):
            raise TransportError(f"{reason} after {retries} retries")
        time.sleep(BACKOFF_S[retries])
        retries += 1
