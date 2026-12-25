"""No model or tool requests. Exercise the real native dispatch loop with stub responses."""
import json
import time
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from routerlab.contracts import ModelUsage
from routerlab.decision_models import AdapterDecision
from routerlab.toolsandbox import native_bridge, skill_dm as dm
from test_toolsandbox_native import FakeEnvironment, call, new_episode, response

ANSWER = "answer__outcome_verifier"
SEARCH = "search__personal_context_retriever"
MODEL = "typesafe/jev-1.14"


def decision(action, **meta):
    return AdapterDecision(action, None, None, ModelUsage(input_tokens=11, output_tokens=0, cost_usd=.03),
                           {"model": MODEL+"-20261014"}, meta)


def test_same_handoff_only_progress_differs(monkeypatch):
    def run(variant):
        ep = new_episode(monkeypatch, [], [
            response(calls=[call("search_contacts")]), response("Found A"), response("It is A.")])
        original = ep.environment.execute_tool_calls
        ep.environment.execute_tool_calls = lambda *a, **kw: [
            dict(original(*a, **kw)[0], arguments={}, error=None)]
        ep.dispatch = Mock(wraps=ep.dispatch)
        router = Mock(side_effect=[decision(SEARCH), decision(ANSWER)])
        assert dm.run(ep, "skill text", variant, router, MODEL) == "policy_stop"
        assert ep.final_answer == "It is A."
        assert ep.usage["orchestrator"]["cost_usd"] == pytest.approx(.06)
        assert ep.usage["worker"]["cost_usd"] == pytest.approx(.03)
        assert ep.coordination[0]["options"] == ep.coordination[1]["options"]
        return router.call_args_list, ep.dispatch.call_args_list

    plain, workers = run(dm.BASE)
    plus, workers_plus = run(dm.PROGRESS)
    assert workers == workers_plus and "progress" not in str(workers_plus)
    for a, b in zip(plain, plus):
        assert a.args[0] == b.args[0]
        state = a.args[1]
        assert set(state) == {"task", "history", "skill_handbook", "cost_tradeoff"}
        assert state == {k:v for k,v in b.args[1].items() if k != "progress"}
        assert state["skill_handbook"] == "skill text"
    assert plus[0].args[1]["progress"]["last_execution_failed"] is None
    assert plus[0].args[1]["history"] == []
    assert plus[1].args[1]["progress"]["successful_tool_calls"] == 1
    assert plus[1].args[1]["progress"]["remaining_tool_calls"] == 1


def test_progress_recovery_and_user_separation():
    def step(*obs):
        return dict(mode="act", worker="a", output=dict(observations=obs))
    def tool(args, error=None):
        return dict(tool="wifi", arguments=args, error=error)
    failed = tool({"a":1, "b":2}, "failed")
    first = step(failed, tool({"b":2, "a":1}, "failed"))
    budget = dict(dispatches=12, tool_calls=16)
    p = dm.progress([first], budget)
    assert p["consecutive_failures"] == 2 and p["repeated_action_count"] == 1
    assert p["argument_change_count"] == 0 and p["last_execution_failed"]
    p = dm.progress([first, step(tool({"a":1}), {"user_reply":"yes"})], budget)
    assert p["clarification_turns"] == 1 and p["remaining_tool_calls"] == 13
    assert p["argument_change_count"] == 1 and not p["last_execution_failed"]
    assert p["consecutive_failures"] == 0 and p["repeated_mode_worker_count"] == 1
    assert p["remaining_steps"] == 10 and p["last_dispatch_tool_calls"] == 1


def test_final_cap_and_unavailable_worker(monkeypatch):
    ep = new_episode(monkeypatch, [], [response("search result"), response("Done")])
    ep.budget["dispatches"] = 2
    router = Mock(side_effect=[decision(SEARCH), decision(ANSWER)])
    assert dm.run(ep, "book", dm.PROGRESS, router, MODEL) == "executor_budget"
    assert list(dict(router.call_args.args[0].options)) == [ANSWER]
    assert "act__transactional_action_executor" not in ep.coordination[0]["options"]


@pytest.mark.parametrize("bad", [decision("bad"), decision(ANSWER, refusal=True)])
def test_invalid_does_not_dispatch_or_retry(monkeypatch, bad):
    ep = new_episode(monkeypatch, [], [])
    router = Mock(return_value=bad)
    assert dm.run(ep, "book", dm.BASE, router, MODEL) == "invalid_router_output"
    assert not ep.dispatches and router.call_count == 1 and ep.usage["orchestrator"]["cost_usd"] == .03


