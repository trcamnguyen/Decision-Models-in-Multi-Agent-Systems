from types import SimpleNamespace
import json
from unittest.mock import Mock

import pytest

from routerlab.litemas import Mode, Session, apibank
from routerlab.litemas.core import features, native_draft
from routerlab.litemas import frozen
from routerlab.litemas.choices import chat_factory

SCHEMA = {"find":dict(properties={"value":{"type":"number"}},required=["value"],additionalProperties=False)}


def draft(v=1, author="expert", name="find"):
    return native_draft(author,[dict(name=name,arguments=dict(value=v))],SCHEMA,[])


def test_normalization_and_budget():
    a,b,c=draft(),draft(1.0),draft(2)
    f=features([a,b],8,1,0)
    assert len(f)==10 and f["consecutive_same_drafts"]==2
    assert f["argument_change_count"]==0 and f["remaining_task_budget"]==8
    f=features([a,b,c],7,2,1)
    assert f["consecutive_same_expert"]==3 and f["consecutive_same_drafts"]==1
    assert f["argument_change_count"]==1
    assert features([a,draft(author="other")],7,2,1)["consecutive_same_expert"]==1
    assert features([],0,0,0)["schema_valid"] is None
    assert native_draft("expert",[],SCHEMA,[],text="hi").failed is None


def test_schema_and_observable_failure():
    assert draft(True).error=="invalid_type"
    assert draft(name="missing").error=="unavailable_tool"
    assert native_draft("a",[dict(name="find",args={})],SCHEMA,[]).error=="missing_argument"
    assert native_draft("a",[dict(name="find",args={"x":1})],SCHEMA,[]).error=="unexpected_argument"
    a=dict(name="find",args={"value":1},id="a")
    b=dict(name="find",args={"value":2},id="b")
    batch=native_draft("a",[a,b],SCHEMA,[dict(a,id="old")])
    assert batch.failed and batch.arguments is None
    assert batch.signature!=native_draft("a",[b,a],SCHEMA,[]).signature
    assert native_draft("a",[b],SCHEMA,None).failed is None
    assert not native_draft("a",[b],SCHEMA,[a]).failed


def test_reject_mask_and_illegal_inputs():
    with pytest.raises(ValueError):
        Session("jev_progress_mask")
    with pytest.raises(ValueError):
        Session("routing_only").project("screen",{},[],1,0)
    with pytest.raises(ValueError):
        Session("litemas").project("next_action",{"progress":{}},[],1,0)
    with pytest.raises(ValueError):
        Session("litemas_progress").record("screen",{},"STOP",["PASS","ESCALATE"])


def test_shared_chat_choice_and_invalid_answer():
    chat=Mock()
    result=dict(usage=dict(input_tokens=2,output_tokens=2,cost_usd=.01),resolved_model="unit")
    chat.call.side_effect=[dict(result,text='{"action":"PASS"}'),dict(result,text='{"action":"STOP"}')]
    client=apibank.Client(Mock(),chat,factory=chat_factory(float("inf")))
    assert client.decide(apibank.episode.SCREEN,{})=="PASS"
    with pytest.raises(ValueError):
        client.decide(apibank.episode.SCREEN,{})
    assert client.events[0]["model"]=="unit" and client.events[0]["usd"]==.01


def test_lock_rejects_modified_source_and_new_module(tmp_path):
    lock=frozen.snapshot()
    for key in lock["files"]:
        path=tmp_path/key
        path.parent.mkdir(parents=True,exist_ok=True)
        path.write_bytes((frozen.ROOT/key).read_bytes())
    (tmp_path/frozen.LOCK).write_text(json.dumps(lock),encoding="utf8")
    assert frozen.verify(tmp_path)==lock
    path=tmp_path/"src/routerlab/litemas/core.py"
    path.write_bytes(path.read_bytes()+b"# drift")
    with pytest.raises(ValueError,match="core.py"):
        frozen.verify(tmp_path)
    path.write_bytes((frozen.ROOT/"src/routerlab/litemas/core.py").read_bytes())
    (path.parent/"unexpected.py").write_text("",encoding="utf8")
    with pytest.raises(ValueError,match="unexpected.py"):
        frozen.verify(tmp_path)


@pytest.mark.parametrize("mode",list(Mode))
def test_api_modes(monkeypatch, mode):
    class Env:
        answer=None

        def view(self):
            return dict(tools=[],user=["hello"],history=[])

        def act(self, text):
            assert text=="[Finish(answer='ok')]"
            self.answer="ok"
            return {"name":"Finish","answer":"ok"}

    env=Env()
    monkeypatch.setattr(apibank.episode,"Environment",lambda *_:env)
    responses=iter(["[Finish(answer='ok')]"] if mode==Mode.ROUTING else [
        "[Missing(x=1)]",'{"verdict":"REVISE","feedback":"repair"}',"[Finish(answer='ok')]"])
    choices=iter(["STOP"] if mode==Mode.ROUTING else ["ESCALATE","PASS","STOP"])
    def generate(role,prompt,state):
        assert "progress" not in state
        if state["drafts"] and role!="review":
            assert state["drafts"][-1]["feedback"]=="repair" and role=="proposer"
        return next(responses)
    def decide(contract,state):
        assert ("progress" in state)==(mode==Mode.PROGRESS)
        if contract.name=="next_action":
            assert tuple(dict(contract.options))==("proposer","binder","verifier","STOP")
        return next(choices)
    client=SimpleNamespace(events=[], generate=generate,decide=decide)
    t=apibank.run_episode({},1,client,mode)
    assert t["answer"]=="ok"
    assert len(t["framework"]["decisions"])==(1 if mode==Mode.ROUTING else 3)
    if mode==Mode.PROGRESS:
        p=t["framework"]["decisions"][-1]["progress"]
        assert p["revision_count"]==p["previous_review_count"]==1
        assert p["remaining_task_budget"]==27
