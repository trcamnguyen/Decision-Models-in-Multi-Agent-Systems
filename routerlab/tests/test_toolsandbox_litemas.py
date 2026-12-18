"""Jev-LiteMAS on the ToolSandbox harness, with scripted models and environment."""
from __future__ import annotations

import copy
import json
import time
from collections import deque
from pathlib import Path
from types import SimpleNamespace

import pytest
import yaml

from routerlab.toolsandbox.config import load_config, validate
from routerlab.toolsandbox.contracts import ROUTED_ROLES
from routerlab.toolsandbox.litemas import LiteMASPolicy, digest, parse_review, pool_fingerprint, reached_environment
from routerlab.toolsandbox.workflow import run_episode_with_retry


CONFIGS = Path(__file__).resolve().parents[1] / "configs/toolsandbox"
# Computed from the sources and the jev114 profile of commit 781c4bb (official cap-7 runs).
OFFICIAL_POOL = "0b475dcbc587665b41f9bad33b5196db0f7bae68cbe9183942280927ba00b484"
# Rubric approved and frozen on 2026-12-18.
FROZEN_RUBRIC = "63fa284a3d3ae6e50c286599defa3fa0655aedd9a19264e21978bfbe4b4918e5"
CONTACT, SEND = "personal_context_retriever", "transactional_action_executor"
TOOLS = {CONTACT: ["search_contacts"], SEND: ["send_message_with_phone_number"]}


@pytest.fixture
def config():
    return load_config(CONFIGS / "litemas_jev114.yaml")


def test_rubric_is_the_frozen_one(config):
    assert digest(config["litemas"]["rubric"]) == FROZEN_RUBRIC


def test_expert_pool_is_the_official_one(config):
    assert pool_fingerprint(config) == OFFICIAL_POOL
    changed = copy.deepcopy(config)
    changed["models"]["qwen35_9b"]["temperature"] = 0.1
    assert pool_fingerprint(changed) != OFFICIAL_POOL


def test_committed_config_matches_the_official_jev114_profile(config):
    profile = yaml.safe_load((CONFIGS / "official_router_profiles.yaml").read_text(encoding="utf-8"))["jev114"]
    assert config["router_model"] == config["litemas"]["screener_model"] == profile["router_model"]


@pytest.mark.parametrize("change", [
    lambda c: c["litemas"].update(rubric=[]),
    lambda c: c["litemas"].update(unknown=1),
    lambda c: c["litemas"].pop("screener_model"),
    lambda c: c["litemas"].update(strict_budget="yes"),
    lambda c: c["workflow"].update(method="e1"),
])
def test_invalid_sections_are_rejected(config, change):
    change(config)
    with pytest.raises(ValueError):
        validate(config)


def output(status, message=None, evidence=(), calls=()):
    text = json.dumps({"status": status, "message_to_user": message, "evidence_event_ids": list(evidence),
                       "blocked_tool": None})
    turns = [{"text": "", "tool_calls": [
        {"id": f"c{i}", "name": name, "arguments": args} for i, (name, args) in enumerate(calls)
    ]}] if calls else []
    return [*turns, {"text": text, "tool_calls": []}]


class Choices:
    def __init__(self, actions):
        self.actions, self.calls = deque(actions), []

    def choose(self, state, contract, *, deadline, timeout):
        self.calls.append((json.loads(json.dumps(state, default=str)), [name for name, _ in contract.options]))
        action = self.actions.popleft()
        return {"action": action, "valid": action in self.calls[-1][1], "probabilities": None,
                "metadata": {}, "usage": {"input_tokens": 10, "output_tokens": 1, "cost_usd": 0.001}}


class Chat:
    def __init__(self, responses):
        self.responses, self.calls = deque(responses), []

    def call(self, messages, **options):
        self.calls.append(json.loads(json.dumps(messages)))
        response = self.responses.popleft()
        return {"usage": {"input_tokens": 100, "output_tokens": 10, "cost_usd": 0.01},
                "assistant_message": {"role": "assistant", "content": ""}, "tool_calls": [], **response}


