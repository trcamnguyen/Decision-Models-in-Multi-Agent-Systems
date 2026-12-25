import json
from unittest.mock import patch

import pytest
from jsonschema import Draft202012Validator

from routerlab import ts_sr_adapter as sr
from routerlab.toolsandbox.parsing import parse_artifact

REPORT = dict(status="complete", message_to_user="Done.", evidence_event_ids=["E1"], blocked_tool=None)
TOOLS = [dict(function=dict(name=name, parameters=dict(
    type="object", properties=dict(x=dict(type="integer")), additionalProperties=False, required=["x"])))
         for name in ("first", "second")]


def decode(value, limit=2):
    return sr.decode(json.dumps(value), TOOLS, limit, 3)


def schema(tools=TOOLS, limit=2):
    value = sr.output_format(tools, limit)["json_schema"]["schema"]
    Draft202012Validator.check_schema(value)
    return Draft202012Validator(value)


@pytest.mark.parametrize("report", [
    REPORT, dict(type="response", content=REPORT), dict(type="response", content=json.dumps(REPORT)),
    dict(type="response", content="Done.", status="complete", evidence_event_ids=["E1"], blocked_tool=None)
])
def test_lossless(report):
    text, calls, message = decode(report)
    assert not calls and json.loads(text) == REPORT and message == dict(role="assistant", content=text)
    for role, events, expected in [
            ("outcome_verifier", {"E1": True}, "task_result"),
            ("outcome_verifier", {"E1": False}, "step_only"),
            ("outcome_verifier", {"E2": True}, "step_only"),
            ("clarification_specialist", {"E1": True}, "step_only")]:
        a = parse_artifact(text, role, strict=True, evidence_refs=(), artifact_id="a",
                           tool_event_outcomes=events)
        assert a.task_outcome == expected


@pytest.mark.parametrize("bad", [
    dict(type="response", content="Done."),
    dict(type="response", content="Done.", evidence_event_ids=["E1"]),
    dict(type="response", content=REPORT, extra=True),
    dict(REPORT, status="accepted"), dict(REPORT, extra=1),
    dict(REPORT, evidence_event_ids=["E1"]*5),
    dict(REPORT, message_to_user='{"action_id":0}'),
    dict(type="response", content=dict(REPORT, message_to_user=42)),
    dict(type="response", content="Question?\nAnything else?"),
    dict(type="response", content='{"status":"complete","status":"progress"}'),
    dict(REPORT, blocked_tool=float("nan")), {}, None, [],
])
def test_no_guessing(bad):
    with pytest.raises(ValueError):
        decode(bad)


def test_duplicate_key():
    with pytest.raises(ValueError, match="Duplicate"):
        sr.decode('{"type":"response","content":"Why?","content":"Ok?"}', [], 0, 0)


def test_clarification_and_native_constraints():
    q = dict(type="response", content="Which date?")
    text, calls, _ = decode(q)
    assert json.loads(text) == dict(status="needs_input", message_to_user=q["content"],
                                    evidence_event_ids=[], blocked_tool=None)
    checker = schema([], 0)
    assert checker.is_valid(q) and checker.is_valid(REPORT)
    assert checker.is_valid(dict(type="response", content="Done.", status="complete",
                                 evidence_event_ids=["E1"], blocked_tool=None))
    assert not checker.is_valid(dict(type="response", content="Done."))
    assert not checker.is_valid(dict(type="tool_calls", actions=[dict(action_id=0, arguments={"x": 1})]))


def test_order_and_budget():
    batch = dict(type="tool_calls", actions=[dict(action_id=i, arguments=dict(x=i)) for i in (1, 0)])
    assert schema().is_valid(batch)
    assert not schema(limit=1).is_valid(batch)
    expected = sr.v2.decode(json.dumps(batch), TOOLS, 2, 3)
    assert decode(batch) == expected
    assert [c["name"] for c in expected[1]] == ["second", "first"]
    for limit in [0, 1]:
        with pytest.raises(ValueError):
            decode(batch, limit)


@pytest.mark.parametrize("item", [
    dict(action_id=True, arguments=dict(x=1)), dict(action_id=-1, arguments=dict(x=1)),
    dict(action_id=2, arguments=dict(x=1)), dict(action_id=0, arguments=dict(x="1")),
    dict(action_id=0, arguments=dict(x=1, y=1)), dict(action_id=0, arguments={}),
])
def test_atomic_batch(item):
    batch = dict(type="tool_calls", actions=[dict(action_id=0, arguments=dict(x=0)), item])
    assert not schema().is_valid(batch)
    with pytest.raises(ValueError):
        decode(batch)


def test_only_format_changes():
    body = dict(model=sr.SPEC["expert"], messages=[
        dict(role="user", content="Private review of an unexecuted draft. Keep this."),
        dict(role="user", content=sr.v2.REPAIR + json.dumps(dict(visible_tools=TOOLS, max_calls=1)))],
        max_tokens=2048, temperature=0, response_format=dict(type="json_object"))
    result = sr.adapt_request(body)
    assert result == dict(body, response_format=sr.output_format(TOOLS, 1))
    assert body["response_format"] == {"type": "json_object"}
    for other in [dict(body, model=sr.SPEC["reviewer"]), dict(body, messages=body["messages"][:-1])]:
        assert sr.adapt_request(other) is other


def test_scope_and_restore_even_on_failure():
    for p, m in [("etp", "M4"), ("toolsandbox", "M2")]:
        with pytest.raises(ValueError):
            sr.unit(dict(benchmark=p, method=m), {}, None, scenarios=None)
    with patch.object(sr.systems, "unit", side_effect=TimeoutError):
        with pytest.raises(TimeoutError):
            sr.unit(dict(benchmark="toolsandbox", method="M4"), {}, None, scenarios=None)
    assert sr.v2.decode is sr._ORIGINAL and not sr._BUSY.locked()
