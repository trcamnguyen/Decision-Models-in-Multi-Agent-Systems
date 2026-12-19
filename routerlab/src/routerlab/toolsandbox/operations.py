"""Trace-derived continuation and completion rules shared by both architectures."""

from __future__ import annotations

import ast
import json
import math
import re
from datetime import datetime, timedelta

from .continuation import DEVICE_READS, DEVICE_WRITES, device_requirement, observed_device_state
from .contracts import MUTATION_TOOLS, TRANSACTION_TOOLS
from .current_state import deliverable_response


ROUTING_INSTRUCTIONS = (
    " Use next_operation when present: it is an observed attempt, with its exact inputs and current "
    "prerequisite. When prerequisite_satisfied is true, select a role that can resume the original operation "
    "using the available tool list. Before choosing STOP, check completion and the user's whole request. "
    "A role with the relevant tools can clarify missing user input, perform its work and give the final "
    "answer. Continue with the same role when it can finish; use the evidence verifier only to reconcile "
    "a specific discrepancy or finish from evidence already collected. It cannot call tools."
)
EXECUTOR_INSTRUCTIONS = (
    " next_operation records an actual unsuccessful attempt. A fixed prerequisite makes that operation "
    "eligible to retry; it does not mean the operation succeeded. Resume it if it is still relevant and "
    "you have the tool. Skip device reads when its current value is already known. Reuse completed actions "
    "and results from the state. Before answering, check the exact lookup filter, target, time and unit "
    "against the request. An empty result supports an answer only for the filter actually used. If you "
    "can answer from valid evidence, set complete and include the answer now. If a genuine system "
    "limitation prevents completion, give the user a concise explanation with infeasible. "
    "Avoid repeating the same question if the latest user reply did not supply the requested detail."
)
VERIFIER_CARD = (
    "Read only the dialogue and recorded evidence, without tools. Reconcile a specific mismatch or "
    "finish a supported answer. If evidence is missing, report the relevant observation and blocked tool "
    "without inventing a result or suggesting a role."
)

GROUNDED_ROLE = {
    "single_agent": "Handle the user's request with the available tools.",
    "clarification_specialist": "Ask for the specific intent or input the user still needs to supply.",
    "personal_context_retriever": "Read the relevant contacts, messages or reminders and resolve their time filters.",
    "world_information_retriever": "Resolve world facts, locations, conversions and calendar questions.",
    "device_state_recovery_specialist": "Inspect or change the device setting that blocks the pending operation.",
    "transactional_action_executor": "Resolve the target and fields, then perform the requested write exactly once.",
    "outcome_verifier": VERIFIER_CARD,
}
GROUNDING_CONTEXT = (
    " A reminder requires what to remember and the requested time or trigger. If either is missing, ask for that "
    "detail before writing. A time by itself is not reminder content. For a relative date, obtain the date now "
    "from an available clock or an explicit reference from the user before calculating dates or record filters. "
    "For one's current location, get the device coordinates or use coordinates actually supplied by the user. "
    "Never try a guessed city or coordinate pair, including (0, 0) as a placeholder. If a necessary tool is absent "
    "and the user cannot reasonably supply its result, explain the exact limitation. A null lookup does not "
    "support a positive factual answer. When a tool proposal is rejected, follow the stated corrective action "
    "instead of trying the same type of input again. observed_clock derives calendar dates and bounds from "
    "the observed timestamp. Use the full yesterday interval for a calendar-day lookup. Filter the record's "
    "creation time only when asked when it was created; filter its scheduled time when asked when it was due. "
    "The most recent existing record is at or before now. Read an appropriate range and compare the timestamps "
    "of the returned records instead of using now as the lower bound."
)


