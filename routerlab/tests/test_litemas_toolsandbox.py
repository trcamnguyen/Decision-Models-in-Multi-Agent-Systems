import json
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from routerlab.litemas import toolsandbox as ts

USAGE=dict(cost_usd=0.01,input_tokens=3,output_tokens=1)
ROLE="transactional_action_executor"


def response(text="", key=None):
    calls=[] if key is None else [dict(id=key,name="remove_contact",arguments={"person_id":key})]
    return dict(text=text,tool_calls=calls,usage=USAGE,finish_reason="stop",
                assistant_message={"role":"assistant","content":text})


def run(monkeypatch, mode, verdicts, screens, keys, official=False):
    env=Mock(categories=())
    env.validate_registry.return_value={"ok":True}
    env.dialogue.return_value=[dict(role="user",content="Remove B")]
    env.available_capabilities_by_role.return_value={ROLE:["contact"]}
    env.available_tools_by_role.return_value={ROLE:["remove_contact"]}
    def remove_contact(person_id):
        raise AssertionError("Unexpected live call")
    env.available_tools.return_value={"remove_contact":remove_contact}
    env.tool_schemas.return_value=[dict(type="function",function=dict(name="remove_contact",
        parameters=dict(properties={"person_id":{"type":"string"}}, required=["person_id"])))]
    env.execute_tool_calls.side_effect=lambda role,calls,start_index:[
        dict(event_id="tool-1",tool=c["name"],arguments=c["arguments"],mutation=True,result="ok") for c in calls]
    env.evaluate.return_value=SimpleNamespace(as_dict=lambda:dict(similarity=1))
    monkeypatch.setattr(ts.native,"OfficialEnvironment",lambda *a:env)
    clients={"expert":Mock(),"user":Mock()}
    artifact=dict(artifact_type="capability_report",status="complete",observations=["Removed."],
                  resolved_requirements=[],unresolved_requirements=[],confidence=1,message_to_user="Removed.")
    if official:
        artifact=dict(status="complete",message_to_user="Removed.",evidence_event_ids=["tool-1"],blocked_tool=None)
    clients["expert"].call.side_effect=[response(key=k) for k in keys]+[response(json.dumps(artifact))]
    reviewer,route,screen=Mock(),Mock(),Mock()
    reviewer.call.side_effect=[response(json.dumps(dict(verdict=v,feedback="fix target"))) for v in verdicts]
    route.select.side_effect=[dict(action=r,valid=True,usage=USAGE) for r in (ROLE,"STOP")]
    screen.side_effect=[(s,USAGE) for s in screens]
    cfg=dict(expert_pool=dict.fromkeys(ts.ROUTED_ROLES,"expert"),models={"expert":{}},
             workflow={"method":"e3"},user_simulator_model="user",
             budget=dict(max_executor_steps=8,max_tool_calls=12,max_tool_calls_per_dispatch=4,
                         wall_time_seconds=60),output_caps=dict(executor=2048),
             requests=dict(executor_timeout_seconds=10))
    if official:
        cfg=ts.official_config({"name":"jev","provider":"openrouter"})
        clients.update(qwen35_9b=clients["expert"],qwen35_9b_user_simulator=clients["user"])
    public,private=ts.run_episode(dict(task_id="hidden_scenario"),{},cfg,clients,mode,
                                reviewer=reviewer,adapters=(route,screen))
    assert "similarity" not in public and private["metrics"]["similarity"]==1
    assert "hidden_scenario" not in str([c.args[0] for c in route.select.call_args_list])
    assert "hidden_scenario" not in str(clients["expert"].call_args_list)
    assert "schema_valid" not in str(clients["expert"].call_args_list)
    assert "schema_valid" not in str(reviewer.call_args_list)
    assert "fix target" not in str(env.method_calls)
    assert reviewer.call.call_count==len(verdicts)
    assert screen.call_count==len(screens)
    assert public["usage"]["cost_usd"]==pytest.approx(.01*(clients["expert"].call.call_count+
        reviewer.call.call_count+route.select.call_count+screen.call_count))
    return public,env,screen,route


@pytest.mark.parametrize("mode", ["litemas","litemas_progress"])
def test_private_repair(monkeypatch,mode):
    p,env,screen,route=run(monkeypatch,mode,["REVISE","ACCEPT"],["ESCALATE","ESCALATE","PASS"],["A","B"])
    assert p["termination_reason"]=="policy_stop",p["trajectory"]
    assert env.execute_tool_calls.call_count==1
    assert env.execute_tool_calls.call_args.args[1][0]["id"]=="B"
    assert p["framework"]["reviews"]==2
    assert ("progress" in route.select.call_args.args[0])==(mode=="litemas_progress")
    request=screen.call_args_list[1].args[0]
    assert ("progress" in request)==(mode=="litemas_progress")
    if mode=="litemas_progress":
        assert request["progress"]["argument_change_count"]==1
        assert request["progress"]["revision_count"]==1
        assert request["progress"]["previous_review_count"]==1


def test_exhaustion(monkeypatch):
    p,env,*_=run(monkeypatch,"litemas_progress",["REVISE"]*3,["ESCALATE"]*3,["A"]*3)
    assert p["termination_reason"]=="revision_limit"
    assert not env.execute_tool_calls.called
    assert p["framework"]["decisions"][-1]["progress"]["consecutive_same_drafts"]==3


def test_routing_only(monkeypatch):
    p,env,*_=run(monkeypatch,"routing_only",[],[],["B"])
    assert p["termination_reason"]=="policy_stop"
    assert env.execute_tool_calls.call_count==1
    assert all(d["stage"]=="next_action" for d in p["framework"]["decisions"])


def test_cap7_official_dispatch(monkeypatch):
    p,env,screen,route=run(monkeypatch,"litemas_progress",["REVISE"],["ESCALATE","PASS","PASS"],
                           ["A","B"],official=True)
    assert p["termination_reason"]=="policy_stop",p["trajectory"]
    assert p["state_contract"]=="current_state_v3"
    assert env.execute_tool_calls.call_count==1
    assert env.execute_tool_calls.call_args.args[1][0]["id"]=="B"
    assert route.select.call_args_list[0].args[0]["progress"]["remaining_task_budget"]==12
    assert route.select.call_args.args[0]["progress"]["remaining_task_budget"]==11
