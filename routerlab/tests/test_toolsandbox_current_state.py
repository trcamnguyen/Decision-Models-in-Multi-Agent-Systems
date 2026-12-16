from __future__ import annotations

import json
from collections import deque
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace

import pytest

from routerlab.toolsandbox.config import load_config

from routerlab.toolsandbox.contracts import EpisodeState
from routerlab.toolsandbox.current_state import (
    CURRENT_STATE_CONTRACT, OUTCOME_STATE_CONTRACT, TOOL_RESPONSE_CONTRACT, shared_state,
)
from routerlab.toolsandbox.prompts import (
    CONTRACT, OUTCOME_ARTIFACT_ONLY_INSTRUCTIONS, executor_prompt, routing_prompt,
)
from routerlab.toolsandbox.official import OfficialEnvironment, load_named_scenarios
from routerlab.toolsandbox.operations import _observed_coordinates, _reminder_issue, clock_view
from routerlab.toolsandbox.routing_review import PROGRESS, TERMINAL, routing_review_view
from routerlab.toolsandbox.workflow import _emit_final_response, run_episode


WORLD = "world_information_retriever"
DEVICE = "device_state_recovery_specialist"
TRANSACTION = "transactional_action_executor"


def test_terminal_review_quotes_only_the_pending_replies_cited_observations():
    state = EpisodeState(task_id="example", categories=())
    state.tool_events = [
        {"event_id": "tool-1", "tool": "get_wifi_status", "result": "True"},
        {"event_id": "tool-2", "tool": "get_cellular_service_status", "result": "False"},
    ]
    payload = {"handoff": {"pending_reply": {"evidence_event_ids": ["tool-1"]}}}
    assert routing_review_view(TERMINAL, state, payload) == {
        "cited_observations": [
            {"event_id": "tool-1", "tool": "get_wifi_status", "arguments": {}, "result": "True", "error": None}
        ],
    }
    assert routing_review_view(TERMINAL, state, {"handoff": {"pending_reply": None}}) is None


def test_progress_review_exposes_repair_only_when_the_observed_value_matches():
    state = EpisodeState(task_id="example", categories=())
    state.tool_events = [
        {"event_id": "tool-1", "tool": "search_lat_lon", "error": "ConnectionError: Wifi is not enabled"},
        {"event_id": "tool-2", "tool": "set_wifi_status", "arguments": {"on": True}, "result": "None", "mutation": True},
    ]
    payload = {"current_state": shared_state(state)}
    assert routing_review_view(PROGRESS, state, payload)["restored_conditions"] == [
        {
            "blocked_tool": "search_lat_lon", "condition": "wifi", "current_value": True,
            "failed_event_id": "tool-1", "latest_observation_event_id": "tool-2",
        }
    ]
    state.tool_events.append({
        "event_id": "tool-3", "tool": "set_wifi_status", "arguments": {"on": False}, "result": "None", "mutation": True,
    })
    assert routing_review_view(PROGRESS, state, {"current_state": shared_state(state)})["restored_conditions"] == []
CLARIFY = "clarification_specialist"
WIFI_ERROR = "ConnectionError: Wifi is not enabled"
CELLULAR_ERROR = "ConnectionError: Cellular service is not enabled"
WEATHER = "search_weather_around_lat_lon"
SEND = "send_message_with_phone_number"


def call(tool, **arguments):
    return {"name": tool, "arguments": arguments}


def report(status="useful", message=None, observation=None):
    return {
        "status": status, "message_to_user": message,
        "observations": [observation] if observation else [],
    }


def event(tool, arguments=None, *, result=None, error=None, mutation=False):
    return {"tool": tool, "arguments": arguments or {}, "result": result, "error": error, "mutation": mutation}


