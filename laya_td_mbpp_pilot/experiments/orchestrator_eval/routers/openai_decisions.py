"""OpenAI Decisions adapter (A5 Luna): `input` + `questions`, `choices` with `value`/`description`."""
from __future__ import annotations

from router_input import QUESTION_NAME, RouterInput
from .base import Decision, TransportError, api_key, http_json
from .systemone import _num, parse_probabilities


class OpenAIDecisionsRouter:
    def __init__(self, router_id: str, spec: dict):
        self.router_id, self.spec = router_id, spec
        self.key = api_key(spec["api_key_env"])

    def payload(self, inp: RouterInput) -> dict:
        choices = [{"value": k, **({"description": inp.options[k]} if inp.options[k] else {})} for k in inp.order]
        return {"model": self.spec["model"], "input": inp.state,
                "questions": [{"type": "choice", "name": QUESTION_NAME, "instructions": inp.question, "choices": choices}]}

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
        usage = body.get("usage") or {}
        d.in_tokens, d.out_tokens = usage.get("input_tokens"), usage.get("output_tokens")
        d.reasoning_tokens = (usage.get("output_tokens_details") or {}).get("reasoning_tokens")
        d.model_version = body.get("model")
        answers = body.get("answers")
        answer = answers[0] if isinstance(answers, list) and answers else None
        if isinstance(answers, dict):
            answer = answers.get(QUESTION_NAME)
        if not isinstance(answer, dict):
            d.error_type = "parse"
            return d
        if answer.get("type") == "refusal":
            d.error_type = "refusal"
            return d
        d.choice = str(answer["choice"]).strip() if answer.get("choice") is not None else None
        d.probs = parse_probabilities(answer.get("probabilities"))
        d.confidence = _num(answer.get("confidence"))
        if d.choice is None and d.probs is None:
            d.error_type = "parse"
        return d
