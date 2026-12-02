from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml


@dataclass(frozen=True)
class ModelConfig:
    backend: str
    checkpoint: str
    temperature: float | None = 0.0
    top_p: float | None = 1.0
    max_output_tokens: int = 1024
    context_limit: int = 8192
    device: str = "auto"
    dtype: str = "auto"
    base_url: str | None = None
    base_url_env: str | None = None
    api_key_env: str | None = None
    response_format: str | None = None
    reasoning_effort: str | None = None


@dataclass(frozen=True)
class DecisionModelConfig:
    """Configuration for a registered typed-decision model.

    Known model/provider pairs obtain their adapter, checkpoint, endpoint and API
    key environment variable from the registry. Every field after provider is an
    optional override for self-hosted or pinned deployments.
    """

    name: str
    provider: str
    checkpoint: str | None = None
    revision: str | None = None
    adapter: str | None = None
    base_url: str | None = None
    base_url_env: str | None = None
    api_key_env: str | None = None
    device: str = "auto"
    context_limit: int = 8192
    timeout_seconds: float = 120.0


@dataclass(frozen=True)
class BudgetConfig:
    max_steps: int = 7
    max_base_executions: int = 5
    max_wall_time_seconds: float = 600.0


@dataclass(frozen=True)
class DatasetConfig:
    name: str = "mbpp"
    version: str = "default"
    manifest: str | None = None
    limit: int | None = 50
    seed: int = 42


@dataclass(frozen=True)
class WorkflowConfig:
    method: str
    fixed_rounds: int = 2
    router: str | None = None


@dataclass(frozen=True)
class ProtocolConfig:
    version: str = "v5"
    feedback_policy: str = "counts_only_v1"
    # None is the legacy/core contract and serializes as a removable optional field,
    # so configs from completed v6 runs remain resumable after this field was added.
    finding_schema: str | None = None
    framing_reserve_tokens: int = 256
    router_code_preview_chars: int = 4000
    recent_event_limit: int = 8
    max_delivered_findings: int = 6
    max_finding_chars: int = 400
    # Protocol v7 fields. They default to None so configs and resumable run
    # manifests from v5/v6 serialize exactly as before (None fields are ignored
    # by the resume check). Use the ``effective_*`` properties to read them.
    router_option_style: str | None = None
    action_mask: str | None = None
    stop_requires_candidate: bool | None = None
    router_view_budget: str | None = None
    router_view_max_len: int | None = None
    laya_head_max_len: int | None = None

    @property
    def is_v7(self) -> bool:
        return self.version == "v7"

    @property
    def uses_artifacts(self) -> bool:
        """v7 keeps the v6 artifact ledger, executor payloads and episode logs."""

        return self.version in {"v6", "v7"}

    @property
    def effective_option_style(self) -> str:
        if not self.is_v7:
            return "full"
        return self.router_option_style or "short"

    @property
    def effective_action_mask(self) -> str:
        if not self.is_v7:
            return "unmasked"
        return self.action_mask or "masked"

    @property
    def masked(self) -> bool:
        return self.effective_action_mask == "masked"

    @property
    def effective_stop_requires_candidate(self) -> bool:
        return True if self.stop_requires_candidate is None else self.stop_requires_candidate

    @property
    def effective_router_view_budget(self) -> str:
        return self.router_view_budget or "laya_shared"

    @property
    def effective_router_view_max_len(self) -> int:
        return self.router_view_max_len or 1024

    @property
    def effective_laya_head_max_len(self) -> int:
        return self.laya_head_max_len or 256


V7_ONLY_PROTOCOL_FIELDS = (
    "router_option_style",
    "action_mask",
    "stop_requires_candidate",
    "router_view_budget",
    "router_view_max_len",
    "laya_head_max_len",
)


@dataclass(frozen=True)
class RunConfig:
    run_name: str
    output_dir: str
    dataset: DatasetConfig
    expert_model: ModelConfig
    budget: BudgetConfig
    workflow: WorkflowConfig
    router_model: ModelConfig | DecisionModelConfig | None = None
    prompt_version: str = "v1"
    protocol: ProtocolConfig = field(default_factory=ProtocolConfig)


def _construct(cls, payload: dict[str, Any] | None):
    return cls(**(payload or {}))


