"""No paid requests, policy overrides or new expert retries."""
from types import SimpleNamespace
from unittest.mock import patch

import pytest
from routerlab import ts_sr_journal as journal


def test_partial_tool_activity_survives_but_no_answer_is_synthesized():
    state=SimpleNamespace(tool_events=[])
    write=dict(event_id="tool-1", tool="change", mutation=True, error=None)
    cached=dict(event_id="tool-2", tool="change", mutation=False, cached_from="tool-1")
    trace=dict(framework={}, tool_calls=2, trajectory=[{"executor":{"tool_calls":[write]}},
               {"executor_error":{"type":"InvalidRepair"}}])
    def dispatch(role, s):
        if not s.tool_events:
            s.tool_events.append(write)
            return
        s.tool_events.append(cached)
        raise ValueError("InvalidRepair")
    def episode():
        journal.workflow._dispatch("writer", state)
        with pytest.raises(ValueError, match="InvalidRepair"):
            journal.workflow._dispatch("writer", state)
        return (trace,{}), None, []
    with patch.object(journal.workflow,"_dispatch",dispatch), patch.object(journal.ts_sr_adapter,"unit",episode):
        (out,_),_,_=journal.unit()
        assert journal.workflow._dispatch is dispatch
        assert journal.events(out)==[write,cached]
        assert out["framework"]["event_journal"]["missing_events"]==[cached]
        assert "executor" not in out["trajectory"][1]
        assert "finalization" not in out
    out["framework"]["event_journal"]["missing_events"].append(cached)
    with pytest.raises(ValueError,match="Incomplete"):
        journal.events(out)


def test_raises_without_restarting_or_leaking_hooks():
    original=journal.workflow._dispatch
    with patch.object(journal.ts_sr_adapter,"unit",side_effect=TimeoutError) as calls:
        with pytest.raises(TimeoutError):
            journal.unit()
        calls.assert_called_once()
    assert journal.workflow._dispatch is original
    assert not journal._BUSY.locked()


def test_missing_history_is_not_a_pass():
    trace=dict(framework={},tool_calls=1,trajectory=[{"executor_error":{"type":"ValueError"}}])
    with patch.object(journal.ts_sr_adapter,"unit",return_value=((trace,{}),None,[])):
        with pytest.raises(ValueError,match="Journal mismatch"):
            journal.unit()
