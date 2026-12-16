"""Observable evidence for optional router-only policy variants."""

from .continuation import device_requirement

TERMINAL = "terminal"
PROGRESS = "progress"

ROUTING_REVIEW_INSTRUCTIONS = {
    TERMINAL: (
        " Evaluate the current pending reply at this decision. Match its claims to the cited observations "
        "and compare the result with the user's full request. If the evidence already covers it, choose STOP "
        "now, including a tool write confirmed for the right target and parameters or a genuine system-wide "
        "blocker. Call a verifier only for a specific unresolved or contradictory claim you can check. "
        "A missing user parameter or unfinished action requires the appropriate executor, not routine verification. "
        "A successful tool call alone does not prove the reply's claim."
    ),
    PROGRESS: (
        " Choose a role capable of carrying out the remaining operation with the tools currently available. "
        "When a device condition has been restored, return to the operation it had blocked, unless another "
        "observed prerequisite still prevents it. Do not send the device role to re-fix an already-satisfied "
        "condition. When the last role made no progress, check whether a new tool result or user turn enables "
        "a retry. With no new evidence, switch to a role with a relevant capability, ask a targeted question "
        "the user can answer, or finish with a grounded blocker reply if one is ready."
    ),
}


def routing_review_view(mode, state, payload):
    if mode == TERMINAL:
        pending = payload["handoff"]["pending_reply"]
        if pending is None:
            return None
        refs = set(pending["evidence_event_ids"])
        return {
            "cited_observations": [
                {
                    "event_id": event["event_id"],
                    "tool": event["tool"],
                    "arguments": event.get("arguments", {}),
                    "result": str(event.get("result"))[:800],
                    "error": event.get("error"),
                }
                for event in state.tool_events if event["event_id"] in refs
            ],
        }

    device = payload["current_state"]["device"]
    restored = {}
    for event in reversed(state.tool_events):
        requirement = device_requirement(str(event.get("error") or ""))
        if requirement is None:
            continue
        field, required = requirement
        observed = device[field]
        if observed["value"] is required:
            restored.setdefault((event["tool"], field), {
                "blocked_tool": event["tool"],
                "condition": field,
                "current_value": required,
                "failed_event_id": event["event_id"],
                "latest_observation_event_id": observed.get("event_id"),
            })
    return {
        "restored_conditions": list(restored.values())[:3],
        "recent_dispatches": [
            {"role": step["role"], "progress": step["progress"]}
            for step in state.step_evidence[-3:]
        ],
    }
