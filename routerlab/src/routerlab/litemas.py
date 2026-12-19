"""Jev-LiteMAS control flow (arXiv 2610.21411v2, Algorithm 1; "L3" = line 3).

This module knows nothing about a benchmark or a model provider. A ``Domain`` supplies the
experts, prompts and environment; ``DecisionModel`` wraps any registered typed-decision model
(Jev, Laya, ...) so router and screener can be swapped through configuration.

Deliberate differences from Algorithm 1:
- the first expert is routed from the task and an empty state, without STOP (L1 fixes it);
- the review point is a write that an expert proposes but has not run, so a rejected write never
  reaches the environment; an approved one runs and the same expert turn continues;
- at most ``max_revisions`` repairs per proposal, then it is withdrawn and the router decides;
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
EXECUTE, WITHDRAW = "execute", "withdraw"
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
    feedback: str | None = None  # latest revise request of this turn that is still unresolved
    revisions: int = 0  # repairs since the last approved write of this turn
    expert_turns: int = 0
    repair_turns: int = 0
    review_turns: int = 0
    events: list[tuple[str, str, int]] = field(default_factory=list)  # (kind, outcome, version)

    @property
    def gen_calls(self) -> int:
        """Generative turns counted against B. Decision-model calls are free."""
        return self.expert_turns + self.repair_turns + self.review_turns


class Domain(Protocol):
    experts: tuple[str, ...]

    def run_expert(self, expert: str, progress: Progress) -> None: ...
    def route(self, progress: Progress, legal: tuple[str, ...], rejected_stop: str | None) -> str: ...
    def screen(self, progress: Progress) -> str: ...
    def review(self, progress: Progress) -> tuple[str, str]: ...
    def stop_rejection(self, progress: Progress) -> str | None: ...


def legal_actions(domain: Domain, progress: Progress) -> tuple[str, ...]:
    """Every expert may be reselected; STOP needs at least one artifact."""
    return tuple(domain.experts) + ((STOP,) if progress.version else ())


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


def review_proposal(domain: Domain, progress: Progress, *, budget: int, max_revisions: int,
                    strict_budget: bool = True) -> str:
    """Screen one proposed write that has not run (L5-L20); return EXECUTE, REVISE or WITHDRAW.

    The domain calls this during an expert turn. EXECUTE runs the write and continues the turn,
    REVISE asks the same expert again, WITHDRAW ends its attempts and returns to routing.
    """
    def record(kind: str, outcome: str) -> None:
        progress.events.append((kind, outcome, progress.version))

    decision = domain.screen(progress)                                   # L7
    if decision not in (PASS, ESCALATE):
        raise EpisodeEnded("invalid_screen_output")
    record("screen", decision)
    if decision == ESCALATE:
        if progress.gen_calls >= budget:                                 # L6: an unreviewed write never runs
            progress.feedback = None
            record("withdraw", "budget")
            return WITHDRAW
        progress.review_turns += 1
        verdict, text = domain.review(progress)                          # L11
        if verdict not in (ACCEPT, REVISE):
            raise EpisodeEnded("review_error")
        record("review", verdict)
        if verdict == REVISE:
            progress.feedback = text                                     # L16
            exhausted = strict_budget and progress.gen_calls >= budget
            if exhausted or progress.revisions >= max_revisions:
                record("withdraw", "budget" if exhausted else "max_revisions")
                return WITHDRAW
            progress.revisions += 1
            progress.repair_turns += 1
            record("repair", progress.author)                            # L15, L17
            return REVISE
    progress.revisions, progress.feedback = 0, None                      # L8-10, L12-14
    return EXECUTE


def run(domain: Domain, progress: Progress, *, budget: int) -> str:
    """Return ``stop`` or ``budget_exhausted``; other endings raise ``EpisodeEnded``."""
    if budget < 1:
        raise ValueError("budget must be at least 1")
    expert = _route(domain, progress)                                    # L1
    while progress.gen_calls < budget:                                   # L2
        progress.version, progress.author = progress.version + 1, expert
        progress.expert_turns += 1
        progress.revisions, progress.feedback = 0, None
        progress.events.append(("expert", expert, progress.version))
        domain.run_expert(expert, progress)                              # L3-20, calls review_proposal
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
