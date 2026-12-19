from __future__ import annotations

from .contracts import EpisodeState
from .current_state import deliverable_response


ROUTING_INSTRUCTIONS = (
    " Read handoff.pending_reply to decide if the current request has a deliverable response. "
    "Choose STOP when the response and cited evidence already resolve the request, or explain a genuine "
    "system-wide limitation. Dispatch a verifier only for a concrete evidence gap or conflicting result. "
    "If a role has just added evidence, route for the missing operation, not for the role that produced it. "
    "Use the dialogue and retrieved facts before asking the user. Do not repeat a tool attempt with the same "
    "inputs unless its prerequisite changed or the requested operation is still actually pending."
)

EXECUTOR_INSTRUCTIONS = (
    " The handoff identifies the most recent tool attempts and a still-current pending reply. Use the event "
    "IDs with current_state for observed values. A pending reply is a draft, so check the evidence if it "
    "conflicts with later observations. Finish the answer in this role when the current evidence already "
    "supports it. Avoid repeating successful transactions or asking for a value already supplied."
)

DIRECT_CLARIFICATION_ROUTING = (
    " A role with the relevant tools can ask for a missing user-provided value directly. Prefer that role for "
    "a known operation with a missing input. Reserve the clarification role for ambiguity about the user's goal "
    "or a question that crosses roles. After the user replies, choose the role that can act on that reply."
)

DIRECT_CLARIFICATION_EXECUTOR = (
    " You may ask the user one short question through needs_input. Ask before performing a write if required "
    "content, target or time is missing. Read the dialogue and tool facts first. For relative dates or current "
    "location, ground the current reference in an available tool or concrete user-supplied evidence. "
    "If a tool is unavailable and asking would merely restate the user's request, explain the system blocker."
)


def handoff_view(state: EpisodeState) -> dict:
    pending = deliverable_response(state)
    return {
        "recent_attempts": [
            {
                "event_id": event["event_id"],
                "role": event.get("source_role"),
                "tool": event["tool"],
                "failed": bool(event.get("error")),
            }
            for event in state.tool_events[-4:]
        ],
        "pending_reply": {
            "role": pending.producer,
            "text": pending.message_to_user,
            "evidence_event_ids": list(pending.evidence_refs),
        } if pending is not None else None,
    }
