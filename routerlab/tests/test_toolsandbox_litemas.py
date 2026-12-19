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
from routerlab.toolsandbox.litemas import LiteMASPolicy, digest, parse_review, pool_fingerprint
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
    lambda c: c["litemas"].update(max_revisions=-1),
    lambda c: c["workflow"].update(method="e1"),
])
def test_invalid_sections_are_rejected(config, change):
    change(config)
    with pytest.raises(ValueError):
        validate(config)


def call(name, args, index=0):
    """One model response that proposes a tool call."""
    return {"text": "", "tool_calls": [{"id": f"c{index}", "name": name, "arguments": args}]}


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
        emitted, executed = [], []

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
                executed.extend((call["name"], call["arguments"]) for call in calls)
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
                               reviewer=reviewer, expert=expert, emitted=emitted, executed=executed)
    return run


SEND_TOOL = "send_message_with_phone_number"
EARLY, LATE = ({"phone_number": "+1555", "content": f"I am {word}"} for word in ("early", "late"))
LOOKUP = output("progress", evidence=["tool-1"], calls=[("search_contacts", {"name": "Ann"})])
SENT = output("complete", "Sent: I am late", ["tool-2"])
FIXED = [call(SEND_TOOL, EARLY), call(SEND_TOOL, LATE), *SENT]
REVISE = json.dumps({"verdict": "revise", "feedback": "The message must say late"})
ACCEPT = json.dumps({"verdict": "accept", "feedback": ""})


def kinds(result):
    return [event["kind"] for event in result.public["trajectory"]]


def test_a_rejected_write_never_runs_and_the_turn_continues_after_the_repair(play):
    result = play([CONTACT, SEND, "STOP"], ["escalate", "pass"], [REVISE], [LOOKUP, FIXED])
    assert kinds(result) == ["route", "expert", "route", "expert", "screen", "review", "proposal", "screen",
                             "proposal", "route"]
    assert result.executed == [("search_contacts", {"name": "Ann"}), (SEND_TOOL, LATE)]
    assert result.public["termination_reason"] == "policy_stop"
    assert result.emitted == ["Sent: I am late"]
    summary = result.summary
    assert (summary["gen_calls"], summary["repair_turns"], summary["review_turns"]) == (4, 1, 1)
    assert (summary["writes_proposed"], summary["writes_approved"], summary["repeated_proposals"]) == (2, 1, 0)
    usage = result.public["usage"]
    parts = ("router", "screener", "reviewer", "expert", "repair")
    assert usage["input_tokens"] == sum(usage[f"{part}_input_tokens"] for part in parts)
    assert usage["repair_input_tokens"] == 100  # only the request that carried the feedback


def test_reads_and_reports_are_not_reviewed(play):
    result = play([CONTACT, "STOP"], [], [], [LOOKUP], stop_guard=False)
    assert kinds(result) == ["route", "expert", "route"]


def test_writes_of_other_roles_are_refused_by_the_harness_without_review(play):
    result = play([CONTACT, "STOP"], [], [], [[call(SEND_TOOL, LATE), *output("progress")]], stop_guard=False)
    assert result.summary["writes_proposed"] == 0


def test_a_group_with_a_write_is_held_as_a_whole(play):
    group = {"text": "", "tool_calls": [
        {"id": "a", "name": "search_contacts", "arguments": {"name": "Ann"}},
        {"id": "b", "name": SEND_TOOL, "arguments": EARLY}]}
    result = play([SEND, "STOP"], ["escalate"], [REVISE], [[group, *output("needs_input", "Late or early?")]],
                  stop_guard=False)
    assert result.executed == []
    assert len(result.screener.calls[0][0]["unexecuted_proposal"]["calls"]) == 2


def test_router_sees_proposed_writes_and_the_shared_budget(play):
    result = play([CONTACT, SEND, "STOP"], ["escalate", "pass"], [REVISE], [LOOKUP, FIXED])
    first, second, last = result.router.calls
    assert "STOP" not in first[1] and "STOP" not in first[0]["allowed_actions"] + list(first[0]["agent_profiles"])
    assert first[0]["expert_outputs"] == []
    assert second[1][-1] == "STOP"
    assert second[0]["expert_outputs"][0]["output"]["tool_calls"][0]["result"] == "+1555"
    held = last[0]["expert_outputs"][1]["proposed_writes"]
    assert [item["outcome"] for item in held] == ["returned", "approved"]
    assert held[0]["review"] == {"verdict": "revise", "feedback": "The message must say late"}
    assert last[0]["budget"]["executor_steps_remaining"] == 12 - 4


