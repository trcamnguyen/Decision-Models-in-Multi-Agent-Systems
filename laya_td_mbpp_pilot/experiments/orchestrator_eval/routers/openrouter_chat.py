"""A7 - Qwen3.8-27B via OpenRouter chat completions, one pinned provider, no fallbacks, reasoning off.

method logprob_4ids (default): greedy decode with top_logprobs. At the first generated position
where the text so far is a common prefix of the option ids (e.g. "" or "W" or "W_"), every
top-logprob token that extends that prefix towards exactly one id contributes its probability to
that id. The shared prefix probability cancels when normalising over the 4 ids, so this is the
sequence probability P(id | prompt) renormalised over the options. An id with no token in the
top_logprobs makes the decision `missing_option` (never imputed).

method json_schema_enum: fallback if the provider returns no logprobs; choice only, no probabilities.
"""
from __future__ import annotations

import json
import math

from router_input import QUESTION_NAME, RouterInput
from .base import Decision, TransportError, api_key, http_json

TOP_LOGPROBS = 20


def option_probs_from_logprobs(content: list[dict], options: tuple[str, ...]) -> tuple[dict | None, dict]:
    prefix = ""
    for pos, entry in enumerate(content):
        p = prefix.lstrip()
        if all(o.startswith(p) for o in options) and len(p) < min(map(len, options)):
            mass = {o: 0.0 for o in options}
            for alt in entry.get("top_logprobs") or []:
                cand = (prefix + alt["token"]).lstrip()
                hits = [o for o in options if (o.startswith(cand) or cand.startswith(o)) and len(cand) > len(p)]
                if len(hits) == 1:
                    mass[hits[0]] += math.exp(alt["logprob"])
            info = {"position": pos, "prefix": p}
            if all(v > 0 for v in mass.values()):
                z = sum(mass.values())
                return {o: v / z for o, v in mass.items()}, info
            if any(v > 0 for v in mass.values()):
                return None, {**info, "missing": [o for o, v in mass.items() if v == 0]}
        prefix += entry.get("token", "")
        if not any(o.startswith(prefix.lstrip()) or prefix.lstrip().startswith(o) for o in options):
            break
    return None, {"position": None}


class OpenRouterChatRouter:
    def __init__(self, router_id: str, spec: dict):
        self.router_id, self.spec = router_id, spec
        if "TBD" in str(spec.get("model")) or "TBD" in str(spec.get("pinned_provider")):
            raise SystemExit(f"{router_id}: model/provider not pinned yet in configs/orchestrators.yaml")
        self.key = api_key(spec["api_key_env"])

    def payload(self, inp: RouterInput) -> dict:
        body = {"model": self.spec["model"], "messages": [{"role": "user", "content": inp.prompt_text()}],
                "temperature": 0, "seed": 2026, "max_tokens": 8,
                "reasoning": {"enabled": False}, "include_reasoning": False, "usage": {"include": True},
                "provider": {"order": [self.spec["pinned_provider"]], "allow_fallbacks": False, "require_parameters": True}}
        if self.spec["method"] == "logprob_4ids":
            body.update({"logprobs": True, "top_logprobs": TOP_LOGPROBS})
        else:
            body["response_format"] = {"type": "json_schema", "json_schema": {"name": "routing", "strict": True, "schema": {
                "type": "object", "additionalProperties": False, "required": [QUESTION_NAME],
                "properties": {QUESTION_NAME: {"type": "string", "enum": list(inp.order)}}}}}
            body["max_tokens"] = 32
        return body

    def decide(self, inp: RouterInput) -> Decision:
        payload, method = self.payload(inp), self.spec["method"]
        try:
            body, retries, latency = http_json("POST", self.spec["base_url"], payload,
                                               {"Authorization": f"Bearer {self.key}"})
        except TransportError as exc:
            return Decision(None, method, error_type="transport", retries=3, extra={"transport_error": str(exc)}, request=payload)
        d = Decision(None, method, retries=retries, latency_s=latency, request=payload, response=body)
        if "_http_error" in body or not body.get("choices"):
            d.error_type = "parse"
            d.extra["http_error"] = body.get("_http_error") or body.get("error")
            return d
        usage = body.get("usage") or {}
        d.in_tokens, d.out_tokens = usage.get("prompt_tokens"), usage.get("completion_tokens")
        d.reasoning_tokens = (usage.get("completion_tokens_details") or {}).get("reasoning_tokens") or 0
        d.usd = usage.get("cost")
        d.model_version = body.get("model")
        d.extra["provider"] = body.get("provider")
        message = body["choices"][0].get("message") or {}
        text = message.get("content") or ""
        d.extra["text"] = text
        if d.reasoning_tokens or message.get("reasoning"):
            d.error_type = "reasoning_present"
            return d
        # The API names only the provider ("Cerebras"), not the pinned variant ("cerebras/fp16").
        if body.get("provider") and body["provider"].lower() != self.spec["pinned_provider"].split("/")[0].lower():
            d.extra["provider_mismatch"] = True
        if method == "logprob_4ids":
            content = ((body["choices"][0].get("logprobs") or {}).get("content")) or []
            probs, info = option_probs_from_logprobs(content, inp.order)
            d.extra["logprob_position"] = info
            if probs is None:
                d.error_type = "missing_option" if info.get("missing") else "parse"
                return d
            d.probs = probs
            stripped = text.strip()
            d.choice = stripped if stripped in inp.order else None
            return d
        try:
            d.choice = json.loads(text)[QUESTION_NAME]
        except (ValueError, KeyError, TypeError):
            d.error_type = "parse"
        return d
