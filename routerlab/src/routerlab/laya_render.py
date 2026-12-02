"""Exact Laya input rendering and truncation detection for protocol v7.

Ported from ``laya_td_mbpp_pilot/src/slm_mas/routers/laya_td.py::LayaRenderer``
(laya 0.4.37). ``routerlab`` does not import ``slm_mas``; the two packages stay
independent. The renderer calls the SDK's own ``laya.common.build_head`` and
``build_sequence`` so the measured sequence is exactly what ``Agent.predict``
encodes, then compares every instruction and option span with its untruncated
tokenization.
"""

from __future__ import annotations

import hashlib
import importlib.metadata
import json
import re
from pathlib import Path
from typing import Any, Mapping, Protocol

from .router_errors import LayaSDKVersionMismatch


LAYA_SDK_VERSION = "0.4.37"
# Shared token gauge for every v7 router (the same pinned checkpoint as the
# Laya router configs); only its tokenizer is loaded for non-Laya routers.
LAYA_GAUGE_CHECKPOINT = "convaiinnovations/laya-typed-decisions"
LAYA_GAUGE_REVISION = "989e28febe5886389496fe13a8036c62b2a20ae0"
QUESTION_TYPE = "choice"


def digest(value: Any) -> str:
    encoded = json.dumps(
        value, ensure_ascii=False, sort_keys=True, separators=(",", ":")
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def require_laya_sdk(expected: str = LAYA_SDK_VERSION) -> str:
    try:
        installed = importlib.metadata.version("laya")
    except importlib.metadata.PackageNotFoundError as exc:
        raise LayaSDKVersionMismatch(f"laya=={expected} is not installed") from exc
    if installed != expected:
        raise LayaSDKVersionMismatch(
            f"protocol v7 rendering is verified against laya=={expected}, found {installed}"
        )
    return installed


class Renderer(Protocol):
    token_count_method: str
    max_len: int
    head_max_len: int

    def count(self, text: str) -> int: ...

    def measure(
        self, view: str, question: str, options: Mapping[str, str]
    ) -> dict[str, Any]: ...


def public_measurement(measured: Mapping[str, Any]) -> dict[str, Any]:
    """Drop the token ids (large) before a measurement goes into a log."""

    return {k: v for k, v in measured.items() if k != "rendered_token_ids"}


class LayaRenderer:
    """Measure a ``(view, question, options)`` triple with the Laya tokenizer."""

    def __init__(self, tokenizer, *, max_len: int, head_max_len: int) -> None:
        self.tok = tokenizer
        self.max_len = int(max_len)
        self.head_max_len = int(head_max_len)
        self.token_count_method = f"laya=={LAYA_SDK_VERSION}:build_sequence"

    @classmethod
    def from_agent(cls, agent, *, max_len: int, head_max_len: int) -> "LayaRenderer":
        return cls(agent.tok, max_len=max_len, head_max_len=head_max_len)

    @classmethod
    def from_pretrained(
        cls,
        checkpoint: str,
        *,
        revision: str | None,
        max_len: int,
        head_max_len: int,
    ) -> "LayaRenderer":
        """Load only the Laya tokenizer (no weights) as the shared token gauge."""

        require_laya_sdk()
        from huggingface_hub import snapshot_download
        from transformers import AutoTokenizer

        root = snapshot_download(
            checkpoint,
            revision=revision,
            allow_patterns=["tokenizer/*", "rl_agent_config.json"],
        )
        tokenizer = AutoTokenizer.from_pretrained(str(Path(root) / "tokenizer"))
        return cls(tokenizer, max_len=max_len, head_max_len=head_max_len)

    def _ids(self, text: str) -> list[int]:
        tok = self.tok
        return list(
            tok(text.replace(tok.mask_token, " "), add_special_tokens=False)["input_ids"]
        )

    def count(self, text: str) -> int:
        return len(self._ids(text))

    def measure(
        self, view: str, question: str, options: Mapping[str, str]
    ) -> dict[str, Any]:
        from laya.common import build_head, build_sequence, render_options

        tok = self.tok
        q = {"t": QUESTION_TYPE, "ins": question, "crit": dict(options)}
        head, markers, stats = build_head(tok, q, self.head_max_len)
        expected_instruction = self._ids(f"{QUESTION_TYPE} question: {question}")
        instruction_truncated = (
            not markers or head[1 : markers[0] - 1] != expected_instruction
        )
        option_tokens: list[int] = []
        option_tokens_kept: list[int] = []
        truncated_options: list[str] = []
        for index, (name, rendered) in enumerate(zip(options, render_options(q))):
            expected = self._ids(" " + rendered)
            option_tokens.append(len(expected))
            if index >= len(markers):
                option_tokens_kept.append(0)
                truncated_options.append(name)
                continue
            end = markers[index + 1] if index + 1 < len(markers) else len(head) - 1
            kept = head[markers[index] + 1 : end]
            option_tokens_kept.append(len(kept))
            if kept != expected:
                truncated_options.append(name)
        ids, actual_markers, option_stats, truncation = build_sequence(
            tok,
            view,
            q,
            self.max_len,
            self.head_max_len,
            return_stats=True,
            return_truncation_stats=True,
        )
        option_truncated = bool(
            truncated_options
            or len(actual_markers) != len(options)
            or option_stats.get("options_distinct") != len(options)
        )
        state_tokens = int(truncation["state_tokens"])
        dropped = int(truncation["state_tokens_dropped"])
        return {
            "head_len": len(head),
            "state_len": state_tokens,
            # Length before the SDK clamp, so the caller can shrink optional fields.
            "total_len": len(head) + state_tokens + 1,
            "rendered_len": len(ids),
            "rendered_token_ids": ids,
            "rendered_input_hash": digest(ids),
            "max_len": self.max_len,
            "head_max_len": self.head_max_len,
            "instruction_tokens": len(expected_instruction),
            "instruction_tokens_kept": max(0, markers[0] - 2) if markers else 0,
            "instruction_truncated": bool(instruction_truncated),
            "option_tokens": dict(zip(options, option_tokens)),
            "option_tokens_kept": dict(zip(options, option_tokens_kept)),
            "options": option_stats.get("options", len(options)),
            "options_distinct": option_stats.get("options_distinct"),
            "tokens_per_option": option_stats.get("tokens_per_option"),
            "truncated_options": truncated_options,
            "option_truncated": option_truncated,
            "state_tokens": state_tokens,
            "state_tokens_used": int(truncation["state_tokens_used"]),
            "state_tokens_dropped": dropped,
            "input_truncated": bool(instruction_truncated or option_truncated or dropped),
            "token_count_method": self.token_count_method,
        }


class WordCountRenderer:
    """Synthetic word/punctuation tokens. ONLY for offline unit tests.

    Mirrors the shape of ``LayaRenderer.measure`` (head = [CLS] instruction [SEP]
    [MASK] option ... [SEP]; 48-token option cap; ``head_max_len`` cap) without
    the SDK, so the view budget logic can be tested deterministically.
    """

    token_count_method = "synthetic_word_tokens"

    def __init__(self, *, max_len: int = 1024, head_max_len: int = 256) -> None:
        self.max_len = int(max_len)
        self.head_max_len = int(head_max_len)

    def count(self, text: str) -> int:
        return len(re.findall(r"\w+|[^\w\s]", text))

    def measure(
        self, view: str, question: str, options: Mapping[str, str]
    ) -> dict[str, Any]:
        instruction = self.count(f"{QUESTION_TYPE} question: {question}")
        option_tokens = {
            name: self.count(f" {name}: {text}") for name, text in options.items()
        }
        truncated_options = [name for name, n in option_tokens.items() if n > 48]
        head_len = 2 + instruction + sum(1 + n for n in option_tokens.values()) + 1
        instruction_truncated = False
        if head_len > self.head_max_len:
            instruction_truncated = True
            truncated_options = list(options)
        state = self.count(view)
        room = max(0, self.max_len - head_len - 1)
        dropped = max(0, state - room)
        ids = [question, dict(options), view]
        return {
            "head_len": head_len,
            "state_len": state,
            "total_len": head_len + state + 1,
            "rendered_len": min(self.max_len, head_len + state + 1),
            "rendered_token_ids": ids,
            "rendered_input_hash": digest(ids),
            "max_len": self.max_len,
            "head_max_len": self.head_max_len,
            "instruction_tokens": instruction,
            "instruction_tokens_kept": instruction,
            "instruction_truncated": instruction_truncated,
            "option_tokens": option_tokens,
            "option_tokens_kept": option_tokens,
            "options": len(options),
            "options_distinct": len(set(options.values())),
            "tokens_per_option": None,
            "truncated_options": truncated_options,
            "option_truncated": bool(truncated_options),
            "state_tokens": state,
            "state_tokens_used": state - dropped,
            "state_tokens_dropped": dropped,
            "input_truncated": bool(truncated_options or instruction_truncated or dropped),
            "token_count_method": self.token_count_method,
        }
