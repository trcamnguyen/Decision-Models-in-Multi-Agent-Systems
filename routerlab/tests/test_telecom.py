import json
import sys
import time
from pathlib import Path
from types import ModuleType, SimpleNamespace

import pytest

from routerlab.telecom.agent import choose_role, make_agent, worker_action
from routerlab.telecom.cli import metrics
from routerlab.telecom.config import llm_args, load, manifest
from routerlab.telecom.contracts import ACTIONS, ASSISTANT_TOOLS, ROLE_TOOLS, ROLES, SINGLE, STOP_MARKER, allowed_tools, check_inventory
from routerlab.telecom.state import ProtocolViolation, public_messages, routing_state, validate_proposal

ROOT = Path(__file__).resolve().parents[1]


def test_modal_pilot_uses_native_caller_protocol(tmp_path):
    for name in ("single", "fixed", "jev"):
        path = ROOT / "configs" / "telecom" / f"modal_{name}.yaml"
        settings = load(path)
        assert settings["enforce_communication_protocol"] is False
        assert "mixed_response" not in settings["user_simulator"]
        assert "enforce_communication_protocol" not in llm_args(settings["user_simulator"])
        caller_body = llm_args(settings["user_simulator"])["extra_body"]
        assert caller_body["provider"] == {"only": ["together"], "allow_fallbacks": False}
        assert "provider" not in llm_args(settings["worker"])["extra_body"]
    invalid = tmp_path / "invalid.yaml"
    invalid.write_text('method: single\nenforce_communication_protocol: "false"\n', encoding="utf-8")
    with pytest.raises(ValueError, match="must be a boolean"):
        load(invalid)


def test_manifest_and_config_parity():
    settings = [load(ROOT / "configs" / "telecom" / f"full50_{name}.yaml") for name in ("single", "fixed", "jev")]
    for s in settings[1:]:
        for k in ("worker", "user_simulator", "budget", "dataset"):
            assert s[k] == settings[0][k]
    for key in ("worker", "user_simulator"):
        provider_args = llm_args(settings[0][key])
        assert provider_args["num_retries"] == 2
        assert "mixed_response" not in provider_args
    full = manifest(settings[0])
    pilot = manifest(load(ROOT / "configs/telecom/full50_single.yaml", ROOT / "manifests/telecom_text_v1_pilot24_s42.json"))
    assert len(full["episodes"]) == 50 and len(pilot["episodes"]) == 24
    assert pilot["episodes"] == [x for x in full["episodes"] if x in pilot["episodes"]]


def test_main300_manifest_is_frozen(tmp_path):
    cfg = load(ROOT / "configs/telecom/full50_single.yaml")
    official = manifest(cfg)
    cfg["dataset"]["manifest"] = str(ROOT / "manifests/telecom_text_main300_s42.json")
    main = manifest(cfg)
    assert len(main["episodes"]) == 300 and main["num_trials"] == 1
    assert main["episodes"][:50] == official["episodes"]
    main["episodes"][114]["canonical_task_id"] = main["episodes"][0]["canonical_task_id"]
    path = tmp_path / "changed.json"
    path.write_text(json.dumps(main), encoding="utf-8")
    cfg["dataset"]["manifest"] = str(path)
    with pytest.raises(ValueError, match="Main300"):
        manifest(cfg)


