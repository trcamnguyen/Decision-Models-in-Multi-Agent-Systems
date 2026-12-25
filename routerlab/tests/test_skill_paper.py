import pytest
from unittest.mock import patch
import run_skill_paper as sp
from test_control_parity import MockChat,scenarios,offline

options={"search":["left","right"],"answer":["left","right"],"clarify":["user"]}
tools={"left":["clock","mail"],"right":["clock"],"user":[]}
entry=dict(skills={"lookup":{}},profiles={
    "left":dict(usd=.2,means={"lookup":.9}),
    "right":dict(usd=.1,means={"lookup":.3})})
hand={"search":entry,"answer":entry}

def decide(**change):
    obj=dict(mode="search",worker="right",instruction="Read",tool="clock",weights={"lookup":1})
    obj.update(change)
    return sp.policy.choose(obj,options,tools,hand,sp.train.skill.policy.choose)

def test_weighted():
    assert decide()[1]=="left"
    assert decide(weights={"lookup":.5,"wrong":.5})[3]=={"lookup":1}

@pytest.mark.parametrize("bad",[None,{},{"lookup":0},{"other":1},{"lookup":-1},[]])
def test_proposed(bad):
    assert decide(weights=bad)[5]=="proposed"
    assert decide(weights=bad)[1]=="right"
    assert decide(tool="mail",weights=bad)[1]=="left"

def test_permissions():
    assert decide(tool=None,instruction="Use mail now")[1]=="left"
    assert decide(mode="clarify",tool=None)[1]=="user"
    assert decide(mode="answer",tool=None,weights={})[1]=="right"
    assert decide(worker="unknown",weights={})[5]=="uniform"
    for obj in (dict(mode="answer"),dict(tool="missing"),dict(tool=None),dict(tool=None,instruction="mail clock")):
        with pytest.raises(ValueError):decide(**obj)

def test_offline_execution(scenarios):
    ts=sp.ts
    book=sp.train.learn.SkillHandbook.load(sp.OLD/"learn/book.json")
    fake=MockChat()
    ctx=ts.context(ts.SKILL,sorted(ts.splits()["validation"])[0],"select","val0")
    with patch.object(sp.train.skill,"route",sp.policy.route):
        (t,e),ledger,_=ts.execute(ctx,scenarios,fake,offline=True,book=book)
    assert t["termination_reason"]=="policy_stop"
    assert len(ledger.attempts)==2
    assert t["coordination"][0]["selection"]=="weighted"
    assert t["executor_steps"]==1 and t["tool_calls"]==0
    sp.etp.assess(t,e["metrics"])