def test_abort_on_checkpoint_or_context_drift(monkeypatch):
    ep = new_episode(monkeypatch, [], [])
    with pytest.raises(ValueError, match="checkpoint"):
        dm.run(ep, "book", dm.BASE, Mock(return_value=decision(ANSWER)), "other")
    with pytest.raises(ValueError, match="context"):
        dm.run(ep, "book", dm.BASE, Mock(return_value=decision(ANSWER, state_tokens_dropped=2)), MODEL)
    assert not ep.dispatches


def test_typed_payload(monkeypatch):
    import routerlab.decision_models as api
    monkeypatch.setenv("OPENROUTER_API_KEY", "stub")
    def transport(url, body, headers, timeout):
        assert body["model"] == MODEL
        assert body["state"]["skill_handbook"] == "book"
        assert list(body["questions"]["choose_dispatch"]["criteria"]) == [ANSWER]
        return dict(model=MODEL, answers={"choose_dispatch": {"choice":ANSWER}},
                    usage=dict(input_tokens=17, cost=.001))
    build = api.build_decision_adapter
    monkeypatch.setattr(dm, "build_decision_adapter", lambda cfg, **kw: build(cfg, transport=transport, **kw))
    router = dm.choose_with(dict(kind="typed", checkpoint=MODEL, url="mock", adapter="jev"))
    c = dm.contract_for(native_bridge.ROLE_DESCRIPTIONS, dm.options(native_bridge.ROLE_DESCRIPTIONS, True))
    result = router(c, dict(skill_handbook="book"), time.monotonic()+1)
    assert result.choice == ANSWER and result.usage.cost_usd == .001
    with pytest.raises(native_bridge.EpisodeLimit):
        router(c, {}, time.monotonic()-1)


def test_chat_control_and_resume(monkeypatch, tmp_path):
    import skillorchestra_dm as runner
    import run_toolsandbox_maps_then_parser as maps
    monkeypatch.setattr(maps, "install_stable_maps", Mock())
    monkeypatch.setattr(runner, "ROOT", tmp_path)
    monkeypatch.setattr(native_bridge, "OfficialEnvironment", FakeEnvironment)
    monkeypatch.setattr(FakeEnvironment, "evaluate", lambda self: SimpleNamespace(as_dict=lambda: dict(
        similarity=1, milestone_similarity=1, minefield_similarity=0, turn_count=1)), raising=False)
    settings = json.loads(runner.SETTINGS.read_bytes())
    config = native_bridge.read_config(runner.NATIVE)
    name = settings["routers"]["control"]["checkpoint"]
    reply = dict(response(json.dumps(dict(action=ANSWER))), resolved_model=name)
    worker = dict(response("Done"), resolved_model=config["models"]["worker"]["checkpoint"])
    clients = Mock(return_value={"worker": Mock(call=Mock(return_value=worker)), "user": Mock(),
                                 "orchestrator": Mock(call=Mock(return_value=reply))})
    monkeypatch.setattr(runner, "make_clients", clients)
    opts = SimpleNamespace(run_id="unit", resume=False, split="validation")
    args = (opts, settings, config, "handbook", {}, [{"task_id":"fixture"}],
            runner.NATIVE, runner.arms(["control"]))
    runner.execute(*args)
    opts.resume = True
    runner.execute(*args)
    assert clients.call_count == 1
    public, = tmp_path.rglob("public_trace.jsonl")
    record = json.loads(public.read_text())
    assert record["usage"]["cost_usd"] == pytest.approx(.02)
    assert record["model_calls"][0]["role"] == "worker"
    assert record["coordination"][0]["resolved_model"] == name
    with pytest.raises(ValueError, match="changed"):
        runner.execute(opts, settings, config, "changed", *args[4:])


def test_balanced_order_and_guard():
    import skillorchestra_dm as runner
    pairs = runner.arms(["jev", "nemotron", "control"])
    assert len(pairs) == 5
    plan = list(runner.schedule([{"task_id":str(i)} for i in range(5)], pairs))
    assert len(set(plan)) == 25 and [a for _,a in plan[::5]] == pairs
    with pytest.raises(ValueError):
        dm.project("q", [], "", {}, .1, dm.BASE)
    with pytest.raises(ValueError):
        dm.project("q", [], "book", {}, .1, "invalid")