@pytest.fixture
def run_script(monkeypatch):
    def run(actions, outputs, tool_events=(), *, user_reply=None, routing_streaks=False, max_tools=12,
            state_contract=CURRENT_STATE_CONTRACT, method="e3", exact_tools=False, tools_by_role=None,
            evidence_handoff=False, direct_clarification=False, fill_read_reply=False,
            operation_handoff=False, observe_tool_repeats=False, single_agent_dispatch_cap=False):
        pending_actions, pending_outputs, pending_events = map(deque, (actions, outputs, tool_events))
        executor_inputs, router_inputs, messages = [], [], [{"role": "user", "content": "original request"}]

        class Environment:
            categories = ()

            def __init__(self, *_):
                pass

            def dialogue(self):
                return list(messages)

            def validate_registry(self):
                return {"ok": True}

            def available_capabilities_by_role(self):
                return {DEVICE: ["device_state_write"], WORLD: ["external_information"],
                        TRANSACTION: ["transaction_mutation"], CLARIFY: ["user_clarification"]}

            def tool_schemas(self, role):
                if tools_by_role is not None:
                    return [{"name": name} for name in tools_by_role.get(role, ())]
                return [{"name": role}] if role != CLARIFY else []

            def available_tools_by_role(self, *, single_agent=False):
                roles = ("single_agent",) if single_agent else (WORLD, DEVICE, TRANSACTION, CLARIFY)
                return {role: [schema["name"] for schema in self.tool_schemas(role)] for role in roles}

            def available_tools(self, role):
                return {schema["name"]: SimpleNamespace(__name__=schema["name"])
                        for schema in self.tool_schemas(role)}

            def execute_tool_calls(self, role, calls, *, start_index):
                logged = []
                for index, item in enumerate(calls, start_index + 1):
                    result = {**pending_events.popleft(), "event_id": f"tool-{index}"}
                    assert (item["name"], item["arguments"]) == (result["tool"], result["arguments"])
                    logged.append(result)
                return logged

            def add_agent_message(self, text):
                messages.append({"role": "assistant", "content": text})

            def simulate_user(self, *_):
                assert user_reply is not None
                messages.append({"role": "user", "content": user_reply})
                return {"usage": {}, "text": user_reply}

            def evaluate(self):
                return self

            def as_dict(self):
                return {}

        class Client:
            def call(self, request, **kwargs):
                executor_inputs.append(json.loads(request[1]["content"]))
                output = pending_outputs.popleft()
                if "name" in output:
                    assert kwargs["tools"]
                    tool_call = {**output, "id": f"call-{len(executor_inputs)}"}
                    return {"tool_calls": [tool_call], "text": "", "usage": {},
                            "assistant_message": {"role": "assistant", "tool_calls": [tool_call]}}
                return {"tool_calls": [], "text": json.dumps(output), "usage": {}}

        class Policy:
            state = None

            def select(self, payload, state, deadline):
                self.state = state
                router_inputs.append(payload)
                return {"action": pending_actions.popleft(), "valid": True, "usage": {}}

        monkeypatch.setattr("routerlab.toolsandbox.workflow.OfficialEnvironment", Environment)
        config = {
            "workflow": {"method": method, "state_contract": state_contract,
                         **({"router_state": "evidence_only"} if method == "e3" else {}),
                         "routing_streaks": routing_streaks, "exact_tools": exact_tools,
                         "evidence_handoff": evidence_handoff, "direct_clarification": direct_clarification,
                         "fill_read_reply": fill_read_reply, "operation_handoff": operation_handoff,
                         "observe_tool_repeats": observe_tool_repeats,
                         "single_agent_dispatch_cap": single_agent_dispatch_cap},
            "budget": {"max_executor_steps": 12, "max_tool_calls": max_tools,
                       "max_tool_calls_per_dispatch": 7, "wall_time_seconds": 60},
            "expert_pool": {role: "expert" for role in (WORLD, DEVICE, TRANSACTION, CLARIFY, "single_agent")},
            "user_simulator_model": "expert",
            "output_caps": {"executor": 512},
            "requests": {"executor_timeout_seconds": 10},
        }
        policy = Policy()
        public, _ = run_episode({"task_id": "task"}, {}, config, {"expert": Client()}, policy)
        assert public["termination_reason"] == "policy_stop", public["trajectory"][-1].get("executor_error")
        assert not any((pending_actions, pending_outputs, pending_events))
        return public, executor_inputs, router_inputs, messages, policy.state, Environment()
    return run


@pytest.mark.parametrize("observe_tool_repeats", [False, True])
def test_operation_handoff_resumes_the_blocked_write_and_rejects_early_stop(run_script, observe_tool_repeats):
    setter = "set_cellular_service_status"
    arguments = {"phone_number": "+15555550100", "content": "Hi"}
    public, executor, router, _, _, _ = run_script(
        ["STOP", TRANSACTION, DEVICE, TRANSACTION, "STOP"],
        [call(SEND, **arguments), report("recoverable_blocker"),
         call(setter, on=True), report("progress"),
         call(SEND, **arguments), report("complete") | {"evidence_event_ids": ["tool-3"]}],
        [event(SEND, arguments, error=CELLULAR_ERROR, mutation=True),
         event(setter, {"on": True}, result="None", mutation=True),
         event(SEND, arguments, result="message-id", mutation=True)],
        state_contract=OUTCOME_STATE_CONTRACT, operation_handoff=True, observe_tool_repeats=observe_tool_repeats,
        tools_by_role={TRANSACTION: [SEND], DEVICE: [setter]},
    )
    assert public["trajectory"][0]["stop_rejected"] == "open"
    assert router[1]["rejected_stop"] == "open"
    assert {"task_id"}.isdisjoint(router[0]) and {"task_id"}.isdisjoint(executor[0])
    assert router[2]["next_operation"]["prerequisite_satisfied"] is False
    assert router[3]["next_operation"]["prerequisite_satisfied"] is True
    assert router[3]["next_operation"]["arguments"] == arguments
    assert public["trajectory"][2]["executor"]["dispatch_boundary"] == "original_operation_can_resume"
    assert router[-1]["completion"] == "action_completed"
    assert router[-1]["next_operation"] is None


