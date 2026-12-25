"""Conversation-adapter tests. Keep simulator private, and lock per-episode state."""
import time
from unittest.mock import Mock, patch

import pytest

from routerlab import ts_user_turn as turn
from routerlab.toolsandbox.contracts import EpisodeState, Artifact

END = dict(id="e",name="end_conversation",arguments={},raw_arguments="{}")
CFG = dict(workflow=dict(method="e3",operation_handoff=True, state_contract="current_state_v3",
                         direct_clarification=True),
           budget=dict(max_executor_steps=12,max_tool_calls=16,max_tool_calls_per_dispatch=7,
                       wall_time_seconds=600),
           output_caps=dict(user_simulator=512),requests=dict(executor_timeout_seconds=90),
           expert_pool={"writer":"worker","single_agent":"worker"},
           user_simulator_model="user")


@pytest.mark.parametrize("text",["Thanks", "Anything else?", "end_conversation()", "OK"])
def test_text_is_not_a_stop_signal(text):
    assert turn.parse_user(dict(tool_calls=[],text=text,finish_reason="stop"))==text


@pytest.mark.parametrize("calls,finish,text",[
    ([END,END],"tool_calls",""),([dict(END,name="modify_contact")],"tool_calls",""),
    ([dict(END,raw_arguments="oops")],"tool_calls",""),
    ([dict(END,arguments={"x":1})],"tool_calls",""),
    ([END],"length",""),([],"length","truncated"),([],"stop","   ")])
def test_simulator_never_executes_arbitrary_tools(calls,finish,text):
    with pytest.raises(ValueError):
        turn.parse_user(dict(tool_calls=calls,finish_reason=finish,text=text))


def test_single_valid_end():
    assert turn.parse_user(dict(tool_calls=[END],text="",finish_reason="tool_calls")) is None


def test_experiment_scope():
    for p,m,phase in [("etp","M4","offline"),("toolsandbox","M4","main"),
                      ("toolsandbox","M4","pilot"),("toolsandbox","SkillOrchestra","offline")]:
        with pytest.raises(ValueError):
            turn.unit(dict(phase=phase,method=m,benchmark=p),{},None,scenarios={})
    orig=turn.wf._run_from_state
    with patch.object(turn.systems,"unit",side_effect=TimeoutError):
        with pytest.raises(TimeoutError):
            turn.unit(dict(phase="offline",method="M2",benchmark="toolsandbox"),{},None,scenarios={})
    assert turn.wf._run_from_state is orig and not turn._BUSY.locked()


def exercise(actions,*,steps=0,tools=0,close=False,question=False,single=False):
    state=EpisodeState(task_id="fixture",categories=(),executor_steps=steps,tool_calls=tools)
    env=Mock()
    env.evaluate.return_value.as_dict.return_value={}
    env.dialogue.return_value=[dict(role="user",content="A follow-up")]
    convo=Mock(ended=False,usage={},turns=[])
    def receive(*args):
        convo.ended=close
        convo.turns.append(dict(ended=close,reply=None if close else "A follow-up"))
    convo.receive.side_effect=receive
    policy=Mock()
    policy.select.side_effect=[dict(valid=True,action=a,usage={}) for a in actions]
    def payload(s,*args):
        return {"completion":"reply_ready" if s.pending_response else "open"}
    deadlines=[]
    def dispatch(role,s,env,worker,user,config,deadline,**kw):
        deadlines.append(deadline)
        s.executor_steps+=1
        a=Artifact(artifact_id=f"a{s.executor_steps}",artifact_type="capability_report",
                   producer=role,status="complete",message_to_user="answer")
        s.artifacts.append(a)
        if question:
            receive()
        else:
            s.pending_response=(s.response_revision,a)
        return {"usage":{}}
    def emit(s,env,**kw):
        a=s.pending_response[1]
        assert a.artifact_id not in s.emitted_message_artifact_ids
        s.emitted_message_artifact_ids.add(a.artifact_id)
        return dict(response_emitted=True,source_artifact_id=a.artifact_id)
    config=dict(CFG,workflow=dict(CFG["workflow"],method="e1" if single else "e3"))
    with patch.object(turn.wf,"_router_payload",payload), patch.object(turn.wf,"_dispatch",dispatch), \
            patch.object(turn.wf,"_emit_final_response",emit):
        t,_=turn.solve(state,env,config,dict(worker=None,user=None),policy,convo,None)
    env.evaluate.assert_called_once()
    return t,state,deadlines


def test_rejected_stop_does_not_call_user():
    t,s,_=exercise(["STOP","STOP"])
    assert t["termination_reason"]=="stop_incomplete" and not t["simulator_turns"]


@pytest.mark.parametrize("single",[True,False])
def test_deadline_and_budget_are_shared_across_turns(single):
    t,s,deadlines=exercise(["writer","STOP","writer","STOP"],steps=10,tools=15,single=single)
    assert len(deadlines)==2 and deadlines[0]==deadlines[1]
    assert s.executor_steps==12 and s.tool_calls==15
    assert len(t["simulator_turns"])==1
    assert s.emitted_message_artifact_ids=={"a11","a12"}
    assert t["trajectory"][1]["turn_complete"] and not t["trajectory"][1]["termination"]
    assert t["trajectory"][-1]["termination"]


def test_user_can_end_after_clarification_without_extra_policy_call():
    t,s,_=exercise(["writer"],question=True,close=True)
    assert t["termination_reason"]=="user_end" and s.executor_steps==1
    assert len(t["simulator_turns"])==1 and not t["finalization"]["response_emitted"]


def test_user_can_end_after_answer_without_extra_dispatch():
    t,s,_=exercise(["writer","STOP"],close=True)
    assert t["termination_reason"]=="policy_stop" and s.executor_steps==1
    assert len(t["simulator_turns"])==1 and t["finalization"]["response_emitted"]


def test_private_context_and_same_prompt():
    def end_conversation():
        """End conversation."""
    env=Mock()
    env.context.get_available_tools.return_value={"end_conversation":end_conversation}
    env.user_simulator_messages.return_value=[dict(role="system",content="private")]
    user=Mock()
    user.call.return_value=dict(finish_reason="stop",tool_calls=[],usage={},text="new request")
    c=turn.Conversation(env)
    deadline=time.monotonic()+30
    c.receive(user,CFG,deadline)
    assert user.call.call_args.args[0]==env.user_simulator_messages.return_value
    kwargs=user.call.call_args.kwargs
    assert kwargs["max_tokens"]==512 and kwargs["deadline"]==deadline
    assert [x["function"]["name"] for x in kwargs["tools"]]==["end_conversation"]
    env.add_user_message.assert_called_once_with("new request")
    assert "private" not in str(c.turns)
    with pytest.raises(TimeoutError):
        c.receive(user,CFG,0)
    user.call.assert_called_once()