def grounded_executor_prompt(role: str) -> str:
    return (
        GROUNDED_ROLE[role] + " Work on the current user request. Read the dialogue and the latest observations. "
        "Use only your tools. If next_operation is eligible to retry and still relevant, continue it with the "
        "recorded parameters. Match any final result to the target, content, time and units the user requested.\n"
        'Return JSON with keys "status", "message_to_user", "evidence_event_ids", and "blocked_tool". '
        "Use needs_input and put one specific question in message_to_user when required information is missing "
        "and the user can supply it. Do this immediately instead of returning an empty progress object. "
        "Use complete with a user-facing answer for a lookup, or confirmation for a successful write. Cite "
        "the supporting event IDs. Use infeasible with a concise user-facing explanation if the system ultimately "
        "cannot do the work. Name the unavailable blocked_tool when known. Use recoverable_blocker when a tool "
        "or device setting can resolve an observed obstacle. Use progress when you performed a useful intermediate "
        "step. For progress and recoverable_blocker leave message_to_user null. Use null for an unknown blocked_tool."
        + ("" if role == "device_state_recovery_specialist" else GROUNDING_CONTEXT)
    )


def operation_key(tool: str, arguments: dict) -> tuple[str, str]:
    return tool, json.dumps(arguments, sort_keys=True, ensure_ascii=False, default=str)


def pending_operation(state, device: dict) -> dict | None:
    """Keep the original failed call visible even after its device prerequisite is fixed."""
    successful = set()
    for event in reversed(state.tool_events):
        tool, args = event["tool"], event["arguments"]
        key = operation_key(tool, args)
        if not event.get("error"):
            successful.add(key)
            continue
        if key in successful or event.get("cached_from") or tool in DEVICE_READS:
            continue
        if requirement := device_requirement(str(event["error"])):
            setting, value = requirement
            if tool in DEVICE_WRITES:
                # A later setting change can fulfil a failed setter indirectly.
                if device[DEVICE_WRITES[tool]]["value"] is args.get("on"):
                    continue
            observed = device[setting]
            return {
                "tool": tool,
                "arguments": args,
                "failed_event_id": event["event_id"],
                "prerequisite": {
                    "setting": setting, "required_value": value,
                    "observed_value": observed["value"], "event_id": observed["event_id"],
                },
                "prerequisite_satisfied": observed["value"] is value,
            }
    return None


def completion(state, operation: dict | None) -> str:
    if deliverable_response(state) is not None:
        return "reply_ready"
    if not state.artifacts:
        return "open"
    latest = state.artifacts[-1]
    if latest.task_outcome == "needs_user":
        return "awaiting_resolution"
    cited = set(latest.evidence_refs)
    proved_write = any(
        event["event_id"] in cited and not event.get("error")
        and (event["tool"] in TRANSACTION_TOOLS or event["tool"] in DEVICE_WRITES)
        for event in state.tool_events
    )
    if latest.task_outcome == "task_result" and proved_write and operation is None:
        return "action_completed"
    return "operation_pending" if operation is not None else "reply_or_action_missing"


def operation_payload(payload: dict, state, *, for_router: bool = False) -> None:
    payload.pop("task_id", None)
    current = payload["current_state"]
    # Duplicate proposals remain in the trace but do not take up space in the shared evidence.
    current["transactions"] = current["transactions"][:8]
    next_operation = pending_operation(state, current["device"])
    payload["next_operation"] = next_operation
    payload["completion"] = completion(state, next_operation)
    if for_router:
        candidate = deliverable_response(state)
        payload["pending_reply"] = candidate.message_to_user if candidate else None


def _observed_clock(state):
    return next((
        event for event in reversed(state.tool_events)
        if event["tool"] == "get_current_timestamp" and not event.get("error")
    ), None)


