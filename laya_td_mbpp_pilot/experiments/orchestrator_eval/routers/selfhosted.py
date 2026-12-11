"""A2 Drex v1.5 and A3 PPLX decider, self-hosted on Modal with each repo's own inference code.

Batch adapters: one container scores every input of a session (the model is loaded once), each input
as its own request with its own latency (modal_decision.py).
"""
from __future__ import annotations

from router_input import QUESTION_NAME, RouterInput
from .base import Decision
from .systemone import _num, parse_body, parse_probabilities


def _run_session(fn_name: str, items: list[dict]) -> dict:
    import modal
    import modal_decision
    with modal.enable_output(), modal_decision.app.run():
        return getattr(modal_decision, fn_name).remote(items)


class DrexModalRouter:
    """Same System One payload as the hosted adapter; scored by kev `inference.decide`."""

    def __init__(self, router_id: str, spec: dict):
        self.router_id, self.spec = router_id, spec
        self.last_meta: dict = {}

    def payload(self, inp: RouterInput) -> dict:
        return {"model": self.spec["model"], "state": inp.state,
                "questions": {QUESTION_NAME: {"type": "choice", "instructions": inp.question,
                                              "criteria": {k: inp.options[k] for k in inp.order}}}}

    def decide_batch(self, inputs: list[RouterInput]) -> list[Decision]:
        out = _run_session("drex_route", [{"key": i, "payload": self.payload(inp)} for i, inp in enumerate(inputs)])
        self.last_meta = out["meta"]
        version = f"{self.spec['model']}@{self.spec['revision']}"
        decisions = []
        for inp, r in zip(inputs, out["results"]):
            d = Decision(None, "choice_argmax", latency_s=r["latency_s"], request=self.payload(inp), response=r)
            if r["error"]:
                d.error_type = "input_truncated" if "ContextOverflow" in r["error"] else "parse"
                d.extra["server_error"] = r["error"]
            else:
                parse_body(d, r["result"])
                d.extra["server_latency_ms"] = r["result"].get("latency_ms")
            d.model_version = version
            decisions.append(d)
        return decisions


def pplx_options(inp: RouterInput) -> dict[str, str]:
    """PPLX shows only letter codes + descriptions (the option names never reach the model).
    With the cards in the state the descriptions are empty, so the worker id is passed as the
    description: PPLX then sees "A: W_A", the same information Laya and Drex render for an empty
    description (the bare option name). Interface fix, see CHANGELOG."""
    return {k: (inp.options[k] or k) for k in inp.order}


class PPLXModalRouter:
    def __init__(self, router_id: str, spec: dict):
        self.router_id, self.spec = router_id, spec
        self.last_meta: dict = {}

    def row(self, inp: RouterInput) -> dict:
        return {"state": inp.state, "question": {"type": "choice", "instructions": inp.question, "criteria": pplx_options(inp)}}

    def decide_batch(self, inputs: list[RouterInput]) -> list[Decision]:
        out = _run_session("pplx_route", [{"key": i, "row": self.row(inp)} for i, inp in enumerate(inputs)])
        self.last_meta = out["meta"]
        version = f"{self.spec['model']}@{self.spec['revision']}"
        decisions = []
        for inp, r in zip(inputs, out["results"]):
            d = Decision(None, "choice_argmax", latency_s=r["latency_s"], model_version=version,
                         request=self.row(inp), response=r)
            if r["error"]:
                d.error_type = "input_truncated" if "token limit" in r["error"] else "parse"
                d.extra["server_error"] = r["error"]
            else:
                a = r["result"]["answer"]
                d.choice, d.probs = a.get("choice"), parse_probabilities(a.get("probabilities"))
                d.confidence = _num(a.get("confidence"))
                d.in_tokens, d.out_tokens = r["result"]["input_tokens"], 0
            decisions.append(d)
        return decisions
