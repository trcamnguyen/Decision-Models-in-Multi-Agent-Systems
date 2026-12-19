"""Agent-visible, deterministic projection. No task, environment or evaluator input."""
from __future__ import annotations

import json

from .contracts import ACTIONS, CARDS, ROLES, allowed_tools


class ProtocolViolation(ValueError):
    """An invalid assistant/router proposal; not an infrastructure retry."""


class NativeInputViolation(ProtocolViolation):
    """Unexpected native visibility/history; treat as a harness failure."""


def field(obj, name, default=None):
    return obj.get(name, default) if isinstance(obj, dict) else getattr(obj, name, default)


def reported_cost(message):
    # The pinned tau2 LiteLLM adapter substitutes 0.0 on a pricing lookup
    # failure. Only count explicit provider usage, including a genuine zero.
    usage = (field(message, "raw_data") or {}).get("usage") or {}
    cost = usage.get("cost", usage.get("cost_usd"))
    return float(cost) if isinstance(cost, (int, float)) and cost >= 0 else None


def public_messages(message):
    """Flatten a native message into whitelisted observed fields, fail closed on hidden calls."""
    nested = field(message, "tool_messages")
    if nested is not None:
        return [item for child in nested for item in public_messages(child)]
    role = field(message, "role")
    calls = field(message, "tool_calls")
    if role == "user":
        if calls is not None or field(message, "is_audio", False):
            raise NativeInputViolation("Private caller tool invocation or non-text message in assistant input")
        return [{"role": "user", "content": field(message, "content") or ""}]
    if role == "tool":
        if field(message, "requestor") != "assistant":
            raise NativeInputViolation("Private user tool result in assistant input")
        return [{"role": "tool", "id": field(message, "id"), "content": field(message, "content"),
                 "error": bool(field(message, "error", False)),
                 "execution_status": field(message, "execution_status", "executed")}]
    if role == "assistant":
        row = {"role": "assistant", "content": field(message, "content") or ""}
        if calls is not None:
            if any(field(c, "requestor") != "assistant" for c in calls):
                raise ProtocolViolation("Non-assistant tool call in assistant history")
            row["tool_calls"] = [{"id": field(c, "id"), "name": field(c, "name"),
                                  "arguments": field(c, "arguments")} for c in calls]
        return [row]
    raise NativeInputViolation(f"Unexpected role in assistant history: {role!r}")


def validate_proposal(message, names, *, allow_stop=False, stop_marker=None):
    if field(message, "role") != "assistant":
        raise ProtocolViolation("Worker returned non-assistant message")
    rows = public_messages(message)
    row = rows[0]
    content = row["content"].strip()
    calls = row.get("tool_calls")
    if content and calls is not None:
        raise ProtocolViolation("Mixed text and function call")
    if calls is None:
        if not content or (stop_marker and content == stop_marker and not allow_stop):
            raise ProtocolViolation("Empty or unauthorized STOP message")
        return row
    if len(calls) != 1:
        raise ProtocolViolation("Exactly one assistant tool call per turn is required")
    call = calls[0]
    if call["name"] not in names or not isinstance(call["arguments"], dict) or not call["id"]:
        raise ProtocolViolation("Unauthorized or malformed assistant tool call")
    return row


def _key(call):
    return (call["name"], json.dumps(call["arguments"], sort_keys=True, ensure_ascii=False))


def routing_state(history, names, *, assistant_turns, max_native_steps, last_role=None):
    """History consists only of public_messages outputs, never native task IDs."""
    conversation, evidence, calls, pending, events = [], [], {}, {}, []
    for row in history:
        if row["role"] in ("user", "assistant") and row.get("content"):
            conversation.append({"role": row["role"], "content": row["content"]})
        for call in row.get("tool_calls", []):
            calls[call["id"]] = call
            pending[_key(call)] = {"tool": call["name"], "arguments": call["arguments"], "status": "awaiting_result"}
        if row["role"] != "tool":
            continue
        call = calls.get(row["id"])
        if not call:
            raise NativeInputViolation("Assistant tool result without matching visible call")
        event = {"call_id": row["id"], "tool": call["name"], "arguments": call["arguments"],
                 "result": row["content"], "error": row["error"], "execution_status": row["execution_status"]}
        events.append(event)
        if row["error"] or row["execution_status"] != "executed":
            pending[_key(call)] = {**event, "status": "failed_or_rejected"}
        else:
            pending.pop(_key(call), None)
            evidence.append(event)
    # Recent messages include the user's latest actual response; all tool
    # observations remain in native executor history, with byte-bounded router view.
    def compact(event):
        return {**event, "result": str(event.get("result") or "")[:1000]}
    # Keep the initial user utterance even when a long conversation is windowed.
    initial = next((m for m in conversation if m["role"] == "user"), None)
    return {
        "initial_user_message": initial,
        "conversation": [{**m, "content": m["content"][:1500]} for m in conversation[-12:]],
        "evidence": [compact(e) for e in evidence[-8:]],
        "pending_operations": [compact(e) for e in list(pending.values())[-6:]],
        "recent_events": [compact(e) for e in events[-6:]],
        "agent_profiles": CARDS,
        "available_tools_by_role": {r: allowed_tools(r, names) for r in ROLES},
        "allowed_actions": list(ACTIONS),
        "coordination": {"last_role": last_role, "assistant_turns": assistant_turns},
        "budget": {"native_max_steps": max_native_steps, "assistant_tool_calls_so_far": len(calls)},
    }
