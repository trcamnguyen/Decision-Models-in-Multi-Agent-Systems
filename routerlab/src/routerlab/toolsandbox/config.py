from __future__ import annotations

import copy
import hashlib
import json
from pathlib import Path

import yaml

from . import PROTOCOL, UPSTREAM_REVISION
from .contracts import ACTIONS, ROUTED_ROLES
from .current_state import (
    CURRENT_STATE_CONTRACT, CURRENT_STATE_CONTRACTS, OUTCOME_STATE_CONTRACT, TOOL_RESPONSE_CONTRACT,
)
from .routing_review import PROGRESS, TERMINAL


DEFAULTS = {
    "protocol": {"version": PROTOCOL, "upstream_revision": UPSTREAM_REVISION},
    "output_dir": "runs/toolsandbox",
    "dataset": {"seed": 42},
    "services": {"maps_backend": "upstream"},
    "budget": {
        "max_executor_steps": 8,
        "max_tool_calls": 12,
        "max_tool_calls_per_dispatch": 4,
        "wall_time_seconds": 600,
    },
    "retry": {
        "max_episode_retries": 1,
        "termination_reasons": ["executor_error"],
    },
    "requests": {
        "router_timeout_seconds": 45,
        "executor_timeout_seconds": 90,
        "max_transient_retries": 1,
    },
    "output_caps": {"executor": 2048, "router": 256, "user_simulator": 512},
}


def _resolve(base: Path, value: str) -> str:
    path = Path(value)
    return str(path if path.is_absolute() else (base / path).resolve())


def load_config(path: str | Path) -> dict:
    path = Path(path).resolve()
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError("ToolSandbox configuration must be a mapping")
    allowed = set(DEFAULTS) | {
        "run_name", "models", "expert_pool", "workflow", "router_model", "user_simulator_model",
        "litemas",
    }
    unknown = set(data) - allowed
    if unknown:
        raise ValueError(f"Unknown ToolSandbox config sections: {sorted(unknown)}")
    result = copy.deepcopy(DEFAULTS)
    for key, value in data.items():
        if key in result and isinstance(result[key], dict):
            if not isinstance(value, dict):
                raise ValueError(f"{key} must be a mapping")
            result[key].update(value)
        else:
            result[key] = value
    validate(result)
    result["dataset"]["manifest"] = _resolve(path.parent, result["dataset"]["manifest"])
    return result


