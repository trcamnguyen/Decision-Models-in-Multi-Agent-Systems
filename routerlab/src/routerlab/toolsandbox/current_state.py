from __future__ import annotations

import json

from . import PROTOCOL
from .continuation import DEVICE_READS, device_requirement, observed_device_state
from .contracts import Artifact, EpisodeState, TRANSACTION_TOOLS


CURRENT_STATE_CONTRACT = "current_state_v1"
TOOL_RESPONSE_CONTRACT = "current_state_v2"
OUTCOME_STATE_CONTRACT = "current_state_v3"
CURRENT_STATE_CONTRACTS = (CURRENT_STATE_CONTRACT, TOOL_RESPONSE_CONTRACT, OUTCOME_STATE_CONTRACT)


def uses_exact_tools(workflow: dict) -> bool:
    return workflow.get("state_contract") in (TOOL_RESPONSE_CONTRACT, OUTCOME_STATE_CONTRACT) or workflow.get(
        "exact_tools", False,
    )


def _action(event: dict) -> dict:
    return {
        "event_id": event["event_id"],
        "tool": event["tool"],
        "arguments": event.get("arguments", {}),
        "outcome": "failed" if event.get("error") else "succeeded",
    }


def shared_state(state: EpisodeState, *, keep_transaction_attempts: bool = False) -> dict:
    device = observed_device_state(state.tool_events, use_tool_errors=True)
    latest = {}
    for event in reversed(state.tool_events):
        if event.get("cached_from"):
            continue
        key = (event["tool"], json.dumps(event.get("arguments", {}), sort_keys=True, default=str))
        latest.setdefault(key, event)

    transaction_events = reversed(state.tool_events) if keep_transaction_attempts else latest.values()
    transactions = [
        _action(event) for event in transaction_events
        if event["tool"] in TRANSACTION_TOOLS and not event.get("cached_from")
    ]
    blockers, facts = [], []
    for event in latest.values():
        action = _action(event)
        tool, error = event["tool"], event.get("error")
        if error:
            requirement = device_requirement(str(error))
            if requirement and device[requirement[0]]["value"] is requirement[1]:
                # The original attempt is still recorded. Only its prerequisite was repaired.
                continue
            blockers.append({**action, "error": str(error)[:600]})
        elif tool not in DEVICE_READS and not event.get("mutation"):
            result = event.get("result")
            facts.append({**action, "result": str(result)[:2000] if result is not None else None})

    return {
        "device": device,
        "tool_facts": facts[:8],
        "last_action": _action(state.tool_events[-1]) if state.tool_events else None,
        "transactions": transactions,
        "active_blockers": blockers[:4],
    }


def current_payload(
    state: EpisodeState, max_steps: int, max_tools: int, *, contract: str = CURRENT_STATE_CONTRACT,
) -> dict:
    payload = {
        "protocol_version": PROTOCOL,
        "state_contract": contract,
        "task_id": state.task_id,
        "user_dialogue": state.dialogue[-16:],
        "current_state": shared_state(state, keep_transaction_attempts=contract == OUTCOME_STATE_CONTRACT),
        "budget": {
            "executor_steps_remaining": max(0, max_steps - state.executor_steps),
            "tool_calls_remaining": max(0, max_tools - state.tool_calls),
        },
    }
    if len(state.dialogue) > 16:
        initial_user = next((turn for turn in state.dialogue if turn["role"] == "user"), None)
        if initial_user is not None:
            payload["initial_user_request"] = initial_user["content"]
    if contract == TOOL_RESPONSE_CONTRACT:
        payload["coordination"] = {"response_status": response_status(state)}
    elif contract == OUTCOME_STATE_CONTRACT:
        latest = state.artifacts[-1] if state.artifacts else None
        payload["coordination"] = {
            "last_outcome": _outcome(latest),
            "reply_pending": _outcome(deliverable_response(state)),
        }
        if latest is not None and latest.task_outcome == "needs_user":
            outcome = payload["coordination"]["last_outcome"]
            outcome["question_delivered"] = latest.artifact_id in state.emitted_message_artifact_ids
            question = _normalized_text(latest.message_to_user or "")
            outcome["question_repeated"] = bool(question) and any(
                previous.artifact_id in state.emitted_message_artifact_ids
                and _normalized_text(previous.message_to_user or "") == question
                for previous in state.artifacts[:-1]
            )
    return payload


def _normalized_text(text: str) -> str:
    return " ".join(text.casefold().split())


def has_new_user_reply(dialogue: list[dict], previous_turns: int) -> bool:
    prior_messages = {
        _normalized_text(turn["content"]) for turn in dialogue[:previous_turns] if turn["role"] == "user"
    }
    return any(
        _normalized_text(turn["content"]) not in prior_messages
        for turn in dialogue[previous_turns:] if turn["role"] == "user"
    )


def _outcome(artifact: Artifact | None) -> dict | None:
    if artifact is None:
        return None
    result = {
        "kind": artifact.task_outcome,
        "role": artifact.producer,
        "evidence_event_ids": list(artifact.evidence_refs),
    }
    if artifact.blocked_tool:
        result["blocked_tool"] = artifact.blocked_tool
    if artifact.outcome_check:
        result["check"] = artifact.outcome_check
    return result


def deliverable_response(state: EpisodeState) -> Artifact | None:
    if state.pending_response is None:
        return None
    revision, artifact = state.pending_response
    if revision == state.response_revision and artifact.artifact_id not in state.emitted_message_artifact_ids:
        return artifact
    return None


def response_status(state: EpisodeState) -> str:
    artifact = deliverable_response(state)
    if artifact is not None:
        return "blocker_ready" if artifact.status == "infeasible" else "answer_ready"
    if state.clarification_revision == state.response_revision:
        return "clarification_needed"
    return "none"