def test_main300_reuse_only_skips_verified_pilot_ids(tmp_path, monkeypatch):
    from routerlab.telecom import cli
    config_path = ROOT / "configs/telecom/full50_single.yaml"
    cfg = load(config_path, ROOT / "manifests/telecom_text_main300_s42.json")
    cfg["output_dir"] = str(tmp_path)
    selected = manifest(cfg)
    old = load(config_path, ROOT / "manifests/telecom_text_v1_pilot24_s42.json")
    pilot = manifest(old)
    source = tmp_path / "pilot"
    native = {"revision": "mock"}
    protocol = cli._protocol(old, pilot, native)
    protocol["code_sha256"] = cli.PILOT_CODE
    cli._write(source / "protocol.json", protocol)
    imported = set()
    for i, row in enumerate(pilot["episodes"]):
        eid = row["episode_id"]
        imported.add(eid)
        sim = {"reward_info": {"reward": i % 2}, "termination_reason": "user_stop", "seed": 42}
        cli._write(source / "episodes" / eid / "result.json", {
            "public": {"method": "single", "episode_id": eid, "termination_reason": "user_stop"},
            "private": {**row, "evaluation_available": True, "passed": bool(i % 2),
                        "official_reward": i % 2, "native_simulation": sim}})

    class FakeRuntime:
        installation = native

        def __init__(self, *args):
            pass

        def inspect(self):
            return {"runtime": native, "reward_basis_counts": {}}

        def check_pilot_context(self, eid, sim):
            assert eid in imported and sim["seed"] == 42

    monkeypatch.setattr(cli, "NativeRuntime", FakeRuntime)
    monkeypatch.setattr(cli, "_inputs", lambda args: (cfg, selected))
    monkeypatch.setattr(cli, "credential_errors", lambda _: [])
    queued = []

    def capture(runtime, config, selected, run_dir, pending, jobs):
        queued.append([row["episode_id"] for row in pending])
        return iter(())  # interrupt before any provider call

    monkeypatch.setattr(cli, "_execute", capture)
    args = SimpleNamespace(run_id="main", reuse_pilot=source, resume=False)
    cfg["user_simulator"]["checkpoint"] = "different-caller"
    with pytest.raises(ValueError, match="settings"):
        cli.run(args)
    assert not (tmp_path / "main").exists()
    cfg["user_simulator"] = old["user_simulator"]
    assert cli.run(args) == 2  # 276 still outstanding
    expected = [r["episode_id"] for r in selected["episodes"] if r["episode_id"] not in imported]
    assert len(expected) == 276 and queued == [expected]
    assert cli._json(tmp_path / "main/metrics.json")["passed"] == 12
    args.resume = True
    assert cli.run(args) == 2 and queued == [expected, expected]
    episode = Path("episodes") / pilot["episodes"][0]["episode_id"] / "result.json"
    target = tmp_path / "main" / episode
    assert target.read_bytes() == (source / episode).read_bytes()
    target.write_text("{}", encoding="utf-8")
    with pytest.raises(ValueError, match="changed pilot checkpoint"):
        cli.run(args)
    assert cli._json(source / episode)["private"]["passed"] is False


def test_role_isolation_and_inventory():
    assert len(ASSISTANT_TOOLS) == 13
    assert set().union(*ROLE_TOOLS.values()) == ASSISTANT_TOOLS
    assert set(allowed_tools(SINGLE, ASSISTANT_TOOLS)) == ASSISTANT_TOOLS
    assert "refuel_data" in ROLE_TOOLS[ROLES[1]] and "refuel_data" not in ROLE_TOOLS[ROLES[2]]
    assert all("toggle_airplane_mode" not in tools for tools in ROLE_TOOLS.values())
    with pytest.raises(ValueError):
        check_inventory(ASSISTANT_TOOLS | {"unknown_tool"})


def test_public_projection_and_private_rejection():
    user = {"role": "user", "content": "I still have no signal", "raw_data": {"task_id": "SECRET"}}
    assert public_messages(user) == [{"role": "user", "content": user["content"]}]
    with pytest.raises(ProtocolViolation):
        public_messages({"role": "tool", "requestor": "user", "content": "private phone state"})
    with pytest.raises(ProtocolViolation):
        public_messages({"role": "user", "tool_calls": [{"name": "toggle_airplane_mode"}]})


def call(id, tool, args):
    return {"role": "assistant", "content": None, "tool_calls": [{"id": id, "name": tool, "arguments": args, "requestor": "assistant"}]}


def result(id, error=False):
    return {"role": "tool", "id": id, "content": "failed" if error else "ok", "requestor": "assistant", "error": error}


def test_observed_recovery_and_pending_exact_arguments():
    rows = [call("a", "get_customer_by_id", {"id": "x"}), result("a", True),
            call("b", "get_customer_by_id", {"id": "y"}), result("b"),
            {"role": "user", "content": "Still broken"}]
    history = [x for m in rows for x in public_messages(m)]
    view = routing_state(history, ASSISTANT_TOOLS, assistant_turns=2, max_native_steps=200)
    assert view["pending_operations"][0]["arguments"] == {"id": "x"}
    assert view["evidence"][0]["arguments"] == {"id": "y"}
    assert view["conversation"][-1]["content"] == "Still broken"
    history += public_messages(call("c", "get_customer_by_id", {"id": "x"})) + public_messages(result("c"))
    assert not routing_state(history, ASSISTANT_TOOLS, assistant_turns=3, max_native_steps=200)["pending_operations"]