def clock_view(state) -> dict | None:
    event = _observed_clock(state)
    if event is None:
        return None
    now = float(event["result"])
    today = datetime.fromtimestamp(now).replace(hour=0, minute=0, second=0, microsecond=0)
    yesterday = today - timedelta(days=1)
    tomorrow = today + timedelta(days=1)
    return {
        "event_id": event["event_id"],
        "now_timestamp": now,
        "today_local": today.date().isoformat(),
        "tomorrow_local": tomorrow.date().isoformat(),
        "yesterday_local": {
            "date": yesterday.date().isoformat(),
            "start_timestamp": yesterday.timestamp(),
            "end_exclusive_timestamp": today.timestamp(),
        },
    }


def _observed_coordinates(state, args: dict) -> bool:
    latitude, longitude = args.get("latitude"), args.get("longitude")
    if not all(type(value) in (int, float) and math.isfinite(value) for value in (latitude, longitude)):
        return False

    def matches(lat, lon):
        return type(lat) in (int, float) and type(lon) in (int, float) and (
            math.isclose(latitude, lat, abs_tol=0.001) and math.isclose(longitude, lon, abs_tol=0.001)
        )

    for turn in state.dialogue:
        if turn["role"] == "user":
            numbers = [float(x) for x in re.findall(r"(?<![\w.])[-+]?\d+(?:\.\d+)?", turn["content"])]
            if any(matches(lat, lon) or matches(lon, lat) for lat, lon in zip(numbers, numbers[1:])):
                return True
    for event in reversed(state.tool_events):
        if event.get("error") or event["tool"] not in {"get_current_location", "search_location_around_lat_lon"}:
            continue
        value = event.get("result")
        if isinstance(value, str):
            try:
                value = ast.literal_eval(value)
            except (ValueError, SyntaxError):
                continue
        for item in value if isinstance(value, list) else [value]:
            if isinstance(item, dict) and matches(item.get("latitude"), item.get("longitude")):
                return True
    return False


_CALENDAR_TEXT = re.compile(
    r"\b(?:add|set|create|remind|reminder|for|a|the|me|at|on|am|pm|today|tomorrow|tonight|"
    r"monday|tuesday|wednesday|thursday|friday|saturday|sunday)\b|[\d\W_]+",
    re.I,
)


def _reminder_issue(state, tool_name: str, args: dict) -> str | None:
    if tool_name not in ("add_reminder", "modify_reminder"):
        return None
    content = args.get("content")
    if tool_name == "add_reminder" and isinstance(content, str):
        without_meridiem = re.sub(r"(?<=\d)(am|pm)\b", "", content, flags=re.I)
        if not _CALENDAR_TEXT.sub("", without_meridiem):
            return "The proposed reminder contains only scheduling words. Ask what the user wants to be reminded to do."
    timestamp = args.get("reminder_timestamp")
    if type(timestamp) not in (int, float) or not math.isfinite(timestamp):
        return None
    turns = [turn["content"] for turn in state.dialogue if turn["role"] == "user"]
    clock = _observed_clock(state)
    if not clock:
        return None
    current = float(clock["result"])
    user_text = " ".join(turns)
    if abs(timestamp - current) < 1 and not re.search(r"\b(?:now|immediately)\b", user_text, re.I):
        return "The proposed timestamp is the current moment. Ask for the intended time if the user has not given one."
    last = turns[-1] if turns else ""
    if re.search(r"\btomorrow\s+(?:at\s+)?\d", last, re.I) and not re.search(r"\bafter tomorrow\b", last, re.I):
        try:
            tomorrow = datetime.fromtimestamp(current).date() + timedelta(days=1)
            date_matches = datetime.fromtimestamp(timestamp).date() == tomorrow
        except (OverflowError, ValueError, OSError):
            return None  # The upstream tool validates supported timestamps.
        if not date_matches:
            return f"The proposed timestamp is not on {tomorrow.isoformat()}, tomorrow according to the observed clock. Recompute the date."
    return None


