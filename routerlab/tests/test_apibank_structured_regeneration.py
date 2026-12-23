"""Offline tests of the thesis API-Bank policy, independent of private traces."""
import json
from unittest.mock import patch

import pytest
from routerlab.apibank import action_edit as edit, backend, episode, workflow
from routerlab.apibank import structured_regeneration as sr
import run_apibank_progress_sr as runner


def state():
    return {"task": {"tools": [{"name": "Lookup", "input_parameters": {}}], "history": []},
            "drafts": [dict(author="binder", call="[Wrong()]", verdict="REVISE", feedback="Use Lookup")],
            "remaining_generations": 4}


@pytest.mark.parametrize("raw", [
    '{"action_id":true,"arguments":{}}',
    '{"action_id":-1,"arguments":{}}',
    '{"action_id":1,"arguments":{}}',
    '{"action_id":0,"arguments":{"x":1,"x":2}}',
    '{"action_id":0,"arguments":{"x":NaN}}',
    '{"action_id":0,"arguments":{},"extra":1}',
    '{"action_id":0,"arguments":[]}', 'truncated',
])
def test_bad_repair(raw):
    with pytest.raises(ValueError):
        edit.decode(state(), raw, strict=True)


def test_action_list_and_roundtrip():
    raw = json.dumps(dict(action_id=1, arguments={"answer":"O'Neill"}))
    assert edit.names(state(), strict=True) == ["Lookup"]
    assert edit.names(state(), strict=False) == ["Lookup", "Finish"]
    pair = edit.decode(state(), raw, strict=False)
    assert pair == ("Finish", {"answer":"O'Neill"})
    assert edit.parse(edit.render(*pair)) == pair
    with pytest.raises(ValueError):
        edit.render("Lookup", {"bad-key": 1})


@pytest.mark.parametrize("router", runner.ROUTERS)
@pytest.mark.parametrize("strict", [True, False])
def test_feedback_and_rescreen(router, strict, monkeypatch):
    monkeypatch.setenv("OPENROUTER_API_KEY", "offline")
    client = runner.Client(None, router, strict)
    assert all(a.contract == c for a,c in zip(client.adapters.values(),
        (workflow.SCREEN, workflow.ROUTE) if strict else (episode.SCREEN, episode.ROUTE)))
    replies = iter(["[Wrong()]", '{"verdict":"REVISE","feedback":"Use Lookup"}',
                    '{"action_id":0,"arguments":{}}'])
    prompts, screens = [], []
    def generate(self, role, prompt, view):
        assert "progress" not in view
        prompts.append((role, prompt, view))
        self.events.append({"finish":"stop"})
        return next(replies)
    def decide(self, contract, view):
        assert "progress" in view
        if contract.name == "screen":
            screens.append(view["drafts"][-1]["call"])
            return "ESCALATE" if len(screens)==1 else "PASS"
        return "STOP"
    policy = sr.Policy(client, "structured", strict=strict)
    if not strict:
        policy = sr.progress.ProgressBackend(policy, masked=False)
    with patch.object(backend.Backend, "generate", generate), patch.object(backend.Backend, "decide", decide):
        pred = workflow.predict(state()["task"], policy, "jev", 6)
    assert pred["call"] == "[Lookup()]" and screens == ["[Wrong()]", "[Lookup()]"]
    assert [p[0] for p in prompts] == ["proposer", "review", "proposer"]
    assert prompts[1][1] == (workflow.REVIEW if strict else episode.REVIEW)
    assert prompts[2][2]["drafts"][-1]["feedback"] == "Use Lookup"
    assert prompts[2][2]["action_names"] == edit.names(state(), strict=strict)
    assert ("To finish," in prompts[2][1]) != strict


@pytest.mark.parametrize("finish, raw", [("length",'{"action_id":0,"arguments":{}}'), ("stop","bad JSON")])
def test_invalid_or_truncated_reply_not_silently_fixed(finish, raw):
    client = object.__new__(runner.Client)
    client.events = [dict(finish=finish)]
    policy = sr.Policy(client, "structured", strict=True)
    with patch.object(backend.Backend, "generate", return_value=raw):
        assert policy.generate("binder", "", state()) == raw
        assert client.events[-1]["sr_rendered"] is None
        with pytest.raises(ValueError):
            policy.generate("proposer", "", state())


def test_no_paid_run_without_cap(monkeypatch):
    monkeypatch.setattr("sys.argv", ["runner", "--protocol", "strict", "--router", "jev", "--run"])
    with pytest.raises(SystemExit) as exc:
        runner.main()
    assert exc.value.code == 2


def test_offline_score_rejects_changed_trace(tmp_path):
    key = "L1-000-002"
    path = tmp_path / "traces" / (key + ".json")
    task = state()["task"]
    runner.data.save(path, dict(input_hash=episode.fingerprint(task), prediction=dict(call="[Lookup()]")))
    runner.data.save(tmp_path / "locked-all.json", {key:runner.data.digest(path.read_bytes())})
    judge = lambda p, call: dict(correct=call=="[Lookup()]", reason="pass")
    runner.score(tmp_path, {key:task}, {key:None}, judge)
    assert runner.data.read(tmp_path / ("scores-" + key + ".json"))[key]["correct"]
    runner.data.save(path, {})
    with pytest.raises(ValueError, match="Trace changed"):
        runner.score(tmp_path, {key:task}, {key:None}, judge)
