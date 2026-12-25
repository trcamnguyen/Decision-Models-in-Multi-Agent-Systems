import json
from unittest.mock import patch

import pytest
from jsonschema import Draft202012Validator

from routerlab import ts_sr_flat as flat, ts_sr_adapter as sr

TOOLS=[dict(function=dict(name="lookup",parameters={"type":"object","properties":{},
                                                   "additionalProperties":False}))]
REPORT=dict(status="needs_input",message_to_user="Which contact?",evidence_event_ids=[],blocked_tool=None)


def test_no_hidden_action_or_envelope():
    for tools,limit in [([],0),(TOOLS,0),(TOOLS,1)]:
        fmt=sr.output_format(tools,limit)
        schema=flat.flat_format(fmt)["json_schema"]["schema"]
        Draft202012Validator.check_schema(schema)
        validate=Draft202012Validator(schema).is_valid
        assert validate(REPORT)
        assert not validate(dict(type="response",content="Which contact?"))
        assert not validate(dict(REPORT,type="response"))
        action=dict(type="tool_calls",actions=[dict(action_id=0,arguments={})])
        assert validate(action)==bool(limit)
        if limit:
            assert schema["anyOf"][1]==fmt["json_schema"]["schema"]["anyOf"][-1]
        assert not validate(dict(action,actions=action["actions"]*2))
    assert flat.flat_format({"type":"json_object"})=={"type":"json_object"}


def test_experimental_scope_and_transport():
    with pytest.raises(ValueError):
        flat.unit(dict(phase="main"),None,None,scenarios=None)
    fmt=sr.output_format(TOOLS,1)
    body=dict(messages=[dict(role="user",content="Fixture")],max_tokens=2048,response_format=fmt)
    seen=[]
    def capture(url, request, auth, timeout):
        seen.append(request)
        assert request==dict(body,response_format=flat.flat_format(fmt)) and timeout==8
        return {}
    def offline(ctx,task,send,**kwargs):
        send("fixture",body,None,8)
        return ({"framework":{"checks":[dict(sr_raw=json.dumps(REPORT),sr_schema_match=True)]}},{}),None,[]
    with patch.object(flat.ts_sr_journal,"unit",offline):
        result,_,_=flat.unit(dict(phase="offline"),None,capture,scenarios=None)
    assert result[0]["framework"]["checks"][0]["sr_schema_match"]
    assert len(seen)==1
