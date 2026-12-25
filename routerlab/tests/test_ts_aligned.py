import json
from copy import deepcopy
from unittest.mock import patch

import pytest
from jsonschema import Draft202012Validator

from routerlab import ts_sr_aligned as a, ts_sr_adapter as previous, ts_sr_journal
from routerlab.litemas_v2 import SPEC, toolsandbox as v2
from routerlab.toolsandbox.parsing import OUTCOME_ARTIFACT_SCHEMA, parse_artifact

TOOLS=[dict(function=dict(name="lookup",parameters=dict(type="object",properties={"id":{"type":"integer"}},
            additionalProperties=False,required=["id"])))]
REPORT=dict(status="complete",message_to_user="Done.",evidence_event_ids=["tool-1"],blocked_tool=None)
ACTION=dict(type="tool_calls",actions=[dict(action_id=0,arguments=dict(id=4))])


def body(tools,limit):
    return dict(model=SPEC["expert"],tools=None,response_format={"type":"json_object"},max_tokens=2048,
                messages=[dict(role="system",content="unchanged"),dict(role="user",content="request"),
                          dict(role="user",content="Private review of an unexecuted draft. First review."),
                          dict(role="user",content="Private review of an unexecuted draft. Second review."),
                          dict(role="user",content=v2.REPAIR+json.dumps(dict(visible_tools=tools,max_calls=limit)))])


@pytest.mark.parametrize("tools,limit", [([],0),(TOOLS,0),(TOOLS,1),(TOOLS,7)])
def test_schema_and_prompt(tools,limit):
    original=body(tools,limit)
    saved=deepcopy(original)
    req=a.adapt_request(original)
    assert original==saved and req["messages"][:-1]==original["messages"][:-1]
    assert req["tools"] is None and req["max_tokens"]==2048
    prompt,wire=req["messages"][-1]["content"].split("\n",1)
    assert json.loads(wire)==dict(visible_tools=tools,max_calls=limit)
    assert '"response"' not in prompt and v2.REPAIR not in prompt
    assert all(k in prompt for k in OUTCOME_ARTIFACT_SCHEMA["required"])
    assert ("action_id" in prompt)==bool(limit)
    schema=req["response_format"]["json_schema"]["schema"]
    assert req["response_format"]==a.ts_sr_flat.flat_format(previous.output_format(tools,limit))
    Draft202012Validator.check_schema(schema)
    validate=Draft202012Validator(schema).is_valid
    assert validate(REPORT) and validate(ACTION)==bool(limit)
    assert not validate(dict(type="response",content=json.dumps(REPORT)))


@pytest.mark.parametrize("status",list(OUTCOME_ARTIFACT_SCHEMA["properties"]["status"]["enum"]))
def test_parse_all_statuses(status):
    obj=dict(REPORT,status=status)
    if status in ("progress","recoverable_blocker"):
        obj["message_to_user"]=None
    if status=="needs_input":
        obj["message_to_user"]="Which record?"
    text,calls,assistant=a.decode(json.dumps(obj),TOOLS,1,1)
    assert not calls and json.loads(text)==obj and assistant["content"]==text
    artifact=parse_artifact(text,"personal_context_retriever",strict=True,artifact_id="a",evidence_refs=(),
                            tool_event_outcomes={"tool-1":True})
    assert artifact.message_to_user==obj["message_to_user"]


@pytest.mark.parametrize("bad",[
    dict(type="response",content=REPORT),dict(type="response",content=json.dumps(REPORT)),
    dict(type="response",content="Which record?"),dict(REPORT,type="response"),dict(REPORT,extra=True),
    dict(REPORT,evidence_event_ids=["x"]*5),dict(REPORT,message_to_user=json.dumps(ACTION)),
    dict(ACTION,actions=[]),dict(ACTION,actions=ACTION["actions"]*2),
    dict(ACTION,actions=[dict(action_id=1,arguments={"id":2})]),
    dict(ACTION,actions=[dict(action_id=0,arguments={"id":"2"})]),
    dict(ACTION,actions=[dict(action_id=False,arguments={"id":2})]),None])
def test_reject_mismatched_output(bad):
    with pytest.raises(ValueError):
        a.decode(json.dumps(bad),TOOLS,1,1)


def test_action_budget_order_and_types():
    second=dict(action_id=0,arguments=dict(id=7))
    batch=json.dumps(dict(ACTION,actions=ACTION["actions"]+[second]))
    text,calls,assistant=a.decode(batch,TOOLS,2,1)
    assert text=="" and [c["arguments"]["id"] for c in calls]==[4,7]
    assert [c["id"] for c in calls]==[c["id"] for c in assistant["tool_calls"]]
    for tools,limit in [(TOOLS,0),([],1)]:
        with pytest.raises(ValueError):
            a.decode(json.dumps(ACTION),tools,limit,1)


def test_non_sr_untouched_and_restore_on_failure():
    req=body(TOOLS,1)
    req["messages"].pop()
    assert a.adapt_request(req) is req
    with patch.object(ts_sr_journal,"unit",side_effect=RuntimeError("simulated failure")):
        with pytest.raises(RuntimeError,match="simulated failure"):
            a._run({}, {}, None, scenarios=None,gates=None)
    assert previous.decode is a._previous_decode and previous.adapt_request is a._previous_request


def test_restrict_scope():
    task=json.loads(a.MANIFEST.read_bytes())["episodes"][0]
    ctx=dict(benchmark="toolsandbox",seed=42,task=task["task_id"],split="validation13",
             router="jev",method="M4",phase="pilot",run=a.RUN)
    for change in [dict(phase="test"),dict(split="test73"),dict(method="M3"),dict(run="old"),dict(seed=1)]:
        with pytest.raises(ValueError,match="Only M4"):
            a.unit(dict(ctx,**change),task,None,scenarios=None)
