"""Complete an empty reply from a finished read-only executor result."""

from __future__ import annotations

import json
from dataclasses import replace

from .contracts import Artifact, EpisodeState, TRANSACTION_TOOLS


_READING_ROLES = {
    "device_state_recovery_specialist", "outcome_verifier", "personal_context_retriever",
    "world_information_retriever",
}
_EMPTY_TOOL_RESULTS = {"", "None", "null", "[]", "{}", "''", '""'}
_SCHEMA = {
    "type": "object",
    "properties": {"message_to_user": {"type": ["string", "null"]}},
    "required": ["message_to_user"],
    "additionalProperties": False,
}
_INSTRUCTIONS = (
    "Complete the missing reply for the user's current request, using only the supplied successful tool "
    "observations and dialogue. Reply in the user's language. Give the answer directly when the evidence "
    "fully supports it. Return null when the observation answers only part of the request, a requested action "
    "has not happened, the target or time is ambiguous, or the result needs another tool. Never infer a missing "
    "date, location, identity, value or unit. Return only the JSON object with message_to_user."
)


def reply_fill_evidence(state: EpisodeState, artifact: Artifact) -> list[dict]:
    if artifact.task_outcome != "task_result" or artifact.message_to_user or artifact.producer not in _READING_ROLES:
        return []
    if any(step.get("executor", {}).get("reply_fill") for step in state.trajectory):
        return []
    if any(event["tool"] in TRANSACTION_TOOLS and not event.get("error") for event in state.tool_events):
        return []
    refs = set(artifact.evidence_refs)
    cited = [event for event in state.tool_events if event["event_id"] in refs and not event.get("error")]
    if not cited or any(event.get("mutation") for event in cited):
        return []
    return [
        {
            "event_id": event["event_id"],
            "tool": event["tool"],
            "arguments": event.get("arguments", {}),
            "result": str(event["result"])[:1800],
        }
        for event in cited if str(event.get("result")).strip() not in _EMPTY_TOOL_RESULTS
    ]


def fill_read_reply(state: EpisodeState, artifact: Artifact, client, *, deadline: float,
                    timeout: float, provider: dict | None = None) -> tuple[Artifact, dict | None]:
    evidence = reply_fill_evidence(state, artifact)
    if not evidence:
        return artifact, None
    messages = [
        {"role": "system", "content": _INSTRUCTIONS},
        {"role": "user", "content": json.dumps({
            "user_dialogue": state.dialogue,
            "cited_observations": evidence,
        }, ensure_ascii=False)},
    ]
    try:
        response = client.call(
            messages, max_tokens=256, deadline=deadline, timeout=timeout, tools=None,
            response_format={"type": "json_schema", "json_schema": {
                "name": "read_reply", "strict": True, "schema": _SCHEMA,
            }},
            extra_body={"reasoning": {"enabled": False}, "provider": {**(provider or {}), "require_parameters": True}},
        )
    except Exception as exc:
        # A failed optional completion must preserve the original executor outcome.
        return artifact, {"outcome": "request_failed", "error": type(exc).__name__, "usage": {}}
    attempt = {"outcome": "declined", "usage": response["usage"]}
    try:
        value = json.loads(response["text"])
    except (ValueError, TypeError):
        return artifact, {**attempt, "outcome": "invalid_reply"}
    if not isinstance(value, dict) or set(value) != {"message_to_user"} or response.get("tool_calls"):
        return artifact, {**attempt, "outcome": "invalid_reply"}
    reply = value["message_to_user"]
    if isinstance(reply, str) and reply.strip():
        return replace(artifact, message_to_user=reply.strip()[:1000]), {**attempt, "outcome": "filled"}
    return artifact, attempt
