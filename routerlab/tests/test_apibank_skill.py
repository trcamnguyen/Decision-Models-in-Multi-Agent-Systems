"""Offline, including real development fixtures. No API credentials."""
import json
from unittest.mock import Mock
import pytest

import run_apibank_skill as app
from routerlab.apibank import skillorchestra as so


class Stub:
    def __init__(self, modes, outputs):
        self.events = []
        self.modes, self.outputs = iter(modes), iter(outputs)

    def request(self, kind, url, payload):
        self.events.append((kind, payload))
        model = payload["model"]
        if kind == "router":
            choice = next(self.modes)
            if url == so.DECIDE:
                return dict(model=model+"-20261208", answers={"dispatch":dict(choice=choice)})
            out = json.dumps(dict(choice=choice, instruction="custom direction"))
        else:
            out = next(self.outputs)
        return dict(model=model, choices=[dict(message=dict(content=out),finish_reason="stop")])


@pytest.mark.parametrize("router", list(so.ROUTERS))
def test_fixture(router):
    book = app.handbook()
    with app.inputs("validation") as (tasks, make, fixtures):
        assert set(tasks).isdisjoint(book["fit"])
        uid = next(k for k in tasks if k.startswith("T1-"))
        c = fixtures[uid]["calls"][0]
        action = app.dev.call_text(c["name"], c["arguments"])
        stub = Stub(["verify__verifier","act__binder","answer__proposer"],
                    ["[Finish(answer='draft')]", action, "[Finish(answer='delivered')]"])
        result = so.run(make(uid), tasks[uid], router, book["prompt"], stub)
        assert result["answer"] == "delivered" and result["generations"] == 3
        assert len(result["steps"]) == 2 and result["steps"][0]["event_range"] == [0,4]
        assert result["steps"][0]["action"]["name"] == c["name"]
        assert result["steps"][0]["action"]["exception"] is None
        assert (result["dispatches"][0]["instruction"] == "custom direction") == (router=="gemini")
        for kind, body in stub.events:
            text = json.dumps(body)
            assert uid not in text and "reference_covered" not in text and "fixtures" not in text
            assert ("skill_handbook" in text) == (kind=="router")


def test_options_and_invalid():
    task = dict(actions_remaining=2,tools=[])
    contract = so.contract(task,1)
    assert all(not k.startswith(("search","verify")) for k,_ in contract.options)
    assert all(k.startswith("answer") for k,_ in so.contract(dict(task,actions_remaining=1),6).options)
    for c in ("missing", "verify__binder"):
        with pytest.raises(ValueError):
            so.interpret("jev", contract,dict(answers=dict(dispatch=dict(choice=c))))
    with pytest.raises(ValueError):
        so.interpret("nemotron",contract,dict(answers=dict(dispatch=dict(choice="act__binder")),
                                            usage=dict(state_tokens_dropped=1)))


def test_budgets_and_repeat():
    with app.inputs("validation") as (tasks, make, _):
        uid = next(iter(tasks))
        client = Stub(["verify__binder"]*6, ["bad"]*6)
        with pytest.raises(ValueError, match="Unavailable dispatch"):
            so.run(make(uid), tasks[uid], "jev", "book", client)
        client = Stub((["verify__binder"]*5+["act__binder"])*5, [str(i) for i in range(30)])
        result = so.run(make(uid),tasks[uid],"jev","book",client)
        assert result["stop"]=="generation_limit" and len(result["steps"])==5
        client = Stub(["act__proposer"]*3, ["bad"]*3)
        assert so.run(make(uid),tasks[uid],"nemotron","book",client)["stop"]=="repeat"


def test_journal(tmp_path, monkeypatch):
    meter = Mock()
    response = dict(usage=dict(cost=.01),model=so.GEMINI)
    monkeypatch.setattr(app.backend,"headers",lambda: {})
    send = Mock(return_value=response)
    monkeypatch.setattr(app,"post_json",send)
    for _ in range(2):
        client = app.Client(meter,tmp_path)
        assert client.request("router",so.CHAT,dict(model=so.GEMINI))==response
    assert send.call_count==meter.finish.call_count==1
    with pytest.raises(RuntimeError,match="prefix"):
        app.Client(meter,tmp_path).request("router",so.CHAT,dict(model="changed"))


def test_budget_and_incomplete_usage(tmp_path, monkeypatch):
    monkeypatch.setattr(app.backend, "balance", lambda: 1.0)
    path = tmp_path/"ledger.json"
    meter = app.Ledger(path, .01)
    with pytest.raises(RuntimeError, match="reserve"):
        meter.reserve("test", so.GEMINI)
    meter.reserve("test", so.EXPERT)
    with pytest.raises(RuntimeError, match="Unknown"):
        meter.finish({})
    with pytest.raises(RuntimeError, match="Unsettled"):
        app.Ledger(path, .01)
    meter.finish({"cost": .006})
    with pytest.raises(RuntimeError, match="reserve"):
        app.Ledger(path, .01).reserve("test", so.EXPERT)


def test_collect_resume_and_costs(tmp_path, monkeypatch):
    from types import SimpleNamespace
    monkeypatch.setattr(app, "OUT", tmp_path)
    monkeypatch.setattr(app, "load_dotenv", lambda *a: None)
    monkeypatch.setenv("OPENROUTER_API_KEY", "offline")
    monkeypatch.setattr(app.backend, "balance", lambda: 10)
    def fake(url, payload, headers, timeout):
        if url == so.DECIDE:
            decision = {"answers":{"dispatch":{"choice":"answer__proposer"}}}
        else:
            content = ("[Finish(answer='end')]" if payload["model"] == so.EXPERT else
                       '{"choice":"answer__proposer","instruction":"answer"}')
            decision = dict(choices=[dict(message=dict(content=content),finish_reason="stop")])
        return dict(decision, model=payload["model"], usage=dict(cost=.001))
    send = Mock(side_effect=fake)
    monkeypatch.setattr(app, "post_json", send)
    args = SimpleNamespace(run_id="dry", routers=list(so.ROUTERS), split="validation",stop_usd=1)
    with app.inputs(args.split) as (tasks, make, fixtures):
        for _ in range(2):
            app.collect(args,tasks,make,fixtures,app.handbook())
    assert send.call_count == 160
    report = app.read(tmp_path/"dry"/"summary.json")
    assert all(r["usd"] == pytest.approx(.04) and r["etp"] is None for r in report.values())
    assert app.read(tmp_path/"dry"/"ledger.json")["usd"] == pytest.approx(.16)
