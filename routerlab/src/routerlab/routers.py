from __future__ import annotations

import json
import math
import socket
import time
import urllib.error
from typing import Any, Mapping

from .capabilities import router_capability_payload
from .config import DecisionModelConfig, ModelConfig
from .contracts import (
    RouterDecision,
    RoutingState,
    STOP_ACTION,
)
from .decision_models import DecisionAdapter, DecisionHTTPError, build_decision_adapter
from .model import ModelClient
from .parsing import parse_router_action
from .prompts import load_prompt
from .router_errors import (
    RouterDistributionInvalid,
    RouterError,
    RouterInputOverflow,
)


# The Laya SDK rounds probabilities to 4 decimals; tolerance taken from pilot A.
PROBABILITY_SUM_TOLERANCE = 3e-4
TRANSPORT_EXCEPTIONS = (
    DecisionHTTPError,
    urllib.error.URLError,
    TimeoutError,
    socket.timeout,
    ConnectionError,
    OSError,
)


def _is_v7(state: Any) -> bool:
    return getattr(state, "protocol_version", None) == "v7"


def validate_distribution(
    probabilities: Mapping[str, float] | None, legal_actions: tuple[str, ...]
) -> dict[str, float] | None:
    """Check a provider distribution without renormalizing or re-softmaxing it.

    ``None`` (provider returns no probabilities) is kept as ``None`` - never 0.
    """

    if probabilities is None:
        return None
    values = {str(k): v for k, v in dict(probabilities).items()}
    if set(values) != set(legal_actions):
        raise RouterDistributionInvalid(
            "distribution keys differ from the legal actions",
            keys=sorted(values),
            legal_actions=list(legal_actions),
        )
    checked: dict[str, float] = {}
    for key, value in values.items():
        try:
            number = float(value)
        except (TypeError, ValueError) as exc:
            raise RouterDistributionInvalid(f"non-numeric probability for {key}") from exc
        if math.isnan(number) or math.isinf(number) or number < 0:
            raise RouterDistributionInvalid(f"invalid probability for {key}: {value!r}")
        checked[key] = number
    total = sum(checked.values())
    if abs(total - 1.0) > PROBABILITY_SUM_TOLERANCE:
        raise RouterDistributionInvalid(f"probabilities sum to {total}")
    return {action: checked[action] for action in legal_actions}


def _view_metadata(state: Any) -> dict[str, Any]:
    view = getattr(state, "view", None)
    return view.to_log() if view is not None else {
        "legal_actions": list(state.action_space)
    }


class HeuristicRouter:
    """A deterministic, non-learned baseline over the same action interface."""

    def select(self, state: RoutingState) -> RouterDecision:
        history = state.action_history
        if state.base_feedback and state.base_feedback.passed:
            action = STOP_ACTION
        elif not state.current_code:
            action = "coder"
        elif "logic_reviewer" not in history[-3:]:
            action = "logic_reviewer"
        elif "edge_case_analyst" not in history[-3:]:
            action = "edge_case_analyst"
        else:
            action = "repair_agent"
        if action not in state.action_space:
            # Only reachable under the v7 action mask (v5/v6 expose every action):
            # stay inside the legal set deterministically.
            action = STOP_ACTION if STOP_ACTION in state.action_space else state.action_space[0]
        return RouterDecision(action_id=action)


def parse_router_action_v7(text: str, legal_actions: tuple[str, ...]) -> str | None:
    """Strict v7 parse: the JSON ``action`` or the last line; no fallback action."""

    cleaned = text.strip()
    try:
        payload = json.loads(cleaned)
        action = str(payload.get("action", "")).strip() if isinstance(payload, dict) else ""
    except json.JSONDecodeError:
        action = cleaned.splitlines()[-1].strip() if cleaned else ""
    return action if action in legal_actions else None


def render_v7_user_message(view) -> str:
    options = "\n".join(f"- {name}: {text}" for name, text in view.options.items())
    return f"{view.text}\n\nquestion: {view.question}\nlegal options:\n{options}"


class ModelRouter:
    requires_view = True  # protocol v7 reads the shared rendered view

    def __init__(self, client: ModelClient) -> None:
        self.client = client

    def select(self, state: RoutingState) -> RouterDecision:
        if _is_v7(state):
            return self._select_v7(state)
        payload = state.to_router_payload()
        payload["action_capabilities"] = router_capability_payload()
        response = self.client.generate(
            [
                {"role": "system", "content": load_prompt("router")},
                {
                    "role": "user",
                    "content": json.dumps(payload, ensure_ascii=False),
                },
            ]
        )
        action, valid = parse_router_action(response.text, state.action_space)
        return RouterDecision(
            action_id=action,
            usage=response.usage,
            latency_ms=response.latency_ms,
            raw_output=response.text,
            valid=valid,
            metadata=self._metadata(response.model_id),
        )

    def _metadata(self, resolved_model: str | None) -> dict[str, Any]:
        return {
            "router_type": "generative_model",
            "checkpoint": getattr(
                getattr(self.client, "config", None), "checkpoint", None
            ),
            "resolved_model": resolved_model,
        }

    def _select_v7(self, state) -> RouterDecision:
        metadata = {**self._metadata(None), **_view_metadata(state), "probabilities": None}
        if state.view is None:
            return RouterDecision.error("router_input_overflow", metadata=metadata)
        started = time.perf_counter()
        try:
            response = self.client.generate(
                [
                    {"role": "system", "content": load_prompt("router_v7")},
                    {"role": "user", "content": render_v7_user_message(state.view)},
                ]
            )
        except RouterError as exc:
            return RouterDecision.error(exc.category, metadata=metadata)
        except TRANSPORT_EXCEPTIONS as exc:
            metadata["exception_type"] = type(exc).__name__
            return RouterDecision.error("router_transport_error", metadata=metadata)
        latency_ms = (time.perf_counter() - started) * 1000.0
        metadata["resolved_model"] = response.model_id
        action = parse_router_action_v7(response.text, tuple(state.action_space))
        if action is None:
            return RouterDecision.error(
                "router_invalid_choice",
                usage=response.usage,
                latency_ms=latency_ms,
                raw_output=response.text,
                metadata=metadata,
            )
        return RouterDecision(
            action_id=action,
            usage=response.usage,
            latency_ms=response.latency_ms,
            raw_output=response.text,
            valid=True,
            metadata=metadata,
        )


