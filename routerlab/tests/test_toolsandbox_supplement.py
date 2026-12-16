"""Tests for the ToolSandbox v1 supplement (S1-S7). The frozen harness is not modified."""

from __future__ import annotations

import copy
import json
import sys
from collections import Counter
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts" / "toolsandbox_supplement"))

import common  # noqa: E402
from baseline_policies import FixedPolicy, RandomPolicy, random_action  # noqa: E402
from order_sensitivity import (  # noqa: E402
    CONDITIONS, canonical_state, order_for, permute_contract, permute_response_format, permute_state, rotation,
)
from routerlab.config import DecisionModelConfig  # noqa: E402
from routerlab.decision_models import _systemone_question, resolve_decision_model  # noqa: E402
from routerlab.toolsandbox.config import load_config  # noqa: E402
from routerlab.toolsandbox.contracts import ACTIONS, EpisodeState  # noqa: E402
from routerlab.toolsandbox.prompts import CARDS, CONTRACT, CURRENT_STATE_INSTRUCTIONS  # noqa: E402

NEW = common.SUPPLEMENT_CONFIGS
OLD = common.ORIGINAL_CONFIGS
BASES = {"random.json": "jev114.json", "fixed.json": "jev114.json", "laya.json": "jev114.json",
         "pplx11.json": "jev114.json", "qwen38_27b.json": "deepseek.json", "qwen25_7b.json": "deepseek.json"}
ALLOWED = {"random.json": {"run_name", "output_dir"}, "fixed.json": {"run_name", "output_dir"},
           "laya.json": {"run_name", "output_dir", "router_model"},
           "pplx11.json": {"run_name", "output_dir", "router_model"},
           "qwen38_27b.json": {"run_name", "output_dir", "router_model", "output_caps.router"},
           "qwen25_7b.json": {"run_name", "output_dir", "router_model", "output_caps.router"}}