def _harness_answer(environment, role: str, call: dict, state, *, grounding: bool = False) -> dict | None:
    """Answer a duplicate or ungrounded call without the environment; None means it must run."""
    name = call.get("name")
    tool = environment.available_tools(role).get(name)
    args = call.get("arguments")
    if tool is not None and isinstance(args, dict):
        tool_name = tool.__name__
        rejection = None
        if grounding and tool_name == "search_lat_lon" and not _observed_coordinates(state, args):
            knows_location_tool = any(
                "get_current_location" in names for names in environment.available_tools_by_role(
                    single_agent=role == "single_agent"
                ).values()
            )
            if knows_location_tool:
                reason = "Get current coordinates from the location tool or ask for an explicit coordinate pair."
            else:
                reason = "The current-location tool is unavailable. If users cannot supply the pair, explain the blocker."
            rejection = ("unobserved_coordinates", "This coordinate pair has no observed source. " + reason)
        if grounding and (issue := _reminder_issue(state, tool_name, args)):
            rejection = ("reminder_input_unresolved", issue)
        if rejection:
            kind, message = rejection
            return {
                "event_id": f"tool-{state.tool_calls + 1}",
                "tool": tool_name,
                "arguments": args,
                "mutation": False,
                "error": message,
                "rejected_proposal": kind,
            }
        previous = None
        if tool_name in TRANSACTION_TOOLS:
            previous = next((
                event for event in reversed(state.tool_events)
                if event["tool"] == tool_name and event["arguments"] == args
                and not event.get("error") and not event.get("cached_from")
            ), None)
        elif tool_name in DEVICE_WRITES and type(args.get("on")) is bool:
            setting = DEVICE_WRITES[tool_name]
            observed = observed_device_state(state.tool_events, use_tool_errors=True)[setting]
            if observed["value"] is args["on"]:
                previous = next(event for event in state.tool_events if event["event_id"] == observed["event_id"])
        if previous is not None:
            return {
                "event_id": f"tool-{state.tool_calls + 1}",
                "tool": tool_name,
                "arguments": args,
                "result": previous.get("result") if tool_name in TRANSACTION_TOOLS else str(args["on"]),
                "mutation": False,
                "cached_from": previous["event_id"],
            }
    return None


def guarded_tool_call(environment, role: str, call: dict, state, *, grounding: bool = False) -> dict:
    """Account for duplicate write attempts while reusing the actual observation."""
    answer = _harness_answer(environment, role, call, state, grounding=grounding)
    return answer or environment.execute_tool_calls(role, [call], start_index=state.tool_calls)[0]


def proposes_write(environment, role: str, calls: list[dict], state, *, grounding: bool = False) -> bool:
    """True if running these calls could change the world state."""
    for call in calls:
        tool = environment.available_tools(role).get(call.get("name"))
        if tool is None or tool.__name__ not in MUTATION_TOOLS:
            continue
        answer = _harness_answer(environment, role, call, state, grounding=grounding)
        # Earlier calls of the same group may resolve what the harness would refuse now.
        if answer is None or (answer.get("rejected_proposal") and len(calls) > 1):
            return True
    return False


def dispatch_boundary(event: dict, prior: list[dict], device: dict) -> str | None:
    if event.get("rejected_proposal") and any(
        entry.get("rejected_proposal") == event["rejected_proposal"] for entry in prior
    ):
        return "repeated_input_rejection"
    if event.get("cached_from"):
        return "already_completed_write"
    if device_requirement(str(event.get("error", ""))):
        return "device_prerequisite_blocked"
    if not event.get("error") and event["tool"] in TRANSACTION_TOOLS:
        return "transaction_applied"
    if event["tool"] in DEVICE_WRITES and not event.get("error"):
        if device[DEVICE_WRITES[event["tool"]]]["source"] == "successful_write":
            return "device_setting_changed"
    if any(
        entry["tool"] == event["tool"] and entry["arguments"] == event["arguments"]
        and entry.get("result") == event.get("result") and entry.get("error") == event.get("error")
        for entry in prior
    ):
        return "same_tool_result_repeated"
    return None