def validate(config: dict) -> None:
    if config.get("services", {}).get("maps_backend", "upstream") not in ("upstream", "data3"):
        raise ValueError("services.maps_backend must be upstream or data3")
    for key in ("run_name", "models", "expert_pool", "workflow", "user_simulator_model"):
        if not config.get(key):
            raise ValueError(f"Missing {key}")
    if config["protocol"]["version"] != PROTOCOL:
        raise ValueError(f"Protocol must be {PROTOCOL}")
    if set(config["expert_pool"]) != set(ROUTED_ROLES + ("single_agent",)):
        raise ValueError("Expert pool must define six routed roles and single_agent")
    aliases = set(config["expert_pool"].values()) | {config["user_simulator_model"]}
    if any(alias not in config["models"] for alias in aliases):
        raise ValueError("Expert pool/user simulator refers to an unknown model alias")
    method = config["workflow"].get("method")
    if method not in ("e1", "e2", "e3"):
        raise ValueError("workflow.method must be e1, e2 or e3")
    single_dispatch_cap = config["workflow"].get("single_agent_dispatch_cap", False)
    if not isinstance(single_dispatch_cap, bool) or (single_dispatch_cap and method != "e1"):
        raise ValueError("workflow.single_agent_dispatch_cap is a boolean option for e1")
    router = config["workflow"].get("router")
    if method == "e3" and router not in ("heuristic", "decision_model", "model"):
        raise ValueError("Unknown E3 router")
    if method == "e3" and router in ("decision_model", "model") and not config.get("router_model"):
        raise ValueError("This router requires router_model")
    router_state = config["workflow"].get("router_state", "v5")
    if router_state not in ("v5", "evidence_only"):
        raise ValueError("workflow.router_state must be v5 or evidence_only")
    if router_state == "evidence_only" and (method != "e3" or router not in ("decision_model", "model")):
        raise ValueError("evidence_only requires a model-based E3 router")
    executor_context = config["workflow"].get("executor_context", "v5")
    if executor_context not in ("v5", "journal_v1"):
        raise ValueError("workflow.executor_context must be v5 or journal_v1")
    state_contract = config["workflow"].get("state_contract", "v5")
    if state_contract not in ("v5", *CURRENT_STATE_CONTRACTS):
        raise ValueError(f"workflow.state_contract must be one of {('v5', *CURRENT_STATE_CONTRACTS)}")
    if state_contract in CURRENT_STATE_CONTRACTS:
        local_current_state = (
            method == "e1" and state_contract == TOOL_RESPONSE_CONTRACT
        ) or config["workflow"].get("operation_handoff") is True
        if executor_context != "v5" or (router_state != "evidence_only" and not local_current_state):
            raise ValueError(f"{state_contract} requires evidence_only for routed workflows and cannot be combined with journal_v1")
    operations = config["workflow"].get("operation_handoff", False)
    if not isinstance(operations, bool) or (operations and state_contract != OUTCOME_STATE_CONTRACT):
        raise ValueError(f"workflow.operation_handoff is a boolean option for {OUTCOME_STATE_CONTRACT}")
    grounding = config["workflow"].get("operation_grounding", False)
    if not isinstance(grounding, bool) or (grounding and not operations):
        raise ValueError("workflow.operation_grounding requires operation_handoff")
    observe_repeats = config["workflow"].get("observe_tool_repeats", False)
    if not isinstance(observe_repeats, bool) or (observe_repeats and not operations):
        raise ValueError("workflow.observe_tool_repeats is a boolean option that requires operation_handoff")
    exact_tools = config["workflow"].get("exact_tools", False)
    if not isinstance(exact_tools, bool) or (exact_tools and state_contract != CURRENT_STATE_CONTRACT):
        raise ValueError(f"workflow.exact_tools is a boolean opt-in for {CURRENT_STATE_CONTRACT}")
    routing_streaks = config["workflow"].get("routing_streaks", False)
    if not isinstance(routing_streaks, bool):
        raise ValueError("workflow.routing_streaks must be boolean")
    if routing_streaks and state_contract not in CURRENT_STATE_CONTRACTS:
        raise ValueError("workflow.routing_streaks requires a current-state contract")
    handoff = config["workflow"].get("evidence_handoff", False)
    if not isinstance(handoff, bool) or (handoff and state_contract != OUTCOME_STATE_CONTRACT):
        raise ValueError(f"workflow.evidence_handoff is a boolean opt-in for {OUTCOME_STATE_CONTRACT}")
    direct_clarification = config["workflow"].get("direct_clarification", False)
    if not isinstance(direct_clarification, bool) or (direct_clarification and not (handoff or operations)):
        raise ValueError("workflow.direct_clarification requires evidence_handoff or operation_handoff")
    review = config["workflow"].get("routing_review")
    if review is not None and (review not in (TERMINAL, PROGRESS) or not handoff):
        raise ValueError("workflow.routing_review must be terminal or progress and requires evidence_handoff")
    fill_reply = config["workflow"].get("fill_read_reply", False)
    if not isinstance(fill_reply, bool) or (fill_reply and not handoff):
        raise ValueError("workflow.fill_read_reply is a boolean option and requires evidence_handoff")
    sequence = config["workflow"].get("fixed_sequence", [])
    if any(action not in ACTIONS for action in sequence):
        raise ValueError("fixed_sequence contains an unknown action")
    for key, value in config["budget"].items():
        if not isinstance(value, (int, float)) or value <= 0:
            raise ValueError(f"Invalid budget.{key}")
    retry_count = config["retry"].get("max_episode_retries")
    if not isinstance(retry_count, int) or isinstance(retry_count, bool) or retry_count < 0:
        raise ValueError("retry.max_episode_retries must be a non-negative integer")
    retry_reasons = config["retry"].get("termination_reasons")
    retryable = ("executor_error", "review_error") if "litemas" in config else ("executor_error",)
    if not isinstance(retry_reasons, list) or any(reason not in retryable for reason in retry_reasons):
        raise ValueError(f"retry.termination_reasons may only contain {', '.join(retryable)}")
    if "litemas" in config:
        from .litemas import validate_litemas

        validate_litemas(config)


def config_digest(value: object) -> str:
    raw = json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode()
    return hashlib.sha256(raw).hexdigest()