def test_screener_and_reviewer_get_the_same_input_without_scoring_data(play):
    result = play([CONTACT, SEND, "STOP"], ["escalate", "pass"], [REVISE], [LOOKUP, FIXED])
    reviewed = json.loads(result.reviewer.calls[0][1]["content"])
    assert reviewed == result.screener.calls[0][0]
    assert reviewed["unexecuted_proposal"] == {"expert": SEND, "calls": [{"tool": SEND_TOOL, "arguments": EARLY}]}
    assert reviewed["turn_so_far"]["tool_calls"] == []
    assert [item["expert"] for item in reviewed["previous_outputs"]] == [CONTACT]
    assert set(reviewed["expert_responsibilities"]) == set(reviewed["available_tools_by_role"]) == set(ROUTED_ROLES)
    assert all(reviewed["expert_responsibilities"].values())
    seen = json.dumps([result.screener.calls, result.reviewer.calls, result.router.calls])
    assert "secret_scenario_name" not in seen and "HIDDEN_CATEGORY" not in seen


def test_feedback_is_one_private_message_at_the_end_of_one_request(play):
    result = play([CONTACT, SEND, "STOP"], ["escalate", "pass"], [REVISE], [LOOKUP, FIXED])
    proposing, repairing, reporting = result.expert.calls[2:5]
    assert len(repairing) == len(proposing) + 1
    assert repairing[0]["content"].startswith(proposing[0]["content"])
    note = repairing[-1]
    assert note["role"] == "user" and "The message must say late" in note["content"]
    assert "unmet prerequisite" in note["content"] and "I am early" in note["content"]
    assert "I am early" not in json.dumps(repairing[:-1])
    assert "PRIVATE REVISION" not in json.dumps([proposing, reporting])
    assert reporting[0] == proposing[0]


def test_third_rejection_withdraws_the_write_and_the_same_author_gets_the_feedback_again(play):
    stubborn = [call(SEND_TOOL, EARLY)] * 3
    result = play([SEND, SEND, "STOP"], ["escalate"] * 3 + ["pass"], [REVISE] * 3,
                  [[*stubborn, *output("progress")], [call(SEND_TOOL, LATE), *output("complete", "Sent", ["tool-1"])]])
    assert result.executed == [(SEND_TOOL, LATE)]
    assert result.summary["writes_withdrawn"] == 1 and result.summary["repeated_proposals"] == 2
    report, next_turn = result.expert.calls[3], result.expert.calls[4]
    assert "withdrawn" in report[-1]["content"]
    assert "unmet prerequisite" in next_turn[-1]["content"]
    experts = [event for event in result.public["trajectory"] if event["kind"] == "expert"]
    assert [event.get("repeated_feedback", False) for event in experts] == [False, True]


def test_another_author_does_not_get_the_withdrawn_feedback(play):
    result = play([SEND, CONTACT, "STOP"], ["escalate"] * 3, [REVISE] * 3,
                  [[*[call(SEND_TOOL, EARLY)] * 3, *output("progress")], LOOKUP], stop_guard=False)
    assert "PRIVATE REVISION" not in json.dumps(result.expert.calls[4:])


def test_stop_guard_can_be_disabled(play):
    result = play([CONTACT, "STOP"], [], [], [LOOKUP], stop_guard=False)
    assert result.public["termination_reason"] == "policy_stop"
    assert result.public["finalization"]["response_emitted"] is False


def test_review_consumes_budget_and_an_unresolved_write_never_runs(play):
    result = play([CONTACT, SEND], ["escalate"], [REVISE],
                  [LOOKUP, [call(SEND_TOOL, EARLY), *output("progress")]], budget=3)
    assert result.public["termination_reason"] == "budget_exhausted"
    assert result.summary["gen_calls"] == 3
    assert result.summary["events"][-1] == ["withdraw", "budget", 2]
    assert (SEND_TOOL, EARLY) not in result.executed and result.emitted == []


def test_unparsable_review_is_retried_then_reported(play, config):
    write = [call(SEND_TOOL, LATE), *output("complete", "Sent", ["tool-1"])]
    recovered = play([SEND, "STOP"], ["escalate"], ["not json", ACCEPT], [write])
    assert (recovered.summary["accepts"], recovered.summary["gen_calls"]) == (1, 2)
    config["retry"]["max_episode_retries"] = 0
    failed = play([SEND], ["escalate"], ["not json", "{}"], [write])
    assert failed.public["termination_reason"] == "review_error"
    assert failed.summary["accepts"] == 0 and failed.executed == []
    assert failed.public["usage"]["expert_input_tokens"] == 100


@pytest.mark.parametrize("text", ['{"verdict":"revise","feedback":" "}', '{"verdict":"ok"}', "[]"])
def test_parse_review_rejects_malformed_verdicts(text):
    with pytest.raises(ValueError):
        parse_review(text)