def test_validate_rejects_cross_role_and_non_atomic():
    message = call("x", "refuel_data", {})
    with pytest.raises(ProtocolViolation):
        validate_proposal(message, ROLE_TOOLS[ROLES[2]])
    message["content"] = "mixed"
    with pytest.raises(ProtocolViolation):
        validate_proposal(message, ROLE_TOOLS[ROLES[1]])
    with pytest.raises(ProtocolViolation):
        validate_proposal({"role": "assistant", "content": STOP_MARKER}, ASSISTANT_TOOLS, stop_marker=STOP_MARKER)


def test_tool_only_decodes_one_authorized_call_without_forwarding_preamble():
    reply = SimpleNamespace(**call("a", "get_data_usage", {"id": "x"}))
    reply.content = "Checking now."
    reply.raw_data = {"choices": [{"message": {"content": reply.content}}]}
    with pytest.raises(ProtocolViolation):
        worker_action(reply, ASSISTANT_TOOLS, "reject")
    action, proposal, omitted = worker_action(reply, ASSISTANT_TOOLS, "tool_only")
    assert omitted and action.content is None and reply.content == "Checking now."
    assert action.raw_data == reply.raw_data and "Checking now." not in json.dumps(proposal)
    assert proposal["tool_calls"] == [{"id": "a", "name": "get_data_usage", "arguments": {"id": "x"}}]
    with pytest.raises(ProtocolViolation):
        worker_action(reply, ROLE_TOOLS[ROLES[2]], "tool_only")
    reply.tool_calls *= 2
    with pytest.raises(ProtocolViolation):
        worker_action(reply, ASSISTANT_TOOLS, "tool_only")


def test_fixed_and_dynamic_choices():
    for step in range(8):
        assert choose_role("fixed", step, {}, None, 0)["action"] == ROLES[step % 4]
        assert choose_role("single", step, {}, None, 0)["action"] == SINGLE
    policy = SimpleNamespace(select=lambda state, deadline: {"valid": True, "action": state["choice"]})
    assert choose_role("dynamic", 0, {"choice": ROLES[2]}, policy, 0)["action"] == ROLES[2]
    assert choose_role("dynamic", 0, {"choice": "bogus"}, policy, 0)["valid"] is False


def _fake_native(monkeypatch):
    class HalfDuplex:
        def __init__(self, tools, domain_policy):
            self.tools, self.domain_policy = tools, domain_policy
    class Message(SimpleNamespace):
        pass
    for name, attrs in {
        "tau2.agent.base_agent": {"HalfDuplexAgent": HalfDuplex},
        "tau2.agent.llm_agent": {"AGENT_INSTRUCTION": "official instruction", "SYSTEM_PROMPT": "{agent_instruction}\n{domain_policy}"},
        "tau2.data_model.message": {"AssistantMessage": Message, "SystemMessage": Message,
                                    "UserMessage": Message, "ToolCall": Message, "ToolMessage": Message},
        "tau2.utils.llm_utils": {"generate": None},
    }.items():
        module = ModuleType(name)
        module.__dict__.update(attrs)
        monkeypatch.setitem(sys.modules, name, module)
    return Message


def test_mock_native_agent_dispatch_tool_handoff_and_stop(monkeypatch):
    Message = _fake_native(monkeypatch)
    model_inputs = []
    def generate(**kwargs):
        model_inputs.append(kwargs)
        assert kwargs["parallel_tool_calls"] is False
        if len(model_inputs) == 1:
            return Message(**call("x", "get_data_usage", {"id": "1"}), usage={}, cost=0.1)
        return Message(role="assistant", content="Check airplane mode.", tool_calls=None, usage={}, cost=0.1)
    class Policy:
        def select(self, state, deadline):
            assert "SECRET" not in json.dumps(state)
            if state["coordination"]["assistant_turns"] == 0:
                choice = ROLES[1]
            elif state["coordination"]["assistant_turns"] == 1:
                assert state["evidence"][-1]["tool"] == "get_data_usage"
                choice = ROLES[2]
            else:
                choice = "STOP"
            return {"action": choice, "valid": True, "usage": {}}
    agent = make_agent([SimpleNamespace(name=n) for n in ASSISTANT_TOOLS], "policy",
                       settings={"method": "dynamic", "budget": {"max_native_steps": 200, "wall_time_seconds": 900}},
                       llm="mock", llm_args={}, policy=Policy(), generate_fn=generate)
    state = agent.get_init_state()
    _, state = agent.generate_next_message(Message(role="user", content="No data", raw_data={"task": "SECRET"}), state)
    _, state = agent.generate_next_message(Message(**result("x")), state)
    reply, _ = agent.generate_next_message(Message(role="user", content="Fixed"), state)
    assert agent.is_stop(reply) and len(model_inputs) == 2
    assert [x["selected_role"] for x in agent.dispatches] == [ROLES[1], ROLES[2], "STOP"]
    assert set(t.name for t in model_inputs[0]["tools"]) == ROLE_TOOLS[ROLES[1]]
    assert set(t.name for t in model_inputs[1]["tools"]) == ROLE_TOOLS[ROLES[2]]
    assert "SECRET" not in json.dumps(agent.public_history)
    assert all(not hasattr(m, "raw_data") for inputs in model_inputs for m in inputs["messages"])