def load_config(path: str | Path) -> RunConfig:
    path = Path(path)
    data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    workflow = _construct(WorkflowConfig, data.get("workflow"))
    if workflow.method not in {"e1", "e2", "e3"}:
        raise ValueError("workflow.method must be e1, e2 or e3")
    if workflow.method == "e3" and workflow.router not in {
        "heuristic",
        "model",
        "laya",
        "decision_model",
    }:
        raise ValueError(
            "E3 requires workflow.router=heuristic, model, laya or decision_model"
        )
    router_payload = data.get("router_model")
    if workflow.router == "decision_model" and router_payload:
        router_model = _construct(DecisionModelConfig, router_payload)
    else:
        router_model = (
            _construct(ModelConfig, router_payload) if router_payload else None
        )
    if workflow.router in {"model", "laya", "decision_model"} and router_model is None:
        raise ValueError(f"{workflow.router} router requires router_model configuration")
    protocol = _construct(ProtocolConfig, data.get("protocol"))
    validate_v7_protocol(protocol)
    if protocol.is_v7 and workflow.router == "laya":
        raise ValueError(
            "protocol v7 uses workflow.router=decision_model with router_model.name=laya"
        )
    if protocol.is_v7 and workflow.method == "e3" and isinstance(router_model, DecisionModelConfig):
        if router_model.name.lower() == "laya" and not router_model.revision:
            raise ValueError("protocol v7 requires router_model.revision for Laya")
    if protocol.feedback_policy not in {
        "counts_only_v1",
        "sanitized_diagnostic_v2",
    }:
        raise ValueError(
            "protocol.feedback_policy must be counts_only_v1 or "
            "sanitized_diagnostic_v2"
        )
    if protocol.finding_schema not in {None, "core_v1", "extended_v2"}:
        raise ValueError(
            "protocol.finding_schema must be core_v1, extended_v2 or omitted"
        )
    if protocol.framing_reserve_tokens < 0:
        raise ValueError("protocol.framing_reserve_tokens must be non-negative")
    if protocol.router_code_preview_chars < 256:
        raise ValueError("protocol.router_code_preview_chars must be at least 256")
    if protocol.recent_event_limit < 1:
        raise ValueError("protocol.recent_event_limit must be positive")
    if protocol.max_delivered_findings < 1:
        raise ValueError("protocol.max_delivered_findings must be positive")
    if protocol.max_finding_chars < 32:
        raise ValueError("protocol.max_finding_chars must be at least 32")
    return RunConfig(
        run_name=str(data["run_name"]),
        output_dir=str(data.get("output_dir", "runs")),
        dataset=_construct(DatasetConfig, data.get("dataset")),
        expert_model=_construct(ModelConfig, data.get("expert_model")),
        router_model=router_model,
        budget=_construct(BudgetConfig, data.get("budget")),
        workflow=workflow,
        prompt_version=str(data.get("prompt_version", "v1")),
        protocol=protocol,
    )


def validate_v7_protocol(protocol: ProtocolConfig) -> None:
    """Validate the protocol version and the v7-only fields.

    v5/v6 configs must leave every v7 field unset, so an old config cannot
    silently pick up v7 behaviour.
    """

    if protocol.version not in {"v5", "v6", "v7"}:
        raise ValueError("protocol.version must be v5, v6 or v7")
    if not protocol.is_v7:
        configured = [
            name
            for name in V7_ONLY_PROTOCOL_FIELDS
            if getattr(protocol, name) is not None
        ]
        if configured:
            raise ValueError(
                "protocol fields only valid with version v7: " + ", ".join(configured)
            )
        return
    if protocol.router_option_style not in {None, "short", "full"}:
        raise ValueError("protocol.router_option_style must be short or full")
    if protocol.action_mask not in {None, "masked", "unmasked"}:
        raise ValueError("protocol.action_mask must be masked or unmasked")
    if protocol.stop_requires_candidate not in {None, True, False}:
        raise ValueError("protocol.stop_requires_candidate must be a boolean")
    if protocol.router_view_budget not in {None, "laya_shared", "model_native"}:
        raise ValueError(
            "protocol.router_view_budget must be laya_shared or model_native"
        )
    if protocol.effective_router_view_max_len < 256:
        raise ValueError("protocol.router_view_max_len must be at least 256")
    head = protocol.effective_laya_head_max_len
    if not 32 <= head < protocol.effective_router_view_max_len:
        raise ValueError(
            "protocol.laya_head_max_len must be >= 32 and below router_view_max_len"
        )