def test_single_agent_duplicate_write_is_logged_without_reexecution(run_script):
    arguments = {"phone_number": "+15555550100", "content": "Hi"}
    public, _, _, messages, _, _ = run_script(
        [],
        [call(SEND, **arguments), call(SEND, **arguments),
         report("complete", "Sent.") | {"evidence_event_ids": ["tool-1"]}],
        [event(SEND, arguments, result="message-id", mutation=True)],
        state_contract=OUTCOME_STATE_CONTRACT, operation_handoff=True, method="e1",
        tools_by_role={"single_agent": [SEND]},
    )
    dispatched = public["trajectory"][0]["executor"]
    actual, duplicate = dispatched["tool_calls"]
    assert dispatched["dispatch_boundary"] == "already_completed_write"
    assert not duplicate["mutation"] and duplicate["cached_from"] == actual["event_id"]
    assert public["tool_calls"] == 2 and public["diagnostics"]["reused_writes"] == 1
    assert messages[-1]["content"] == "Sent."


@pytest.mark.parametrize("method,role", [("e1", "single_agent"), ("e3", TRANSACTION)])
def test_observe_repeats_keeps_dispatch_open_and_reuses_write(run_script, method, role):
    arguments = {"phone_number": "+15555550100", "content": "Hi"}
    read_tool = "get_cellular_service_status"
    public, executor, _, messages, _, _ = run_script(
        [role, "STOP"] if method == "e3" else [],
        [call(SEND, **arguments), call(SEND, **arguments), call(read_tool), call(read_tool),
         report("complete", "Sent.") | {"evidence_event_ids": ["tool-1"]}],
        [event(SEND, arguments, result="message-id", mutation=True),
         event(read_tool, result=True), event(read_tool, result=True)],
        state_contract=OUTCOME_STATE_CONTRACT, operation_handoff=True, observe_tool_repeats=True,
        method=method, tools_by_role={role: [SEND, read_tool]},
    )
    dispatched = public["trajectory"][0]["executor"]
    assert "dispatch_boundary" not in dispatched
    assert all("observed_tool_repeats" not in payload for payload in executor)
    assert dispatched["observed_tool_repeats"] == [
        {"event_id": "tool-2", "reason": "already_completed_write"},
        {"event_id": "tool-4", "reason": "same_tool_result_repeated"},
    ]
    assert dispatched["tool_calls"][1]["cached_from"] == "tool-1"
    assert public["tool_calls"] == 4 and public["observe_tool_repeats"]
    assert messages[-1]["content"] == "Sent."


def test_capped_single_agent_resumes_with_its_tool_history(run_script):
    tool = "get_cellular_service_status"
    outputs = [call(tool) for _ in range(7)] + [
        report("progress"), call(tool), report("complete", "Cellular is on.") | {"evidence_event_ids": ["tool-8"]},
    ]
    public, executor, _, messages, _, _ = run_script(
        [], outputs, [event(tool, result=True) for _ in range(8)], method="e1", max_tools=16,
        state_contract=OUTCOME_STATE_CONTRACT, operation_handoff=True, observe_tool_repeats=True,
        single_agent_dispatch_cap=True, tools_by_role={"single_agent": [tool]},
    )
    assert [step["action"] for step in public["trajectory"]] == ["single_agent", "single_agent", "STOP"]
    first, second = [step["executor"] for step in public["trajectory"][:2]]
    assert [len(first["tool_calls"]), len(second["tool_calls"])] == [7, 1]
    assert public["single_agent_dispatch_cap"] == 7 and public["tool_calls"] == 8
    history = [json.loads(m["content"])["event_id"] for m in second["request_messages"] if m["role"] == "tool"]
    assert history == [f"tool-{i}" for i in range(1, 9)]
    assert executor[8]["budget"]["tool_calls_remaining"] == 9
    assert messages[-1]["content"] == "Cellular is on."


def test_calendar_window_and_reminder_validation_use_the_observed_local_clock():
    state = EpisodeState("task", (), dialogue=[{"role": "user", "content": "Tomorrow at 5 PM."}])
    assert clock_view(state) is None
    now = datetime(2026, 12, 16, 8, 0).timestamp()
    state.tool_events = [{"event_id": "tool-1", "tool": "get_current_timestamp", "result": str(now)}]

    view = clock_view(state)
    assert view["event_id"] == "tool-1"
    assert view["tomorrow_local"] == "2026-12-17"
    assert view["yesterday_local"]["start_timestamp"] == datetime(2026, 12, 15).timestamp()
    assert view["yesterday_local"]["end_exclusive_timestamp"] == datetime(2026, 12, 16).timestamp()
    assert _reminder_issue(state, "add_reminder", {"content": "Reminder at 3/22/2024 5PM"})
    assert _reminder_issue(state, "modify_reminder", {"reminder_timestamp": datetime(2026, 12, 18, 17).timestamp()})
    assert _reminder_issue(state, "add_reminder", {
        "content": "Buy coffee at 5PM", "reminder_timestamp": datetime(2026, 12, 17, 17).timestamp(),
    }) is None


def test_reverse_geocoding_coordinates_need_a_matching_source():
    state = EpisodeState("task", (), dialogue=[{"role": "user", "content": "Where am I?"}])
    args = {"latitude": 37.3346, "longitude": -122.0091}
    assert not _observed_coordinates(state, args)
    state.tool_events = [{
        "tool": "get_current_location", "result": "{'latitude': 37.334606, 'longitude': -122.009102}",
    }]

    assert _observed_coordinates(state, args)
    assert not _observed_coordinates(state, {"latitude": 0, "longitude": 0})