def read(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def flatten(value, prefix=""):
    if isinstance(value, dict):
        out = {}
        for key, item in value.items():
            out.update(flatten(item, f"{prefix}.{key}" if prefix else key))
        return out or {prefix: {}}
    return {prefix: value}


def changed_paths(new: dict, old: dict) -> set[str]:
    a, b = flatten(new), flatten(old)
    return {k for k in a.keys() | b.keys() if a.get(k, object()) != b.get(k, object())}


def covered(path: str, allowed: set[str]) -> bool:
    return any(path == item or path.startswith(item + ".") for item in allowed)


# ----------------------------------------------------------------------------- configs
@pytest.mark.parametrize("name", sorted(BASES))
def test_new_config_changes_only_allowed_keys(name):
    new, old = read(NEW / name), read(OLD / BASES[name])
    unexpected = {p for p in changed_paths(new, old) if not covered(p, ALLOWED[name])}
    assert not unexpected, unexpected
    assert new["output_dir"] == "runs/toolsandbox/v1-supplement"


@pytest.mark.parametrize("name", sorted(BASES))
def test_new_config_keeps_frozen_protocol(name):
    config = load_config(NEW / name)
    assert Path(config["dataset"]["manifest"]) == common.MANIFEST.resolve()
    assert config["dataset"]["seed"] == 42
    assert len(read(common.MANIFEST)["episodes"]) == 129
    assert config["budget"] == {"max_executor_steps": 12, "max_tool_calls": 16,
                                "max_tool_calls_per_dispatch": 7, "wall_time_seconds": 600}
    assert config["retry"] == {"max_episode_retries": 1, "termination_reasons": ["executor_error"]}
    workflow = config["workflow"]
    assert (workflow["method"], workflow["router_state"], workflow["state_contract"], workflow["routing_streaks"]) == \
        ("e3", "evidence_only", "current_state_v1", True)
    reference = load_config(OLD / BASES[name])
    assert config["models"] == reference["models"]
    assert config["expert_pool"] == reference["expert_pool"]
    assert config["user_simulator_model"] == reference["user_simulator_model"]
    assert config["output_caps"]["user_simulator"] == 512


def test_baseline_configs_keep_router_model_unused():
    for name in ("random.json", "fixed.json"):
        assert read(NEW / name)["router_model"] == read(OLD / "jev114.json")["router_model"]


def test_qwen_router_configs():
    deepseek = read(OLD / "deepseek.json")["router_model"]["extra_body"]["response_format"]
    q38 = read(NEW / "qwen38_27b.json")
    q25 = read(NEW / "qwen25_7b.json")
    for config in (q38, q25):
        assert config["workflow"]["router"] == "model"
        assert config["output_caps"]["router"] == 256
        assert config["router_model"]["temperature"] == 0
        assert config["router_model"]["extra_body"]["response_format"] == deepseek
        assert config["router_model"]["context_limit"] >= 16384
    body = q38["router_model"]["extra_body"]
    assert q38["router_model"]["checkpoint"] == "qwen/qwen3.8-27b"
    assert body["reasoning"] == {"enabled": False}
    assert body["provider"] == {"order": ["crusoe/bf16"], "allow_fallbacks": False, "require_parameters": True}
    assert q38["router_model"]["context_limit"] == 262144
    assert set(q25["router_model"]["extra_body"]) == {"response_format"}
    assert q25["router_model"]["checkpoint"] == "Qwen/Qwen2.5-7B-Instruct"


def test_laya_and_pplx_resolve_to_existing_registry_pairs(monkeypatch):
    laya = resolve_decision_model(DecisionModelConfig(**read(NEW / "laya.json")["router_model"]))
    assert (laya.adapter, laya.device, laya.context_limit) == ("laya", "cpu", 1024)
    assert laya.revision == "989e28febe5886389496fe13a8036c62b2a20ae0"
    monkeypatch.setenv("JEV_BASE_URL", "https://example.invalid/v1/systemone")
    pplx = resolve_decision_model(DecisionModelConfig(**read(NEW / "pplx11.json")["router_model"]))
    assert (pplx.name, pplx.provider, pplx.adapter) == ("jev", "http", "systemone_http")
    assert pplx.api_key_env == "JEV_API_KEY" and pplx.base_url == "https://example.invalid/v1/systemone"
    assert pplx.checkpoint == "perplexity-ai/pplx-decider-v1.1-27b@61eca6f0005b60e4b5f673c51fa2fd0035071314"


# ----------------------------------------------------------------------------- policies
def state(task="task-a", steps=0):
    value = EpisodeState(task_id=task, categories=(), dialogue=[])
    value.executor_steps = steps
    return value


def test_random_policy_is_keyed_by_seed_task_and_step_only():
    policy = RandomPolicy(42)
    first = [policy.select({}, state("t", k), 0)["action"] for k in range(12)]
    again = [RandomPolicy(42).select({"anything": 1}, state("t", k), 0)["action"] for k in reversed(range(12))]
    assert first == list(reversed(again))
    assert first != [RandomPolicy(43).select({}, state("t", k), 0)["action"] for k in range(12)]
    decision = policy.select({}, state("t", 3), 0)
    assert decision["valid"] and decision["usage"] == {}
    assert decision["metadata"] == {"policy": "random", "seed": 42, "rng_key": decision["metadata"]["rng_key"],
                                    "router_model_called": False}


def test_random_policy_is_uniform_over_all_seven_actions_and_never_forces_stop():
    counts = Counter(random_action(42, f"task-{i}", k) for i in range(1000) for k in range(14))
    assert set(counts) == set(ACTIONS)
    expected = 14000 / 7
    assert all(abs(c - expected) < 0.08 * expected for c in counts.values()), counts
    # executor budget exhausted: the policy still draws, the harness ends with executor_budget
    exhausted = {"budget": {"executor_steps_remaining": 0}}
    draws = {RandomPolicy(s).select(exhausted, state("t", 12), 0)["action"] for s in range(60)}
    assert draws - {"STOP"}


def test_fixed_policy_uses_default_sequence():
    policy = FixedPolicy()
    payload = {"budget": {"executor_steps_remaining": 12}}
    actions = [policy.select(payload, state("t", k), 0)["action"] for k in range(7)]
    assert actions == list(ACTIONS)
    assert policy.select(payload, state("t", 0), 0)["metadata"]["router_model_called"] is False


def test_random_policy_drives_frozen_e3_episode_end_to_end():
    pytest.importorskip("tool_sandbox")
    from routerlab.toolsandbox.official import load_named_scenarios
    from routerlab.toolsandbox.workflow import run_episode_with_retry

    config = load_config(NEW / "random.json")
    scenarios = load_named_scenarios(42)
    task = "add_contact_with_name_and_phone_number"
    report = json.dumps({"artifact_type": "capability_report", "status": "no_progress", "observations": [],
                         "resolved_requirements": [], "unresolved_requirements": [], "message_to_user": None,
                         "confidence": 0.0})

    class Client:
        def __init__(self):
            self.systems = []

        def call(self, messages, **kwargs):
            self.systems.append(messages[0]["content"])
            return {"tool_calls": [], "text": report, "usage": {}, "assistant_message": {}}

    traces = []
    for _ in range(2):
        client = Client()
        public, _ = run_episode_with_retry({"task_id": task}, scenarios, config,
                                           {"qwen35_9b": client, "qwen35_9b_user_simulator": client}, RandomPolicy(44))
        traces.append(public)
        assert public["state_contract"] == "current_state_v1" and public["routing_streaks"]
        assert client.systems and all(CURRENT_STATE_INSTRUCTIONS in s for s in client.systems)
        for event in public["trajectory"]:
            assert event["router_state"]["state_contract"] == "current_state_v1"
            assert event["action"] == random_action(44, task, event["step"])
    assert [e["action"] for e in traces[0]["trajectory"]] == [e["action"] for e in traces[1]["trajectory"]]


# ----------------------------------------------------------------------------- S7 rotations
def sample_state():
    return {
        "protocol_version": "toolsandbox-routing-v5", "state_contract": "current_state_v1", "task_id": "t",
        "user_dialogue": [{"role": "user", "content": "hi"}], "current_state": {"device": {}},
        "budget": {"executor_steps_remaining": 12, "tool_calls_remaining": 16}, "last_dispatch": None,
        "coordination": {"final_response_ready": False, "same_role_streak": 0, "no_progress_streak": 0},
        "allowed_actions": list(ACTIONS),
        "available_capabilities_by_role": {role: [role + "_cap"] for role in ACTIONS[:-1]},
    }


def test_seven_distinct_rotations_and_a_repeat_of_the_original():
    orders = {order_for(c) for c in CONDITIONS}
    assert len(orders) == 7 and order_for("rot0") == order_for("repeat") == ACTIONS
    assert len(CONDITIONS) == 8
    assert {o[0] for o in orders} == set(ACTIONS)


@pytest.mark.parametrize("r", range(7))
def test_rotation_is_applied_everywhere_and_undone_exactly(r):
    order = rotation(r)
    original = {**sample_state(), "agent_profiles": CARDS}
    rotated = permute_state(original, order)
    assert rotated["allowed_actions"] == list(order)
    assert list(rotated["agent_profiles"]) == list(order)
    assert list(rotated["available_capabilities_by_role"]) == [a for a in order if a != "STOP"]
    assert all(rotated["agent_profiles"][k] == CARDS[k] for k in ACTIONS)
    untouched = {k: v for k, v in original.items()
                 if k not in ("allowed_actions", "agent_profiles", "available_capabilities_by_role")}
    assert {k: rotated[k] for k in untouched} == untouched
    assert json.dumps(canonical_state(rotated)) == json.dumps(original)

    contract = permute_contract(order)
    assert [k for k, _ in contract.options] == list(order)
    assert dict(contract.options) == dict(CONTRACT.options)
    assert (contract.name, contract.instructions) == (CONTRACT.name, CONTRACT.instructions)
    assert list(_systemone_question(contract)[CONTRACT.name]["criteria"]) == list(order)

    schema = read(OLD / "deepseek.json")["router_model"]["extra_body"]["response_format"]
    permuted = permute_response_format(schema, order)
    assert permuted["json_schema"]["schema"]["properties"]["action"]["enum"] == list(order)
    back = permute_response_format(permuted, ACTIONS)
    assert back == schema


def test_rotation_of_logged_states_round_trips():
    path = common.log_root() / "jev114-129" / "s42" / "public_trace.jsonl"
    if not path.exists():
        pytest.skip("original logs not available")
    with path.open(encoding="utf-8") as handle:
        row = json.loads(handle.readline())
    for event in row["trajectory"]:
        request = event["decision"]["request"]["state"]
        for r in range(7):
            assert json.dumps(canonical_state(permute_state(copy.deepcopy(request), rotation(r))),
                              ensure_ascii=False) == json.dumps(request, ensure_ascii=False)


# ----------------------------------------------------------------------------- updated base (781c4bb)
@pytest.mark.parametrize("name", sorted(BASES))
def test_policies_build_the_v1_contract_for_supplement_configs(name):
    from routerlab.toolsandbox.policies import _routing_contract
    config = load_config(NEW / name)
    contract, cards = _routing_contract(config)
    assert contract == CONTRACT and cards == CARDS and list(cards) == list(CARDS)
    # none of the official cap-7 opt-ins may be switched on by the copied v1 configs
    for flag in ("operation_handoff", "operation_grounding", "observe_tool_repeats", "exact_tools",
                 "evidence_handoff", "direct_clarification", "routing_review", "fill_read_reply",
                 "single_agent_dispatch_cap"):
        assert not config["workflow"].get(flag)
    assert config["services"] == {"maps_backend": "upstream"}
