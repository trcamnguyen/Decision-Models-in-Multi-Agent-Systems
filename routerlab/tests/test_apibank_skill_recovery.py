"""No model, network or private oracle in routing."""
from routerlab.apibank import skill_recovery as policy
from test_apibank_skill import Stub
import run_apibank_skill as app


def test_visible_only():
    task=dict(history=[],actions_remaining=10,tools=[dict(name="Fetch",input_parameters={
        "name":{"type":"string","required":True}})])
    assert policy.options(task,[],6)==["act__proposer","act__binder"]
    assert policy.issue("[Fetch(name='Amy')]",task) is None
    assert policy.issue("[Fetch(first='Amy')]",task)
    assert policy.issue("[ToolSearcher(keywords='book')]",task)
    task["history"].append(dict(name="Fetch",arguments={"name":"Amy"},output="x",exception=None))
    assert policy.issue('[Fetch(name="Amy")]',task)
    assert not policy.issue('[Fetch(name="Bea")]',task)
    assert "answer__verifier" in policy.options(task,[],6)
    assert policy.options(task,[],1)==["answer__verifier"]


def test_router_recovers_without_extra_mutation():
    with app.inputs("validation") as (tasks, make, fixtures):
        uid=next(k for k in tasks if k.startswith("T1-"))
        op=fixtures[uid]["calls"][0]
        action=app.dev.call_text(op["name"],op["arguments"])
        for router in ("jev","nemotron"):
            client=Stub(["act__proposer","act__proposer","answer__verifier"],
                        [action,action,"[Finish(answer='Done')]"])
            row=policy.run(make(uid),tasks[uid],router,"book",client)
            assert row["answer"]=="Done" and len(row["steps"])==2
            assert len(row["dispatches"])==3 and row["dispatches"][1]["issue"]
            assert not row["steps"][1]["prediction"]["drafts"][0]["released"]
            assert row["steps"][0]["action"]["exception"] is None
            assert len(client.events)==6


def test_forced_finish_and_invalid_drafts():
    with app.inputs("validation") as (tasks, make, fixtures):
        uid=next(k for k in tasks if k.startswith("T1-"))
        client=Stub(["act__proposer"]+["act__binder"]*4,["invalid"]*5+["[Finish(answer='Blocked')]"])
        row=policy.run(make(uid),tasks[uid],"jev","book",client)
        assert row["answer"]=="Blocked" and len(row["steps"])==1
        assert row["generations"]==6 and row["dispatches"][-1]["forced"]
        assert len(client.events)==11