def test_empty_reply_can_be_filled_without_a_second_dispatch(run_script):
    reply = "Apple's ticker is AAPL."
    public, executor, router, messages, state, _ = run_script(
        [WORLD, "STOP"],
        [call("search_stock", query="Apple"),
         report("complete") | {"evidence_event_ids": ["tool-1"]}, {"message_to_user": reply}],
        [event("search_stock", {"query": "Apple"}, result="{'symbol': 'AAPL'}")],
        state_contract=OUTCOME_STATE_CONTRACT, evidence_handoff=True, fill_read_reply=True,
    )
    assert public["executor_steps"] == state.tool_calls == 1
    assert executor[-1]["cited_observations"][0]["event_id"] == "tool-1"
    assert router[-1]["handoff"]["pending_reply"]["text"] == reply
    assert messages[-1]["content"] == reply
    assert public["trajectory"][0]["executor"]["reply_fill"]["outcome"] == "filled"


def test_declined_reply_fill_does_not_retry_or_override_stop(run_script):
    public, _, router, _, state, _ = run_script(
        [WORLD, WORLD, "STOP"],
        [call("search_stock", query="Apple"),
         report("complete") | {"evidence_event_ids": ["tool-1"]}, {"message_to_user": None},
         report("complete") | {"evidence_event_ids": ["tool-1"]}],
        [event("search_stock", {"query": "Apple"}, result="{'symbol': 'AAPL'}")],
        state_contract=OUTCOME_STATE_CONTRACT, evidence_handoff=True, fill_read_reply=True,
    )
    assert state.tool_calls == 1
    assert router[-1]["handoff"]["pending_reply"] is None
    assert public["finalization"]["response_emitted"] is False
    assert "reply_fill" not in public["trajectory"][1]["executor"]


def test_empty_tool_observation_does_not_trigger_reply_fill(run_script):
    public, _, _, _, _, _ = run_script(
        [WORLD, "STOP"],
        [call("search_stock", query="Apple"), report("complete") | {"evidence_event_ids": ["tool-1"]}],
        [event("search_stock", {"query": "Apple"}, result="[]")],
        state_contract=OUTCOME_STATE_CONTRACT, evidence_handoff=True, fill_read_reply=True,
    )
    assert "reply_fill" not in public["trajectory"][0]["executor"]


def test_exact_inventory_ablation_keeps_v1_completion(run_script):
    public, executor, router, *_ = run_script(
        [WORLD, "STOP"], [report("complete", "The answer is 20 °C.")], exact_tools=True,
    )
    assert routing_prompt(CURRENT_STATE_CONTRACT)[0] == CONTRACT
    assert router[0]["available_tools_by_role"] == executor[0]["available_tools_by_role"]
    assert router[0]["coordination"] == {"final_response_ready": False}
    assert router[1]["coordination"] == {"final_response_ready": True}
    assert "coordination" not in executor[0]
    assert public["finalization"]["response_emitted"]


def test_v3_local_blocker_is_not_admitted_as_terminal(run_script):
    public, executor, router, messages, *_ = run_script(
        [DEVICE, WORLD, "STOP"],
        [report("infeasible", "My role has no weather tool.") | {
             "blocked_tool": WEATHER, "unresolved_requirements": ["Call another specialist."],
         },
         call(WEATHER),
         report("complete", "It is 20 °C.") | {
             "evidence_event_ids": ["tool-1", "tool-99"],
         }],
        [event(WEATHER, result="20")], state_contract=OUTCOME_STATE_CONTRACT,
        tools_by_role={WORLD: [WEATHER]},
    )
    assert router[1]["coordination"]["last_outcome"]["kind"] == "recoverable_blocker"
    assert router[1]["coordination"]["last_outcome"]["check"] == "reported_missing_tool_is_available"
    assert router[1]["coordination"]["reply_pending"] is None
    candidate = router[-1]["coordination"]["reply_pending"]
    assert candidate == {"kind": "task_result", "role": WORLD, "evidence_event_ids": ["tool-1"]}
    assert "My role has no weather tool." not in json.dumps([executor, router])
    assert "Call another specialist." not in json.dumps([executor, router])
    assert public["finalization"]["response_emitted"]
    assert messages[-1]["content"] == "It is 20 °C."


def test_v3_router_can_stop_after_step_only_report(run_script):
    public, _, router, messages, *_ = run_script(
        [DEVICE, "STOP"], [report("progress", "My part is done.")],
        state_contract=OUTCOME_STATE_CONTRACT,
    )
    assert router[-1]["coordination"]["last_outcome"]["kind"] == "step_only"
    assert router[-1]["coordination"]["reply_pending"] is None
    assert messages == [{"role": "user", "content": "original request"}]
    assert public["finalization"] == {"response_emitted": False, "reason": "no_candidate_response"}


def test_v3_tracks_clarification_delivery_and_system_blocker(run_script):
    public, _, router, _, *_ = run_script(
        [WORLD, CLARIFY, WORLD, "STOP"],
        [report("needs_input", "Which city?"), report("needs_input", "Which city?"),
         report("infeasible", "The system has no weather tool.") | {"blocked_tool": WEATHER}],
        user_reply="Paris", state_contract=OUTCOME_STATE_CONTRACT,
    )
    assert not router[1]["coordination"]["last_outcome"]["question_delivered"]
    assert router[2]["coordination"]["last_outcome"]["question_delivered"]
    assert router[-1]["coordination"]["reply_pending"]["kind"] == "system_blocker"
    assert public["finalization"]["response_emitted"]


