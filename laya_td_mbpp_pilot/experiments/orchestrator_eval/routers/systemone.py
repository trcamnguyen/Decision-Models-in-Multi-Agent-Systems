"""System One wire adapter (A2 Drex, A3 PPLX decider, A4 Jev): `state` + named `questions` of type `choice`.

Payload/parse follow routerlab.decision_models (branch laya_v7_work), reduced to one choice question.
"""
from __future__ import annotations

from router_input import QUESTION_NAME, RouterInput
from .base import Decision, TransportError, api_key, http_json


def _num(x):
    return float(x) if isinstance(x, (int, float)) and not isinstance(x, bool) else None


def parse_probabilities(value) -> dict[str, float] | None:
    if isinstance(value, dict):
        return {str(k): float(v) for k, v in value.items()}
    if isinstance(value, list):                     # [{"value"|"label": .., "probability": ..}]
        out = {str(i.get("value", i.get("label"))): float(i["probability"])
               for i in value if isinstance(i, dict) and i.get("probability") is not None}
        return out or None
    return None


class SystemOneRouter:
    def __init__(self, router_id: str, spec: dict):
        self.router_id, self.spec = router_id, spec
        if "TBD" in str(spec.get("base_url")) or "TBD" in str(spec.get("model")):
            raise SystemExit(f"{router_id}: endpoint/model not pinned yet in configs/orchestrators.yaml")
        self.key = api_key(spec["api_key_env"])

    def payload(self, inp: RouterInput) -> dict:
        return {"model": self.spec["model"], "state": inp.state,
                "questions": {QUESTION_NAME: {"type": "choice", "instructions": inp.question,
                                              "criteria": {k: inp.options[k] for k in inp.order}}}}

    def decide(self, inp: RouterInput) -> Decision:
        payload = self.payload(inp)
        try:
            body, retries, latency = http_json("POST", self.spec["base_url"], payload,
                                               {"Authorization": f"Bearer {self.key}"})
        except TransportError as exc:
            return Decision(None, "choice_argmax", error_type="transport", retries=3,
                            extra={"transport_error": str(exc)}, request=payload)
        d = Decision(None, "choice_argmax", retries=retries, latency_s=latency, request=payload, response=body)
        if "_http_error" in body:
            d.error_type = "parse"
            d.extra["http_error"] = body["_http_error"]
            return d
        return parse_body(d, body)


def parse_body(d: Decision, body: dict) -> Decision:
    """Fill a Decision from a System One response body (hosted APIs and the self-hosted Drex server code)."""
    usage = body.get("usage") or {}
    d.in_tokens = usage.get("input_tokens", usage.get("prompt_tokens"))
    d.out_tokens = usage.get("output_tokens", usage.get("completion_tokens"))
    d.reasoning_tokens = (usage.get("completion_tokens_details") or {}).get("reasoning_tokens")
    d.usd = _num(usage.get("cost", usage.get("cost_usd")))
    d.model_version = body.get("model")
    answer = (body.get("answers") or {}).get(QUESTION_NAME)
    if not isinstance(answer, dict):
        d.error_type = "parse"
        return d
    if answer.get("type") == "refusal":
        d.error_type = "refusal"
        return d
    d.choice = str(answer["choice"]).strip() if answer.get("choice") is not None else None
    d.probs = parse_probabilities(answer.get("probabilities"))
    d.confidence = _num(answer.get("answer_confidence", answer.get("confidence")))
    if d.choice is None and d.probs is None:
        d.error_type = "parse"
    return d
