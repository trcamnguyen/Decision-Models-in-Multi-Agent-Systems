import pytest
from routerlab.apibank import skill_recovery_v3 as v
from apibank_skill_trial import Branch, Missing


def task():
    return dict(user=["First request", "What's the second?"], history=[], actions_remaining=8,
                tools=[dict(name="ToolSearcher",input_parameters={"keywords":{}})])


def test_local_search_budget_and_query():
    t=task()
    assert v.parse(v.fallback(t))==("ToolSearcher",dict(keywords=t["user"][-1]))
    t["history"].append(dict(name="ToolSearcher",arguments={"keywords":t["user"][-1]},output=[]))
    assert v.recovery_needed(t)
    assert v.parse(v.fallback(t))[1]["keywords"]==t["user"][0]
    t["actions_remaining"]=2
    assert v.fallback(t) is None
    t["actions_remaining"]=9
    t["tools"]=[]
    assert v.fallback(t) is None


def test_draft_mask():
    t=task()
    assert "search__binder" in v.options(t,[],3)
    blocked=[dict(mode="search",author="binder",issue="already tried")]
    assert "search__binder" not in v.options(t,blocked,3)
    assert v.options(t,blocked,1)==["answer__verifier"]


@pytest.mark.parametrize("reply",['{"keywords":"weather"}','[Delete(id=1)]','{}','{"keywords":""}'])
def test_binder_no_business_calls(monkeypatch,reply):
    def fake(*_):
        return dict(choices=[dict(message=dict(content=reply))])
    monkeypatch.setattr(v.so,"call",fake)
    text,error=v.search_worker(None,task(),[])
    if "weather" in reply:
        assert not error and v.parse(text)==("ToolSearcher",{"keywords":"weather"})
    else:
        assert error


def test_prefix_must_match_exact_payload(tmp_path):
    payload={"model":"demo"}
    event=dict(key=v.episode.fingerprint(["router","url",payload]),kind="router",
               payload=payload,response={"id":"ok"})
    branch=Branch([event,event],None,tmp_path)
    assert branch.request("router","url",payload)==event["response"]
    with pytest.raises(Missing):
        branch.request("router","url",dict(model="other"))
    assert branch.reused==1