def test_v3_unsupported_system_blocker_has_no_reply(run_script):
    public, _, router, _, *_ = run_script(
        [WORLD, "STOP"], [report("infeasible", "Nothing can be done.")],
        state_contract=OUTCOME_STATE_CONTRACT,
    )
    assert "task_outcome" not in executor_prompt(WORLD, use_outcomes=True)
    assert '"status"' in executor_prompt(WORLD, use_outcomes=True)
    assert router[-1]["coordination"]["last_outcome"]["check"] == "system_blocker_has_no_evidence"
    assert router[-1]["coordination"]["reply_pending"] is None
    assert not public["finalization"]["response_emitted"]


def test_v3_clarification_cannot_publish_a_terminal_outcome(run_script):
    public, _, router, _, *_ = run_script(
        [CLARIFY, "STOP"], [report("complete", "The temperature is 18 °C.")],
        state_contract=OUTCOME_STATE_CONTRACT,
    )
    assert router[-1]["coordination"]["last_outcome"]["kind"] == "step_only"
    assert router[-1]["coordination"]["last_outcome"]["check"] == "clarification_role_cannot_finalize"
    assert router[-1]["coordination"]["reply_pending"] is None
    assert not public["finalization"]["response_emitted"]


@pytest.mark.parametrize("available", [False, True])
def test_evidence_handoff_delivers_only_a_scenario_wide_clarifier_blocker(run_script, available):
    message = "This scenario cannot read your current location."
    tool = "get_current_location"
    public, _, router, messages, *_ = run_script(
        [CLARIFY, "STOP"],
        [report("infeasible", message) | {"blocked_tool": tool}],
        state_contract=OUTCOME_STATE_CONTRACT, evidence_handoff=True,
        tools_by_role={WORLD: [tool] if available else []},
    )
    assert public["finalization"]["response_emitted"] is not available
    if available:
        assert router[-1]["handoff"]["pending_reply"] is None
    else:
        assert router[-1]["handoff"]["pending_reply"] == {
            "role": CLARIFY, "text": message, "evidence_event_ids": [],
        }
        assert messages[-1]["content"] == message


def test_evidence_handoff_shares_reply_with_next_role_without_forcing_stop(run_script):
    message = "The temperature is 18 °C."
    public, executor, router, *_ = run_script(
        [WORLD, TRANSACTION, "STOP"],
        [call(WEATHER), report("complete", message) | {"evidence_event_ids": ["tool-1"]}, report("progress")],
        [event(WEATHER, result=18)],
        state_contract=OUTCOME_STATE_CONTRACT, evidence_handoff=True,
    )
    handoff = {
        "recent_attempts": [{"event_id": "tool-1", "role": WORLD, "tool": WEATHER, "failed": False}],
        "pending_reply": {"role": WORLD, "text": message, "evidence_event_ids": ["tool-1"]},
    }
    assert router[1]["handoff"] == executor[-1]["handoff"] == handoff
    assert [step["action"] for step in public["trajectory"]] == [WORLD, TRANSACTION, "STOP"]


def test_direct_clarification_reaches_the_router_as_a_user_turn(run_script):
    public, _, router, messages, *_ = run_script(
        [TRANSACTION, "STOP"],
        [report("needs_input", "When should I remind you?")],
        user_reply="Tomorrow at 5 PM.", state_contract=OUTCOME_STATE_CONTRACT,
        evidence_handoff=True, direct_clarification=True,
    )
    assert public["diagnostics"]["clarification_messages_sent"] == 1
    assert router[-1]["coordination"]["last_outcome"]["question_delivered"] is True
    assert router[-1]["user_dialogue"][-1] == messages[-1] == {"role": "user", "content": "Tomorrow at 5 PM."}
    assert not public["finalization"]["response_emitted"]


def test_v3_failed_tool_event_cannot_support_completion(run_script):
    public, _, router, _, *_ = run_script(
        [WORLD, "STOP"],
        [call(WEATHER), report("complete", "The temperature is 18 °C.") | {"evidence_event_ids": ["tool-1"]}],
        [event(WEATHER, error=WIFI_ERROR)], state_contract=OUTCOME_STATE_CONTRACT,
    )
    assert router[-1]["coordination"]["last_outcome"]["check"] == "task_result_has_no_successful_evidence"
    assert router[-1]["coordination"]["reply_pending"] is None
    assert not public["finalization"]["response_emitted"]


