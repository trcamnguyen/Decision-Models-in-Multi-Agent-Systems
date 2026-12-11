"""A1 - Laya typed-decisions, local CPU, `choice` question, argmax.

Also provides the Laya tokenizer measurements used for the shared 1,024-token budget and the
card-placement rule (measure_inputs.py). Fail-closed: if any part of the question, an option or
the state would be cut, the model is not called and the decision is `input_truncated`.
"""
from __future__ import annotations

import importlib.metadata
import os
import time
import warnings

from router_input import QUESTION_NAME, RouterInput
from .base import Decision

OPTION_TOKEN_CAP = 48      # laya.common.build_head truncates every rendered option at 48 tokens


def load_agent(spec: dict):
    if importlib.metadata.version("laya") != spec["sdk_version"]:
        raise SystemExit(f"laya {importlib.metadata.version('laya')} != pinned {spec['sdk_version']}")
    import laya
    kwargs = dict(device=spec["device"], revision=spec["revision"], backend="eager", fast=False, compile=False, vegaml=False)
    if os.name == "nt":
        # Windows CPU torch can crash in ModernBERT's throwaway weight init; Laya overwrites every
        # parameter from a strict checkpoint right after, so skip it for this one load only.
        import transformers.modeling_utils as mu
        original = mu.PreTrainedModel.initialize_weights
        mu.PreTrainedModel.initialize_weights = lambda self: None
        try:
            agent = laya.load(spec["model"], **kwargs)
        finally:
            mu.PreTrainedModel.initialize_weights = original
    else:
        agent = laya.load(spec["model"], **kwargs)
    if getattr(agent, "revision", spec["revision"]) != spec["revision"]:
        raise SystemExit(f"Laya revision mismatch: {agent.revision}")
    warnings.filterwarnings("error", message="Warning: GPU memory exceeded during inference.*", category=RuntimeWarning)
    agent.amp_enabled = False
    return agent


def question(inp: RouterInput) -> dict:
    return {"t": "choice", "ins": inp.question, "crit": {k: inp.options[k] for k in inp.order}}


def measure(agent, inp: RouterInput, max_len: int, head_max_len: int) -> dict:
    """Exact SDK rendering of this input, and whether anything would be cut."""
    from laya.common import build_head, build_sequence, render_options
    tok = agent.tok
    q = question(inp)
    enc = lambda text: tok(text.replace(tok.mask_token, " "), add_special_tokens=False)["input_ids"]  # noqa: E731
    head, markers, _ = build_head(tok, q, head_max_len)
    instruction_cut = head[1:markers[0] - 1] != enc("choice question: " + inp.question)
    option_lens, options_cut = [], []
    for i, rendered in enumerate(render_options(q)):
        full = enc(" " + rendered)
        end = markers[i + 1] if i + 1 < len(markers) else len(head) - 1
        option_lens.append(len(full))
        options_cut.append(head[markers[i] + 1:end] != full)
    ids, _, trunc = build_sequence(tok, inp.state, q, max_len, head_max_len, return_truncation_stats=True)
    return {
        "head_len": len(head), "option_lens": option_lens, "options_text_len": sum(option_lens),
        "instruction_cut": instruction_cut, "options_cut": options_cut, "any_option_cut": any(options_cut),
        "state_tokens": trunc["state_tokens"], "state_tokens_dropped": trunc["state_tokens_dropped"],
        "total_len": len(head) + trunc["state_tokens"] + 1, "rendered_len": len(ids),
    }


def count_tokens(agent, text: str) -> int:
    tok = agent.tok
    return len(tok(text.replace(tok.mask_token, " "), add_special_tokens=False)["input_ids"])


class LayaRouter:
    def __init__(self, router_id: str, spec: dict, config: dict):
        self.router_id, self.spec = router_id, spec
        self.max_len, self.head_max_len = config["token_budget"]["max_len"], config["token_budget"]["head_max_len"]
        self.agent = load_agent(spec)

    def decide(self, inp: RouterInput) -> Decision:
        m = measure(self.agent, inp, self.max_len, self.head_max_len)
        meta = {"laya_measure": {k: v for k, v in m.items() if k != "options_cut"}}
        if m["instruction_cut"] or m["any_option_cut"] or m["state_tokens_dropped"]:
            return Decision(None, "choice_argmax", error_type="input_truncated", in_tokens=m["rendered_len"],
                            out_tokens=0, model_version=self.spec["revision"], extra=meta)
        questions = {QUESTION_NAME: {"type": "choice", "instructions": inp.question,
                                     "criteria": {k: inp.options[k] for k in inp.order}}}
        fallbacks = getattr(self.agent, "cpu_fallback_count", 0) or 0
        started = time.perf_counter()
        raw = self.agent.predict(inp.state, questions, max_len=self.max_len, head_max_len=self.head_max_len)
        latency = time.perf_counter() - started
        answer = (raw.get("answers") or {}).get(QUESTION_NAME) or {}
        usage = raw.get("usage") or {}
        d = Decision(answer.get("choice"), "choice_argmax", probs=answer.get("probabilities"),
                     confidence=answer.get("answer_confidence"), in_tokens=m["rendered_len"], out_tokens=0,
                     latency_s=latency, model_version=self.spec["revision"], extra=meta,
                     request={"state": inp.state, "questions": questions, "max_len": self.max_len,
                              "head_max_len": self.head_max_len}, response=raw)
        if usage.get("truncated"):
            d.error_type = "input_truncated"
        elif (getattr(self.agent, "cpu_fallback_count", 0) or 0) != fallbacks:
            d.error_type = "transport"            # hidden second inference: never accepted
        elif answer.get("type") == "refusal":
            d.error_type = "refusal"
        elif answer.get("type") != "choice":
            d.error_type = "parse"
        return d