@pytest.fixture
def play(monkeypatch, config):
    def run(routes, screens, reviews, outputs, *, budget=12, stop_guard=True):
        messages = [{"role": "user", "content": "Tell Ann I am late"}]
        emitted = []

        class Environment:
            categories = ("HIDDEN_CATEGORY",)

            def __init__(self, *_):
                pass

            def dialogue(self):
                return list(messages)

            def validate_registry(self):
                return {"ok": True}

            def tool_schemas(self, role):
                return [{"name": name} for name in TOOLS.get(role, ())]

            def available_tools(self, role):
                return {name: SimpleNamespace(__name__=name) for name in TOOLS.get(role, ())}

            def available_tools_by_role(self, *, single_agent=False):
                return {role: TOOLS.get(role, []) for role in ROUTED_ROLES}

            def execute_tool_calls(self, role, calls, *, start_index):
                return [{"event_id": f"tool-{start_index + 1}", "tool": call["name"], "arguments": call["arguments"],
                         "result": "+1555" if call["name"] == "search_contacts" else "None", "error": None,
                         "mutation": call["name"] not in ("search_contacts",)} for call in calls]

            def add_agent_message(self, text):
                emitted.append(text)
                messages.append({"role": "assistant", "content": text})

            def evaluate(self):
                return SimpleNamespace(as_dict=lambda: {"similarity": 1.0})

        monkeypatch.setattr("routerlab.toolsandbox.workflow.OfficialEnvironment", Environment)
        config["budget"]["max_executor_steps"] = budget
        config["litemas"]["stop_guard"] = stop_guard
        router, screener = Choices(routes), Choices(screens)
        reviewer = Chat([{"text": text} for text in reviews])
        expert = Chat([turn for item in outputs for turn in item])
        policy = LiteMASPolicy(config, router=router, screener=screener, reviewer=reviewer)
        clients = {alias: expert for alias in config["models"]}
        public, _ = run_episode_with_retry({"task_id": "secret_scenario_name"}, {}, config, clients, policy)
        return SimpleNamespace(public=public, summary=public["litemas"], router=router, screener=screener,
                               reviewer=reviewer, expert=expert, emitted=emitted)
    return run


LOOKUP = output("progress", evidence=["tool-1"], calls=[("search_contacts", {"name": "Ann"})])
WRONG = output("complete", "Sent: I am early", ["tool-2"],
               [("send_message_with_phone_number", {"phone_number": "+1555", "content": "I am early"})])
FIXED = output("complete", "Sent: I am late", ["tool-3"],
               [("send_message_with_phone_number", {"phone_number": "+1555", "content": "I am late"})])
REVISE = json.dumps({"verdict": "revise", "feedback": "The message must say late"})
ACCEPT = json.dumps({"verdict": "accept", "feedback": ""})


def test_full_episode_follows_figure_2b(play):
    result = play([CONTACT, SEND, "STOP"], ["pass", "escalate", "pass"], [REVISE], [LOOKUP, WRONG, FIXED])
    assert [event["kind"] for event in result.public["trajectory"]] == [
        "route", "expert", "screen", "route", "expert", "screen", "review", "repair", "screen", "route",
    ]
    assert result.public["termination_reason"] == "policy_stop"
    assert result.emitted == ["Sent: I am late"]
    assert result.summary["gen_calls"] == 4
    assert (result.summary["screens"], result.summary["escalations"]) == (3, 1)
    assert result.summary["revises_after_tool_execution"] == result.summary["repairs_calling_tools"] == 1
    usage = result.public["usage"]
    parts = ("router", "screener", "reviewer", "expert", "repair")
    assert usage["input_tokens"] == sum(usage[f"{part}_input_tokens"] for part in parts)


def test_router_sees_expert_outputs_and_shared_budget(play):
    result = play([CONTACT, SEND, "STOP"], ["pass", "escalate", "pass"], [REVISE], [LOOKUP, WRONG, FIXED])
    first, second, last = result.router.calls
    assert "STOP" not in first[1] and "STOP" not in first[0]["allowed_actions"] + list(first[0]["agent_profiles"])
    assert first[0]["expert_outputs"] == []
    assert second[1][-1] == "STOP"
    assert second[0]["expert_outputs"][0]["output"]["tool_calls"][0]["result"] == "+1555"
    assert [item["version"] for item in last[0]["expert_outputs"]] == [1, 2, 3]
    assert last[0]["expert_outputs"][1]["review"] == {"verdict": "revise", "feedback": "The message must say late"}
    assert last[0]["budget"]["executor_steps_remaining"] == 12 - 4


