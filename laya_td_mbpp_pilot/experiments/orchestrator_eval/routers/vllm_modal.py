"""A6 (constrained log-prob over the 4 ids) and A8 (free-form + parse) with Qwen2.5-7B-Instruct on Modal.

Batch adapter: one Modal container serves every input of a run (the model is loaded once), but
each input is still a separate request with its own latency (see modal_eval.qwen_route).
"""
from __future__ import annotations

import re

import data
from router_input import RouterInput
from .base import Decision

ID_PATTERN = re.compile(r"W_[A-Z]")


def parse_freeform(text: str, options: tuple[str, ...]) -> str | None:
    """Valid only if the text names exactly one distinct option id; otherwise unparseable (counted wrong)."""
    found = {m for m in ID_PATTERN.findall(text) if m in options}
    return found.pop() if len(found) == 1 else None


class VLLMModalRouter:
    def __init__(self, router_id: str, spec: dict):
        self.router_id, self.spec = router_id, spec
        self.mode = spec["mode"]                       # constrained | freeform
        self.last_meta: dict = {}

    def decide(self, inp: RouterInput) -> Decision:
        return self.decide_batch([inp])[0]

    def decide_batch(self, inputs: list[RouterInput]) -> list[Decision]:
        import modal
        from modal_eval import app, qwen_route
        items = [{"key": i, "prompt_text": inp.prompt_text()} for i, inp in enumerate(inputs)]
        with modal.enable_output(), app.run():
            out = qwen_route.remote(self.spec["model"], items, list(data.pool()), [self.mode],
                                    self.spec.get("max_new_tokens", 16))
        self.last_meta = out["meta"]
        return [self._decision(inp, r) for inp, r in zip(inputs, out["results"])]

    def _decision(self, inp: RouterInput, r: dict) -> Decision:
        version = f"{self.spec['model']}@{self.spec['revision']}"
        request = {"prompt_text": inp.prompt_text(), "mode": self.mode}
        if self.mode == "constrained":
            c = r["constrained"]
            # Scoring generates nothing: out_tokens = 0; the 4 scored id continuations are logged in extra.
            scored = sum(len(t) for t in self.last_meta["option_tokens"].values())
            return Decision(None, "logprob_4ids", probs=c["probs"], in_tokens=r["prompt_tokens"], out_tokens=0,
                            latency_s=c["latency_s"], model_version=version,
                            extra={"seq_logprobs": c["seq_logprobs"], "scored_id_tokens": scored},
                            request=request, response=r)
        f = r["freeform"]
        choice = parse_freeform(f["text"], inp.order)
        return Decision(choice, "freeform_parse", error_type=None if choice else "parse", in_tokens=r["prompt_tokens"],
                        out_tokens=f["out_tokens"], latency_s=f["latency_s"], model_version=version,
                        extra={"text": f["text"], "finish_reason": f["finish_reason"]}, request=request, response=r)