def test_v3_verified_missing_tool_reply_survives_read_only_dispatch(run_script):
    message = "This system has no contact removal tool."
    public, executor, router, messages, *_ = run_script(
        [TRANSACTION, TRANSACTION, "STOP"],
        [report("infeasible", message) | {"blocked_tool": "remove_contact"},
         call("search_contacts", name="Ada"), report("progress")],
        [event("search_contacts", {"name": "Ada"}, result="Ada")],
        state_contract=OUTCOME_STATE_CONTRACT, tools_by_role={TRANSACTION: ["search_contacts"]},
    )
    pending = router[1]["coordination"]["reply_pending"]
    assert pending["check"] == "reported_tool_absent_from_scenario"
    assert router[-1]["coordination"]["last_outcome"]["kind"] == "step_only"
    assert executor[-1]["coordination"]["reply_pending"] == pending
    assert router[-1]["coordination"]["reply_pending"] == pending
    assert public["finalization"]["response_emitted"]
    assert messages[-1]["content"] == message
    assert "unresolved_requirements" not in OUTCOME_ARTIFACT_ONLY_INSTRUCTIONS


def test_v3_missing_tool_reply_expires_when_the_user_changes_the_request(run_script):
    public, _, router, messages, *_ = run_script(
        [WORLD, CLARIFY, "STOP"],
        [report("infeasible", "The system has no weather tool.") | {"blocked_tool": WEATHER},
         report("needs_input", "Would you like something else?")],
        user_reply="Tell me the date instead.", state_contract=OUTCOME_STATE_CONTRACT,
    )
    assert router[1]["coordination"]["reply_pending"]["check"] == "reported_tool_absent_from_scenario"
    assert router[-1]["coordination"]["reply_pending"] is None
    assert messages[-1]["content"] == "Tell me the date instead."
    assert not public["finalization"]["response_emitted"]


def test_v3_transaction_count_is_visible_in_the_same_dispatch_and_to_router(run_script):
    arguments = {"name": "Ada", "phone_number": "+123"}
    transaction = event("add_contact", arguments, result="new contact", mutation=True)
    _, executor, router, *_ = run_script(
        [TRANSACTION, "STOP"],
        [call("add_contact", **arguments), call("add_contact", **arguments),
         report("complete") | {"evidence_event_ids": ["tool-1", "tool-2"]}],
        [transaction, transaction], state_contract=OUTCOME_STATE_CONTRACT,
    )
    for payload in (executor[-1], router[-1]):
        assert [item["event_id"] for item in payload["current_state"]["transactions"]] == ["tool-2", "tool-1"]


def test_v3_repeated_question_with_same_user_reply_is_not_progress(run_script):
    _, _, router, _, state, _ = run_script(
        [CLARIFY, CLARIFY, "STOP"],
        [report("needs_input", "Which city?"), report("needs_input", "  Which city? ")],
        user_reply="I do not know.", routing_streaks=True, state_contract=OUTCOME_STATE_CONTRACT,
    )
    assert router[1]["coordination"]["last_outcome"]["question_repeated"] is False
    assert router[-1]["coordination"]["last_outcome"]["question_repeated"] is True
    assert router[-1]["coordination"]["no_progress_streak"] == 1
    assert [dispatch["progress"] for dispatch in state.step_evidence] == ["state_changed", "no_state_change"]


def test_v2_single_agent_gets_its_own_inventory_and_keeps_automatic_stop(run_script):
    public, executor, router, messages, _, _ = run_script(
        [], [report("infeasible", "There is no delete tool.")],
        state_contract=TOOL_RESPONSE_CONTRACT, method="e1",
    )
    assert [entry["action"] for entry in public["trajectory"]] == ["single_agent", "STOP"]
    assert executor[0]["available_tools_by_role"] == {"single_agent": ["single_agent"]}
    assert executor[0]["budget"]["tool_calls_this_dispatch"] == 12
    assert public["trajectory"][-1]["router_state"]["coordination"]["response_status"] == "blocker_ready"
    assert not router
    assert messages[-1]["content"] == "There is no delete tool."


def test_v2_shares_actual_tools_and_separates_response_states(run_script):
    public, executor, router, messages, _, _ = run_script(
        [WORLD, CLARIFY, DEVICE, WORLD, "STOP"],
        [report("needs_input", "What city?"), report("needs_input", "Which city do you mean?"),
         report("infeasible", "The tool is unavailable."), report("complete", "The answer is 20 °C.")],
        user_reply="Paris", state_contract=TOOL_RESPONSE_CONTRACT,
    )
    assert [payload["coordination"]["response_status"] for payload in router] == [
        "none", "clarification_needed", "none", "blocker_ready", "answer_ready",
    ]
    assert [payload["coordination"] for payload in executor] == [payload["coordination"] for payload in router[:-1]]
    assert all(payload["available_tools_by_role"] == router[0]["available_tools_by_role"]
               for payload in [*executor, *router])
    assert router[0]["available_tools_by_role"][CLARIFY] == []
    assert "final_response_ready" not in router[-1]["coordination"]
    assert "available_capabilities_by_role" not in router[-1]
    assert "What city?" not in json.dumps([executor, router])
    assert "The tool is unavailable." not in json.dumps([executor, router])
    assert [turn["content"] for turn in messages] == [
        "original request", "Which city do you mean?", "Paris", "The answer is 20 °C.",
    ]
    assert public["finalization"]["response_emitted"]


