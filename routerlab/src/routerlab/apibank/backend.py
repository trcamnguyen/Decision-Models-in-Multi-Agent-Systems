"""OpenRouter transport. Log usage for every response before interpreting it."""
import json
import os
import time
import urllib.request
from urllib.error import URLError

from ..config import DecisionModelConfig
from ..decision_models import build_decision_adapter, DecisionHTTPError, post_json
from .workflow import ROUTE, SCREEN

EXPERT = "qwen/qwen3.5-9b"
REVIEWER = "deepseek/deepseek-v4.1-flash-1214"
JEV = "typesafe/jev-1.13"


def headers():
    return {"Authorization": "Bearer " + os.environ["OPENROUTER_API_KEY"]}


def balance():
    req = urllib.request.Request("https://openrouter.ai/api/v1/credits", headers=headers())
    with urllib.request.urlopen(req, timeout=20) as response:
        data = json.load(response)["data"]
    return data["total_credits"] - data["total_usage"]


class Backend:
    def __init__(self, guard):
        self.events = []
        self.guard = guard
        model = DecisionModelConfig(name="jev", provider="openrouter", checkpoint=JEV,
                                    context_limit=32768, timeout_seconds=45)
        self.adapters = {c.name: build_decision_adapter(model, contract=c)[1] for c in (ROUTE, SCREEN)}

    def request(self, kind, state, fn):
        start = time.monotonic()
        event = dict(kind=kind, state=state)
        self.events.append(event)
        for attempt in range(1, 4):
            self.guard()
            event["attempts"] = attempt
            try:
                response = fn()
                break
            except (DecisionHTTPError, URLError, TimeoutError, ConnectionError) as exc:
                if attempt == 3 or getattr(exc, "status", 500) not in (408, 429, 500, 502, 503, 504):
                    raise
                time.sleep(2 ** (attempt - 1))
        raw = response if isinstance(response, dict) else response.raw
        u = raw.get("usage") or {}
        event.update(seconds=time.monotonic() - start, model=raw.get("model"), provider=raw.get("provider"),
                     request_id=raw.get("id"), input=u.get("prompt_tokens", u.get("input_tokens")),
                     output=u.get("completion_tokens", u.get("output_tokens")),
                     usd=u.get("cost", u.get("cost_usd")))
        return response

    def decide(self, contract, state):
        a = self.request(contract.name, state, lambda: self.adapters[contract.name].decide(state))
        self.events[-1].update(choice=a.choice, confidence=a.confidence, metadata=a.metadata,
                               probabilities=a.probabilities)
        if (a.metadata.get("refusal") or a.metadata.get("input_truncated") or
                a.metadata.get("state_tokens_dropped") or a.choice not in dict(contract.options)):
            raise ValueError("Incomplete Jev decision")
        return a.choice

    def generate(self, role, prompt, state):
        model = REVIEWER if role == "review" else EXPERT
        body = dict(model=model, temperature=0, max_tokens=512, reasoning={"enabled": False},
                    messages=[dict(role="system", content=prompt),
                              dict(role="user", content=json.dumps(state, ensure_ascii=False))])
        if role == "review":
            body["response_format"] = {"type": "json_object"}
        result = self.request(role, state, lambda: post_json(
            "https://openrouter.ai/api/v1/chat/completions", body, headers(), 90))
        choice = result["choices"][0]
        raw = choice["message"].get("content") or ""
        self.events[-1].update(prompt=prompt, raw=raw, finish=choice.get("finish_reason"))
        if result.get("model") != model or choice.get("finish_reason") == "error":
            raise ValueError(f"Unexpected generation from {result.get('model')}")
        return raw
