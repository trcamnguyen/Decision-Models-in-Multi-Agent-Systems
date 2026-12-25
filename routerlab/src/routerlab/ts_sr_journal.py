"""Opt-in offline/isolated TS-M4 journal. Never edit policy, prompts or released responses."""
from contextlib import contextmanager
from copy import deepcopy
from threading import Lock, get_ident
from unittest.mock import patch

from . import ts_sr_adapter
from .toolsandbox import workflow

_BUSY = Lock()


@contextmanager
def capture():
    """Capture already executed events before native dispatch can drop its local audit."""
    if not _BUSY.acquire(blocking=False):
        raise RuntimeError("One ToolSandbox episode per process")
    owner = get_ident()
    original = workflow._dispatch
    out = []

    def dispatch(role, state, *args, **kwargs):
        start = len(state.tool_events)
        try:
            return original(role, state, *args, **kwargs)
        finally:
            if get_ident() == owner:
                out.extend(state.tool_events[start:])

    try:
        with patch.object(workflow, "_dispatch", dispatch):
            yield out
    finally:
        _BUSY.release()


def unit(*args, **kwargs):
    """Attach missing events only after scoring. No fabricated executor or completion."""
    with capture() as observed:
        result, ledger, replies = ts_sr_adapter.unit(*args, **kwargs)
    trace, _ = result
    present = {event["event_id"]: event for step in trace["trajectory"]
               for event in step.get("executor", {}).get("tool_calls", [])}
    if (len(observed) != trace["tool_calls"] or
            len({e["event_id"] for e in observed}) != len(observed) or
            any(present.get(e["event_id"], e) != e for e in observed) or
            not set(present).issubset(e["event_id"] for e in observed)):
        raise ValueError("Journal mismatch")
    trace["framework"]["event_journal"] = dict(
        version="ts-dispatch-1", count=len(observed),
        missing_events=deepcopy([e for e in observed if e["event_id"] not in present]))
    return result, ledger, replies


def events(trace):
    """Read without inference. Never treat proposals or reviewer claims as effects."""
    journal = trace["framework"]["event_journal"]
    rows = [e for step in trace["trajectory"] for e in step.get("executor", {}).get("tool_calls", [])]
    rows.extend(journal["missing_events"])
    by_id = {x["event_id"]: x for x in rows}
    if len(by_id) != len(rows) or len(rows) != journal["count"] or len(rows) != trace["tool_calls"]:
        raise ValueError("Incomplete event history")
    return [by_id[f"tool-{i+1}"] for i in range(len(rows))]
