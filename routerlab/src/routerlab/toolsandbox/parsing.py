from __future__ import annotations

import json
import re

from .contracts import ALL_AGENT_TOOLS, Artifact


STATUSES = {"useful", "needs_input", "complete", "infeasible", "unverified", "no_progress"}
OBSERVATION_LIMIT = 3
ARTIFACT_PROPERTIES = {
    "artifact_type": {"type": "string", "enum": ["capability_report"]},
    "status": {"type": "string", "enum": sorted(STATUSES)},
    "observations": {"type": "array", "items": {"type": "string"}, "maxItems": OBSERVATION_LIMIT},
    "resolved_requirements": {"type": "array", "items": {"type": "string"}, "maxItems": 8},
    "unresolved_requirements": {"type": "array", "items": {"type": "string"}, "maxItems": 8},
    "message_to_user": {"type": ["string", "null"]},
    "confidence": {"type": "number", "minimum": 0, "maximum": 1},
}
ARTIFACT_SCHEMA = {
    "type": "object",
    "properties": ARTIFACT_PROPERTIES,
    "required": list(ARTIFACT_PROPERTIES),
    "additionalProperties": False,
}
OUTCOME_STATUS = {
    "progress": ("useful", "step_only"),
    "recoverable_blocker": ("unverified", "recoverable_blocker"),
    "needs_input": ("needs_input", "needs_user"),
    "complete": ("complete", "task_result"),
    "infeasible": ("infeasible", "system_blocker"),
}
OUTCOME_ARTIFACT_PROPERTIES = {
    "status": {"type": "string", "enum": list(OUTCOME_STATUS)},
    "message_to_user": ARTIFACT_PROPERTIES["message_to_user"],
    "evidence_event_ids": {"type": "array", "items": {"type": "string"}, "maxItems": 4},
    "blocked_tool": {"type": ["string", "null"]},
}
OUTCOME_ARTIFACT_SCHEMA = {
    **ARTIFACT_SCHEMA,
    "properties": OUTCOME_ARTIFACT_PROPERTIES,
    "required": list(OUTCOME_ARTIFACT_PROPERTIES),
}


def _object(text: str) -> dict:
    try:
        value = json.loads(text)
    except json.JSONDecodeError:
        match = re.search(r"\{.*\}", text, re.S)
        if not match:
            raise ValueError("Executor output contains no JSON object")
        value = json.loads(match.group(0))
    if not isinstance(value, dict):
        raise ValueError("Executor output must be a JSON object")
    return value


def _strings(value, *, limit: int = 8) -> tuple[str, ...]:
    if not isinstance(value, list):
        return ()
    return tuple(dict.fromkeys(
        item.strip()[:600] for item in value if isinstance(item, str) and item.strip()
    ))[:limit]


def parse_artifact(text: str, role: str, *, artifact_id: str,
                   evidence_refs: tuple[str, ...], strict: bool = False,
                   tool_event_outcomes: dict[str, bool] | None = None,
                   available_tool_names: frozenset[str] = frozenset(),
                   allow_clarifier_blocker: bool = False) -> Artifact:
    if strict:
        from jsonschema import ValidationError, validate

        value = json.loads(text)
        try:
            schema = OUTCOME_ARTIFACT_SCHEMA if tool_event_outcomes is not None else ARTIFACT_SCHEMA
            validate(value, schema)
        except ValidationError as exc:
            raise ValueError(f"Executor artifact schema: {exc.message}") from exc
    else:
        value = _object(text)
    status = value.get("status")
    message = value.get("message_to_user")
    message = message.strip()[:1000] if isinstance(message, str) and message.strip() else None
    if tool_event_outcomes is not None:
        return _outcome_artifact(
            value, role, artifact_id, message, tool_event_outcomes, available_tool_names, allow_clarifier_blocker,
        )
    if not isinstance(status, str) or status not in STATUSES:
        raise ValueError(f"Artifact status must be one of {sorted(STATUSES)}")
    confidence = value.get("confidence", 0.0)
    confidence = max(0.0, min(1.0, float(confidence))) if isinstance(confidence, (int, float)) else 0.0
    return Artifact(
        artifact_id=artifact_id,
        artifact_type=str(value.get("artifact_type") or "capability_report")[:80],
        producer=role,
        status=status,
        observations=_strings(value.get("observations"), limit=OBSERVATION_LIMIT),
        resolved_requirements=_strings(value.get("resolved_requirements")),
        unresolved_requirements=_strings(value.get("unresolved_requirements")),
        evidence_refs=evidence_refs,
        message_to_user=message,
        confidence=confidence,
    )


def _outcome_artifact(
    value: dict, role: str, artifact_id: str, message: str | None,
    tool_event_outcomes: dict[str, bool], available_tool_names: frozenset[str], allow_clarifier_blocker: bool,
) -> Artifact:
    reported = value.get("status")
    if not isinstance(reported, str) or reported not in OUTCOME_STATUS:
        raise ValueError(f"Outcome status must be one of {list(OUTCOME_STATUS)}")
    status, outcome = OUTCOME_STATUS[reported]
    evidence_refs = tuple(
        ref for ref in _strings(value.get("evidence_event_ids"), limit=4) if ref in tool_event_outcomes
    )
    tool = value.get("blocked_tool")
    blocked_tool = tool if isinstance(tool, str) and tool in ALL_AGENT_TOOLS | available_tool_names else None
    check = None
    clarifier_can_explain_blocker = (
        allow_clarifier_blocker and outcome == "system_blocker" and bool(message)
        and blocked_tool is not None and blocked_tool not in available_tool_names
    )
    if (
        role == "clarification_specialist" and outcome in ("task_result", "system_blocker")
        and not clarifier_can_explain_blocker
    ):
        status, outcome = OUTCOME_STATUS["progress"]
        check = "clarification_role_cannot_finalize"
    elif outcome == "task_result" and not any(tool_event_outcomes[ref] for ref in evidence_refs):
        status, outcome = OUTCOME_STATUS["progress"]
        check = "task_result_has_no_successful_evidence"
    elif outcome == "system_blocker" and blocked_tool in available_tool_names:
        status, outcome = OUTCOME_STATUS["recoverable_blocker"]
        check = "reported_missing_tool_is_available"
    elif outcome == "system_blocker" and blocked_tool is not None:
        check = "reported_tool_absent_from_scenario"
    elif outcome == "system_blocker" and blocked_tool is None and not evidence_refs:
        status, outcome = OUTCOME_STATUS["progress"]
        check = "system_blocker_has_no_evidence"
    elif outcome == "needs_user" and not message:
        status, outcome = OUTCOME_STATUS["progress"]
        check = "question_missing"
    if outcome in ("step_only", "recoverable_blocker"):
        message = None
    if outcome not in ("system_blocker", "recoverable_blocker"):
        blocked_tool = None
    return Artifact(
        artifact_id=artifact_id,
        artifact_type="capability_report",
        producer=role,
        status=status,
        evidence_refs=evidence_refs,
        message_to_user=message,
        task_outcome=outcome,
        blocked_tool=blocked_tool,
        outcome_check=check,
    )