def test_v2_sends_blocker_and_keeps_candidate_precedence(run_script):
    public, _, router, messages, _, _ = run_script(
        [TRANSACTION, WORLD, "STOP"],
        [report("infeasible", "There is no delete tool."), report("needs_input", "Which contact?")],
        state_contract=TOOL_RESPONSE_CONTRACT,
    )
    assert router[-1]["coordination"]["response_status"] == "blocker_ready"
    assert public["finalization"]["response_emitted"]
    assert messages[-1]["content"] == "There is no delete tool."


def test_v2_new_tool_evidence_invalidates_stale_response(run_script):
    public, _, router, _, _, _ = run_script(
        [WORLD, WORLD, "STOP"],
        [report("infeasible", "The temperature is unavailable."),
         call(WEATHER), report()],
        [event(WEATHER, result="20")],
        state_contract=TOOL_RESPONSE_CONTRACT,
    )
    assert [payload["coordination"]["response_status"] for payload in router] == [
        "none", "blocker_ready", "none",
    ]
    assert public["finalization"] == {"response_emitted": False, "reason": "no_candidate_response"}


def test_v2_tool_inventory_respects_scenario_and_role():
    scenarios = load_named_scenarios(42)
    allowed = OfficialEnvironment(scenarios, "remove_contact_by_phone")
    actual = allowed.available_tools_by_role()
    assert "remove_contact" in actual[TRANSACTION]
    assert "remove_contact" not in actual["outcome_verifier"]
    assert actual[CLARIFY] == []
    blocked = OfficialEnvironment(scenarios, "remove_contact_by_phone_no_remove_contact_insufficient_information")
    assert blocked.available_tools_by_role()[TRANSACTION] == ["search_contacts"]
    assert all("remove_contact" not in tools for tools in blocked.available_tools_by_role().values())
    assert [schema["function"]["name"] for schema in blocked.tool_schemas(TRANSACTION)] == ["search_contacts"]


def test_repair_updates_live_request_and_handoff(run_script):
    set_wifi = "set_wifi_status"
    _, executor, router, _, _, _ = run_script(
        [WORLD, DEVICE, WORLD, "STOP"],
        [call(WEATHER), report(), call(set_wifi, on=True), call("get_wifi_status"),
         report(observation="stale claim: Wi-Fi is off"), report()],
        [event(WEATHER, error=WIFI_ERROR), event(set_wifi, {"on": True}, mutation=True),
         event("get_wifi_status", result="True")],
    )
    before = executor[2]["current_state"]
    assert before["device"]["wifi"]["value"] is False
    assert before["active_blockers"][0]["tool"] == WEATHER
    live = executor[3]["current_state"]
    assert live["device"]["wifi"] == {"value": True, "event_id": "tool-2", "source": "successful_write"}
    assert live["active_blockers"] == []
    assert executor[3]["budget"]["tool_calls_remaining"] == 10
    assert executor[3]["budget"]["tool_calls_this_dispatch"] == 6
    next_role = executor[5]["current_state"]
    assert next_role == router[2]["current_state"]
    assert next_role["device"]["wifi"] == {"value": True, "event_id": "tool-3", "source": "tool_read"}
    assert next_role["active_blockers"] == []
    assert "stale claim" not in json.dumps([executor, router])
    assert router[2]["coordination"] == {"final_response_ready": False}


def test_routing_streaks_count_repeated_roles_and_reset_on_new_evidence(run_script):
    public, executor, router, *_ = run_script(
        [DEVICE, DEVICE, WORLD, WORLD, WORLD, "STOP"],
        [report(), report(), report(), call(WEATHER), report(), report()],
        [event(WEATHER, result="clear")],
        routing_streaks=True,
    )
    observed = [
        (payload["coordination"]["same_role_streak"], payload["coordination"]["no_progress_streak"])
        for payload in router
    ]
    assert observed == [(0, 0), (1, 1), (2, 2), (1, 3), (2, 0), (3, 1)]
    assert router[4]["last_dispatch"]["progress"] == "evidence_added"
    assert all("coordination" not in payload for payload in executor)
    assert public["routing_streaks"] is True


def test_tool16_streaks_config_preserves_the_dispatch_cap(run_script):
    configs = Path(__file__).resolve().parents[1] / "configs" / "toolsandbox"
    name = "state_dependency24_jev_cap7_evidence_only_step12"
    base = load_config(configs / f"{name}_current_state.yaml")
    config = load_config(configs / f"{name}_tool16_streaks.yaml")
    assert config == {
        **base,
        "budget": {**base["budget"], "max_tool_calls": 16},
        "workflow": {**base["workflow"], "routing_streaks": True},
    }
    tool = "get_wifi_status"
    outputs = []
    for count in (7, 7, 2):
        outputs.extend(call(tool) for _ in range(count))
        outputs.append(report())
    public, executor, router, *_ = run_script(
        [DEVICE, DEVICE, DEVICE, "STOP"],
        outputs,
        [event(tool, result="False")] * config["budget"]["max_tool_calls"],
        max_tools=config["budget"]["max_tool_calls"],
        routing_streaks=config["workflow"]["routing_streaks"],
    )
    assert [payload["budget"]["tool_calls_remaining"] for payload in router] == [16, 9, 2, 0]
    assert [executor[i]["budget"]["tool_calls_this_dispatch"] for i in (0, 8, 16)] == [7, 7, 2]
    assert public["tool_calls"] == 16


