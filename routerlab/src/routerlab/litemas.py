"""Jev-LiteMAS control flow (arXiv 2610.21411v2, Algorithm 1; "L3" = line 3).

This module knows nothing about a benchmark or a model provider. A ``Domain`` supplies the
experts, prompts and environment; ``DecisionModel`` wraps any registered typed-decision model
(Jev, Laya, ...) so router and screener can be swapped through configuration.

Deliberate differences from Algorithm 1:
- the first expert is routed from the task and an empty state, without STOP (L1 fixes it);
- ``strict_budget`` re-checks the budget before a repair, so a run never exceeds B;
- a domain may veto a STOP once (``stop_rejection``), as the ToolSandbox cap-7 harness does.
"""

from __future__ import annotations

import time
import urllib.error
from dataclasses import asdict, dataclass, field, replace
from typing import Any, Mapping, Protocol

from .config import DecisionModelConfig
from .decision_models import DecisionContract, DecisionHTTPError, build_decision_adapter


STOP = "STOP"
PASS, ESCALATE = "pass", "escalate"
ACCEPT, REVISE = "accept", "revise"
TRANSIENT_STATUS = {408, 429, 500, 502, 503, 504, 529}


class EpisodeEnded(Exception):
    """The episode cannot continue; ``reason`` becomes its termination reason."""

    def __init__(self, reason: str):
        super().__init__(reason)
        self.reason = reason


@dataclass
class Progress:
    """Bookkeeping part of s_t. The domain owns the artifacts and the environment."""

    version: int = 0
    author: str | None = None
    feedback: dict[str, Any] | None = None  # latest revise request and the version it targets
    expert_turns: int = 0
    repair_turns: int = 0
    review_turns: int = 0
    events: list[tuple[str, str, int]] = field(default_factory=list)  # (kind, outcome, version)

    @property
    def gen_calls(self) -> int:
        """Generative turns counted against B. Decision-model calls are free."""
        return self.expert_turns + self.repair_turns + self.review_turns

    @property
    def revision_pending(self) -> bool:
        return self.feedback is not None and self.feedback["for_version"] == self.version


class Domain(Protocol):
    experts: tuple[str, ...]

    def run_expert(self, expert: str, progress: Progress, feedback: dict | None) -> None: ...
    def route(self, progress: Progress, legal: tuple[str, ...], rejected_stop: str | None) -> str: ...
    def screen(self, progress: Progress) -> str: ...
    def review(self, progress: Progress) -> tuple[str, str]: ...
    def review_point(self, progress: Progress) -> bool: ...
    def repair_expert(self, progress: Progress) -> str: ...
    def stop_rejection(self, progress: Progress) -> str | None: ...


def legal_actions(domain: Domain, progress: Progress) -> tuple[str, ...]:
    """Every expert may be reselected; STOP needs at least one artifact."""
    return tuple(domain.experts) + ((STOP,) if progress.version else ())


def _execute(domain: Domain, progress: Progress, expert: str, feedback: dict | None = None) -> None:
    if feedback:
        kind = "repair"
        progress.repair_turns += 1
    else:
        kind = "expert"
        progress.expert_turns += 1
    domain.run_expert(expert, progress, feedback)
    progress.version, progress.author = progress.version + 1, expert
    progress.events.append((kind, expert, progress.version))


def _route(domain: Domain, progress: Progress) -> str:
    legal, rejected = legal_actions(domain, progress), None
    while True:
        action = domain.route(progress, legal, rejected)
        if action not in legal:
            raise EpisodeEnded("invalid_router_output")
        progress.events.append(("route", action, progress.version))
        reason = domain.stop_rejection(progress) if action == STOP else None
        if reason is None:
            return action
        if rejected is not None:
            raise EpisodeEnded("stop_incomplete")
        rejected = reason


def run(domain: Domain, progress: Progress, *, budget: int, strict_budget: bool = True) -> str:
    """Return ``stop`` or ``budget_exhausted``; other endings raise ``EpisodeEnded``."""
    if budget < 1:
        raise ValueError("budget must be at least 1")
    expert = _route(domain, progress)                                    # L1
    while progress.gen_calls < budget:                                   # L2
        _execute(domain, progress, expert)                               # L3-4
        if domain.review_point(progress):                                # L5
            while progress.gen_calls < budget:                           # L6
                decision = domain.screen(progress)                       # L7
                if decision not in (PASS, ESCALATE):
                    raise EpisodeEnded("invalid_screen_output")
                progress.events.append(("screen", decision, progress.version))
                if decision == PASS:                                     # L8-10
                    break
                progress.review_turns += 1
                verdict, text = domain.review(progress)                  # L11
                if verdict not in (ACCEPT, REVISE):
                    raise EpisodeEnded("review_error")
                progress.events.append(("review", verdict, progress.version))
                if verdict == ACCEPT:                                    # L12-14
                    break
                repairer = domain.repair_expert(progress)                # L15
                progress.feedback = {                                    # L16
                    "verdict": verdict, "text": text, "for_version": progress.version,
                }
                if strict_budget and progress.gen_calls >= budget:
                    break
                _execute(domain, progress, repairer, progress.feedback)  # L17-18
        if progress.gen_calls >= budget:                                 # L21-23
            break
        expert = _route(domain, progress)                                # L24-25, L29
        if expert == STOP:                                               # L26-28
            return "stop"
    return "budget_exhausted"                                            # L31


class DecisionModel:
    """A bounded choice by any model in the typed-decision registry."""

    def __init__(self, settings: Mapping[str, Any], **adapter_options):
        self.model, self.adapter = build_decision_adapter(
            DecisionModelConfig(**settings), **adapter_options
        )

    def choose(self, state: Mapping[str, Any], contract: DecisionContract, *,
               deadline: float, timeout: float, retries: int = 3) -> dict[str, Any]:
        """Take the model's own choice (its most probable option); no threshold is applied."""
        self.adapter.contract = contract
        started, attempt = time.monotonic(), 0
        while True:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise EpisodeEnded("wall_time")
            self.adapter.model = replace(self.model, timeout_seconds=min(timeout, remaining))
            try:
                result = self.adapter.decide(state)
                break
            except (DecisionHTTPError, urllib.error.URLError, TimeoutError) as exc:
                transient = not isinstance(exc, DecisionHTTPError) or exc.status in TRANSIENT_STATUS
                if not transient or attempt >= retries:
                    raise
                time.sleep(min(2 ** attempt, max(0, deadline - time.monotonic())))
                attempt += 1
        options = {name for name, _ in contract.options}
        return {
            "action": result.choice,
            "valid": result.choice in options and not result.metadata.get("refusal"),
            "probabilities": dict(result.probabilities) if result.probabilities else None,
            "confidence": result.confidence,
            "usage": asdict(result.usage),
            "metadata": dict(result.metadata),
            "latency_seconds": time.monotonic() - started,
            "transient_retries": attempt,
        }
