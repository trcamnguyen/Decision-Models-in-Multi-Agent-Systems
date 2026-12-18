"""Mammoth Pilot54. Rich public evidence and remaining native budget."""
from dataclasses import replace
import json
from unittest.mock import patch

from . import tau2_dynamic_v3 as base
from . import tau2_dynamic as d

ROUTER = replace(d.ROUTER, checkpoint="baseten/mammoth-1", context_limit=16384)
CONTRACT = base.CONTRACT
_base_attach = base.attach
MAX_CHARS = 34000


def view(messages, previous, remaining):
    """Preserve every customer request and tool action. No hidden user device data."""
    events = []
    for i, msg in enumerate(messages):
        row, = base.public_messages(msg)
        if row["role"] == "assistant" and not row.get("tool_calls") and i < len(messages)-10:
            continue
        event = dict(ref=f"e{i}", source=row["role"])
        if row.get("tool_calls"):
            event["calls"] = [dict(name=c["name"], args=c["arguments"]) for c in row["tool_calls"]]
        else:
            event["text"] = row.get("content") or ""
        if row["role"] == "tool":
            event["error"] = row["error"]
        events.append(event)
    # Prefer complete results. Shorten only the largest tool observations if needed.
    excess = len(json.dumps(events, ensure_ascii=False)) - MAX_CHARS
    for e in sorted((x for x in events if x["source"] == "tool"),
                    key=lambda x: len(x["text"]), reverse=True):
        if excess <= 0:
            break
        size = len(e["text"])
        remove = min(excess + 80, size - 800)
        if remove > 0:
            keep = size - remove
            e.update(text=e["text"][:keep//2]+" ... "+e["text"][-(keep-keep//2):], clipped=True)
            excess -= remove - 40
    return dict(remaining_native_steps=remaining, previous_specialist=previous, public_events=events)


def attach(obj, bundle):
    with patch.object(d, "ROUTER", ROUTER):
        _base_attach(obj, bundle)
    native_step = obj.step

    def step():
        def project(messages, previous):
            return view(messages, previous, obj.max_steps - obj.step_count)
        with patch.object(d, "view", project):
            native_step()

    obj.step = step
    return obj