def test_metrics_do_not_count_infrastructure_as_task_failure():
    rows = [
        {"public": {}, "private": {"evaluation_available": True, "passed": True, "official_reward": 1}},
        {"public": {}, "private": {"evaluation_available": False, "passed": False, "error": {"kind": "protocol_failure"}}},
        {"public": {}, "private": {"evaluation_available": False, "passed": None, "error": {"kind": "infrastructure_error"}}},
    ]
    m = metrics(rows, 3)
    assert m["pass_rate"] == 0.5 and m["official_pass_rate"] == 1.0
    assert m["infrastructure_failures"] == 1
    assert m["reported_costs"]["native_user_cost"] == {"sum": None, "episodes_with_value": 0}


def test_provider_cost_distinguishes_unpriced_from_zero():
    from routerlab.telecom.native import _total_cost
    from routerlab.telecom.state import reported_cost
    assert reported_cost({"cost": 0.0, "raw_data": {"usage": {"prompt_tokens": 50}}}) is None
    assert reported_cost({"cost": 0.0, "raw_data": {"usage": {"cost": 0.002}}}) == 0.002
    assert reported_cost({"raw_data": {"usage": {"cost": 0}}}) == 0.0
    assert _total_cost([0.02, None]) is None
    assert _total_cost([0, 0.02]) == 0.02


def test_parallel_pause_drains_started_episodes(monkeypatch):
    from concurrent.futures import Future
    from routerlab.telecom import cli
    submitted = []

    class Pool:
        def __init__(self, **kwargs):
            assert kwargs["max_workers"] == 2

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            pass

        def submit(self, fn, row):
            submitted.append(row)
            future = Future()
            future.set_result(({}, {"passed": None if row == 1 else False}))
            return future

    monkeypatch.setattr(cli, "ProcessPoolExecutor", Pool)
    done = list(cli._execute(None, {}, {}, None, [1, 2, 3, 4], 2))
    assert submitted == [1, 2]
    assert sorted(row for row, _ in done) == [1, 2]


def test_mock_cli_resume_and_infrastructure_retry(tmp_path, monkeypatch):
    from routerlab.telecom import cli
    config = load(ROOT / "configs/telecom/full50_single.yaml")
    config["output_dir"] = str(tmp_path)
    selected = manifest(config)
    selected["episodes"] = selected["episodes"][:2]
    monkeypatch.setattr(cli, "_inputs", lambda args: (config, selected))
    monkeypatch.setattr(cli, "credential_errors", lambda _: [])
    calls = []
    class FakeRuntime:
        def __init__(self, *args):
            pass
        def inspect(self):
            return {"runtime": {"revision": "mock"}, "reward_basis_counts": {}}
        def run_episode(self, row):
            ep = row["episode_id"]
            calls.append(ep)
            if len(calls) == 2:
                return ({"episode_id": ep, "termination_reason": "infrastructure_error"},
                        {"evaluation_available": False, "passed": None, "error": {"kind": "infrastructure_error"}})
            return ({"episode_id": ep, "termination_reason": "user_stop"},
                    {"evaluation_available": True, "passed": True, "official_reward": 1})
    monkeypatch.setattr(cli, "NativeRuntime", FakeRuntime)
    args = SimpleNamespace(run_id="resume-test", resume=False, retry_infrastructure=False)
    assert cli.run(args) == 2
    args.resume = True
    assert cli.run(args) == 2 and len(calls) == 2
    args.retry_infrastructure = True
    assert cli.run(args) == 0 and len(calls) == 3 and calls[1] == calls[2]
    out = tmp_path / "resume-test"
    assert json.loads((out / "metrics.json").read_text())["passed"] == 2
    assert len((out / "public_trace.jsonl").read_text().splitlines()) == 2