def test_screener_and_reviewer_get_the_same_input_without_scoring_data(play):
    result = play([CONTACT, SEND, "STOP"], ["pass", "escalate", "pass"], [REVISE], [LOOKUP, WRONG, FIXED])
    reviewed = json.loads(result.reviewer.calls[0][1]["content"])
    assert reviewed == result.screener.calls[1][0]
    assert reviewed["artifact"]["message_to_user"] == "Sent: I am early"
    assert reviewed["artifact"]["tool_calls"][0]["outcome"] == "succeeded"
    assert [item["expert"] for item in reviewed["previous_outputs"]] == [CONTACT]
    assert result.screener.calls[0][0]["previous_outputs"] == []
    assert set(reviewed["expert_responsibilities"]) == set(reviewed["available_tools_by_role"]) == set(ROUTED_ROLES)
    assert all(reviewed["expert_responsibilities"].values())
    seen = json.dumps([result.screener.calls, result.reviewer.calls, result.router.calls])
    assert "secret_scenario_name" not in seen and "HIDDEN_CATEGORY" not in seen


def test_repair_adds_feedback_to_the_user_payload_only(play):
    result = play([CONTACT, SEND, "STOP"], ["pass", "escalate", "pass"], [REVISE], [LOOKUP, WRONG, FIXED])
    normal, repair = result.expert.calls[2], result.expert.calls[4]
    assert normal[0] == repair[0]  # the expert's own system prompt is untouched
    assert "revision_request" not in json.loads(normal[1]["content"])
    request = json.loads(repair[1]["content"])["revision_request"]
    assert request["feedback"] == "The message must say late"
    assert request["previous_artifact"]["message_to_user"] == "Sent: I am early"


def test_rejected_reply_is_not_delivered_when_the_repair_drops_it(play):
    result = play([CONTACT, SEND, "STOP", "STOP"], ["pass", "escalate", "pass"], [REVISE],
                  [LOOKUP, WRONG, output("progress")])
    assert result.emitted == []
    assert result.public["termination_reason"] == "stop_incomplete"
    assert result.public["diagnostics"]["rejected_stops"] == 2


def test_stop_guard_can_be_disabled(play):
    result = play([CONTACT, "STOP"], ["pass"], [], [LOOKUP], stop_guard=False)
    assert result.public["termination_reason"] == "policy_stop"
    assert result.public["finalization"]["response_emitted"] is False


def test_review_consumes_budget_and_strict_budget_skips_the_repair(play):
    result = play([CONTACT, SEND], ["pass", "escalate"], [REVISE], [LOOKUP, WRONG], budget=3)
    assert result.public["termination_reason"] == "budget_exhausted"
    assert result.summary["gen_calls"] == 3
    assert result.summary["revision_pending_at_end"] is True
    assert result.emitted == []


def test_unparsable_review_is_retried_then_reported(play, config):
    recovered = play([CONTACT, "STOP"], ["escalate"], ["not json", ACCEPT], [LOOKUP], stop_guard=False)
    assert (recovered.summary["accepts"], recovered.summary["gen_calls"]) == (1, 2)
    config["retry"]["max_episode_retries"] = 0
    failed = play([CONTACT], ["escalate"], ["not json", "{}"], [LOOKUP])
    assert failed.public["termination_reason"] == "review_error"
    assert failed.summary["accepts"] == 0


@pytest.mark.parametrize("text", ['{"verdict":"revise","feedback":" "}', '{"verdict":"ok"}', "[]"])
def test_parse_review_rejects_malformed_verdicts(text):
    with pytest.raises(ValueError):
        parse_review(text)


@pytest.mark.parametrize("call, expected", [
    ({"error": None}, True),
    ({"error": "NoDataError: no match"}, True),
    ({"error": "tool_not_allowed_for_role"}, False),
    ({"cached_from": "tool-1"}, False),
    ({"rejected_proposal": "ungrounded"}, False),
])
def test_only_calls_that_reached_the_environment_count_as_executed(call, expected):
    assert reached_environment(call) is expected