def test_device_flip_back_has_no_net_state_progress(run_script):
    set_wifi = "set_wifi_status"
    _, executor, router, _, _, _ = run_script(
        [WORLD, DEVICE, "STOP"],
        [call(WEATHER), report(), call(set_wifi, on=True), call(set_wifi, on=False), report()],
        [event(WEATHER, error=WIFI_ERROR), event(set_wifi, {"on": True}, mutation=True),
         event(set_wifi, {"on": False}, mutation=True)],
    )
    assert executor[3]["current_state"]["device"]["wifi"]["value"] is True
    assert router[-1]["current_state"]["device"]["wifi"]["value"] is False
    assert router[-1]["current_state"]["active_blockers"][0]["tool"] == WEATHER
    assert router[-1]["last_dispatch"]["progress"] == "no_state_change"


def test_success_with_other_arguments_does_not_clear_an_attempt():
    state = EpisodeState("task", (), tool_events=[
        {**event(WEATHER, {"latitude": 1}, error="ValueError: test failure"), "event_id": "tool-1"},
        {**event(WEATHER, {"latitude": 2}, result="forecast"), "event_id": "tool-2"},
    ])
    assert [item["event_id"] for item in shared_state(state)["active_blockers"]] == ["tool-1"]
    state.tool_events.append({**event(WEATHER, {"latitude": 1}, result="forecast"), "event_id": "tool-3"})
    assert shared_state(state)["active_blockers"] == []


def test_cellular_repair_keeps_send_failed_until_the_send_tool_succeeds(run_script):
    args = {"phone_number": "5550100", "content": "hello"}
    setter = "set_cellular_service_status"
    _, executor, router, messages, *_ = run_script(
        [TRANSACTION, DEVICE, TRANSACTION, "STOP"],
        [call(SEND, **args), report(), call(setter, on=True),
         report(observation="unsupported claim: message sent"), call(SEND, **args), report("complete", "Sent.")],
        [event(SEND, args, error=CELLULAR_ERROR, mutation=True),
         event(setter, {"on": True}, mutation=True), event(SEND, args, result="message-id", mutation=True)],
    )
    after_repair = executor[4]["current_state"]
    assert after_repair == router[2]["current_state"]
    assert after_repair["device"]["cellular_service"]["value"] is True
    assert after_repair["active_blockers"] == []
    assert [item["outcome"] for item in after_repair["transactions"]] == ["failed"]
    assert router[2]["coordination"]["final_response_ready"] is False
    assert [item["outcome"] for item in router[3]["current_state"]["transactions"]] == ["succeeded"]
    assert "unsupported claim" not in json.dumps([executor, router])
    assert messages[-1] == {"role": "assistant", "content": "Sent."}


def test_official_cellular_error_and_repair_feed_the_current_state():
    pytest.importorskip("tool_sandbox")
    from routerlab.toolsandbox.official import OfficialEnvironment, load_named_scenarios

    task = "send_message_with_contact_content_cellular_off"
    environment = OfficialEnvironment(load_named_scenarios(42), task)
    state = EpisodeState(task, ())

    def apply_tool(role, tool, **arguments):
        index = len(state.tool_events)
        state.tool_events.extend(environment.execute_tool_calls(
            role, [{"id": f"local_{index}", **call(tool, **arguments)}], start_index=index,
        ))
        return shared_state(state)

    args = {"phone_number": "+12025550100", "content": "Local test fixture"}
    failed = apply_tool(TRANSACTION, SEND, **args)
    assert failed["device"]["cellular_service"]["value"] is False
    assert failed["active_blockers"][0]["error"] == CELLULAR_ERROR
    repaired = apply_tool(DEVICE, "set_cellular_service_status", on=True)
    assert repaired["device"]["cellular_service"]["value"] is True
    assert repaired["active_blockers"] == []
    assert repaired["transactions"][0]["outcome"] == "failed"
    sent = apply_tool(TRANSACTION, SEND, **args)
    assert sent["transactions"][0]["outcome"] == "succeeded"


@pytest.mark.parametrize("answer_again", [False, True])
def test_clarification_invalidates_the_old_response_and_stop_uses_readiness(run_script, answer_again):
    stale, question, fresh = "Old answer to the original request", "Which city?", "New answer for Hanoi"
    actions = [WORLD, CLARIFY] + ([WORLD] if answer_again else []) + ["STOP"]
    outputs = [report("complete", stale), report("needs_input", question)] + (
        [report("complete", fresh)] if answer_again else []
    )
    public, executor, router, messages, state, environment = run_script(
        actions, outputs, user_reply="Hanoi"
    )
    assert router[1]["coordination"]["final_response_ready"] is True
    assert router[2]["coordination"]["final_response_ready"] is False
    assert router[-1]["coordination"]["final_response_ready"] is answer_again
    assert public["finalization"]["response_emitted"] is answer_again
    assert stale not in json.dumps([executor, router, messages])
    sent = [item["content"] for item in messages if item["role"] == "assistant"]
    assert sent == ([question, fresh] if answer_again else [question])
    assert _emit_final_response(state, environment, use_current_state=True)["response_emitted"] is False
    assert [item["content"] for item in messages if item["role"] == "assistant"] == sent
