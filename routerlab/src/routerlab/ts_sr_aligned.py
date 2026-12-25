"""ToolSandbox validation only. Same flat generation schema, aligned private repair prompt."""
import json
from unittest.mock import patch

from . import ts_sr_adapter as sr, ts_sr_flat, ts_sr_journal, ts_user_turn
from .litemas_v2 import SPEC, toolsandbox as v2
from .toolsandbox.parsing import OUTCOME_ARTIFACT_SCHEMA
from .ts_combined import MANIFEST

VERSION = "ts-sr-flat-turn-v2"
RUN = "ts_aligned_validation_s42"
REPORT = (
    "Private repair of the rejected unexecuted draft. Apply the latest review to the current "
    "request and observations. Return one JSON object only. "
    "For an answer, question, limitation or progress update, return the report directly with "
    "exactly these keys: status, message_to_user, evidence_event_ids, blocked_tool. "
    "Use the original status rules. For needs_input put one specific question in message_to_user. "
    "Cite only observed event IDs (at most four). Use [] without evidence and null for an unknown blocked_tool. "
    "Do not wrap or quote the report."
)
BATCH = (
    ' Only when a tool is needed, return an object with type set to "tool_calls" and an actions array instead. '
    "Each action needs an integer action_id (zero-based index in visible_tools) and an arguments object "
    "matching that tool. Keep the required order and use 1 to max_calls actions. "
    "Never put a report or clarification question in tool arguments."
)


def adapt_request(body):
    request = _previous_request(body)
    if request is body:
        return body
    messages = body["messages"]
    info = json.loads(messages[-1]["content"][len(v2.REPAIR):], object_pairs_hook=v2.unique)
    fmt = ts_sr_flat.flat_format(request["response_format"])
    can_call = bool(info["visible_tools"] and info["max_calls"] > 0)
    if can_call != ("anyOf" in fmt["json_schema"]["schema"]):
        raise ValueError("Repair prompt and tool availability disagree")
    instruction = REPORT + (BATCH if can_call else " Only a report is allowed.")
    last = dict(messages[-1], content=instruction + "\n" + json.dumps(info, ensure_ascii=False))
    return dict(request, messages=[*messages[:-1], last], response_format=fmt)


def decode(raw, tools, remaining, prefix):
    obj = json.loads(raw, object_pairs_hook=v2.unique)
    if not isinstance(obj, dict):
        raise ValueError("Expected a report or tool batch")
    if set(obj) == set(OUTCOME_ARTIFACT_SCHEMA["required"]):
        # Use the frozen report checks, including protection against private envelope leakage.
        return _previous_decode(raw, tools, remaining, prefix)
    if obj.get("type") != "tool_calls":
        raise ValueError("Expected a flat report or tool batch")
    return sr._ORIGINAL(raw, tools, remaining, prefix)


_previous_request, _previous_decode = sr.adapt_request, sr.decode


def _run(context, task, send, *, scenarios, gates):
    # Inside the isolated dialogue worker. Keep the original pilot modules unchanged on disk.
    if sr.adapt_request is not _previous_request or sr.decode is not _previous_decode:
        raise RuntimeError("Unexpected SR override")
    with patch.object(sr, "adapt_request", adapt_request), patch.object(sr, "decode", decode):
        return ts_sr_journal.unit(context, task, send, scenarios=scenarios, gates=gates)


def unit(context, task, send, *, scenarios, gates=None):
    ids = {row["task_id"] for row in json.loads(MANIFEST.read_bytes())["episodes"]}
    if (len(ids) != 13 or context.get("task") not in ids or context["task"] != task["task_id"]
            or context.get("benchmark") != "toolsandbox" or context.get("method") != "M4"
            or context.get("router") not in SPEC["routers"] or context.get("seed") != 42
            or context.get("split") != "validation13" or context.get("phase") not in ("offline", "pilot")
            or (context["phase"] == "pilot" and context.get("run") != RUN)):
        raise ValueError("Only M4 validation is allowed")
    result, ledger, replies = ts_user_turn._with_turns(
        context, task, send, scenarios=scenarios, gates=gates, runner=_run)
    trace = result[0]
    trace["dialogue_adapter"] = "ts-user-turn-1"
    fw = trace["framework"]
    fw["sr_adapter"] = VERSION
    if fw["sr_requests"] != sum("sr_raw" in c for c in fw["checks"]):
        raise ValueError("Unmatched repair")
    return result, ledger, replies