class DecisionModelRouter:
    """Provider-independent router over the canonical typed-choice contract."""

    requires_view = True  # protocol v7 reads the shared rendered view

    def __init__(
        self,
        config: DecisionModelConfig,
        *,
        adapter: DecisionAdapter | None = None,
        **adapter_kwargs,
    ) -> None:
        self.config = config
        if adapter is None:
            self.model, adapter = build_decision_adapter(config, **adapter_kwargs)
        else:
            from .decision_models import resolve_decision_model

            self.model = resolve_decision_model(config)
        self.adapter = adapter

    def _model_metadata(self) -> dict[str, Any]:
        return {
            "router_type": "decision_model",
            "decision_model": self.model.name,
            "provider": self.model.provider,
            "adapter": self.model.adapter,
            "checkpoint": self.model.checkpoint,
            "revision": self.model.revision,
        }

    def select(self, state: RoutingState) -> RouterDecision:
        if _is_v7(state):
            return self._select_v7(state)
        started = time.perf_counter()
        result = self.adapter.decide(state.to_router_payload())
        latency_ms = (time.perf_counter() - started) * 1000.0
        action = (result.choice or "").strip()
        valid = action in state.action_space and not result.metadata.get("refusal", False)
        if not valid:
            action = STOP_ACTION
        return RouterDecision(
            action_id=action,
            usage=result.usage,
            latency_ms=latency_ms,
            raw_output=json.dumps(result.raw, ensure_ascii=False, default=str),
            valid=valid,
            metadata={
                **self._model_metadata(),
                "confidence": result.confidence,
                "probabilities": result.probabilities,
                **dict(result.metadata),
            },
        )

    def _select_v7(self, state) -> RouterDecision:
        """Fail-closed v7 selection: every failure is a classified router error."""

        from .decision_models import DecisionRequestV7

        legal = tuple(state.action_space)
        metadata: dict[str, Any] = {
            **self._model_metadata(),
            **_view_metadata(state),
            "confidence": None,
            "probabilities": None,
        }
        if state.view is None:
            return RouterDecision.error(RouterInputOverflow.category, metadata=metadata)
        decide_v7 = getattr(self.adapter, "decide_v7", None)
        if decide_v7 is None:
            raise TypeError(f"{type(self.adapter).__name__} does not support protocol v7")
        started = time.perf_counter()
        try:
            result = decide_v7(DecisionRequestV7.from_view(state.view))
        except RouterError as exc:
            metadata["error_message"] = str(exc)
            metadata.update(exc.details)
            return RouterDecision.error(
                exc.category,
                latency_ms=(time.perf_counter() - started) * 1000.0,
                metadata=metadata,
            )
        except Exception as exc:  # noqa: BLE001 - fail closed, keep the type for audit
            metadata["exception_type"] = type(exc).__name__
            metadata["error_message"] = str(exc)[:500]
            return RouterDecision.error(
                "router_transport_error",
                latency_ms=(time.perf_counter() - started) * 1000.0,
                metadata=metadata,
            )
        latency_ms = (time.perf_counter() - started) * 1000.0
        raw_output = json.dumps(result.raw, ensure_ascii=False, default=str)
        metadata.update(dict(result.metadata))
        metadata["confidence"] = result.confidence
        metadata["probabilities"] = (
            dict(result.probabilities) if result.probabilities is not None else None
        )
        common = {"usage": result.usage, "latency_ms": latency_ms, "raw_output": raw_output}
        if result.metadata.get("refusal", False):
            return RouterDecision.error("router_refusal", metadata=metadata, **common)
        action = (result.choice or "").strip()
        if action not in legal:
            metadata["invalid_choice"] = result.choice
            return RouterDecision.error("router_invalid_choice", metadata=metadata, **common)
        try:
            validate_distribution(result.probabilities, legal)
        except RouterDistributionInvalid as exc:
            metadata["error_message"] = str(exc)
            return RouterDecision.error(exc.category, metadata=metadata, **common)
        return RouterDecision(action_id=action, valid=True, metadata=metadata, **common)


class LayaDecisionRouter(DecisionModelRouter):
    """Backward-compatible wrapper for legacy workflow.router=laya configs."""

    def __init__(self, config: ModelConfig, agent=None) -> None:
        decision_config = DecisionModelConfig(
            name="laya",
            provider="local",
            checkpoint=config.checkpoint,
            revision=None,
            device=config.device,
            context_limit=config.context_limit,
        )
        super().__init__(decision_config, agent=agent)
