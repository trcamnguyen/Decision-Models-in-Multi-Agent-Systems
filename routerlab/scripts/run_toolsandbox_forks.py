"""Replay archived ToolSandbox prefixes and compare two first actions per state."""

from __future__ import annotations

import argparse
import ast
import copy
import hashlib
import inspect
import json
import time
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from routerlab.cli import _load_environment
from routerlab.database.clients import ChatClient
from routerlab.decision_models import DecisionHTTPError
from routerlab.toolsandbox.cli import _preflight
from routerlab.toolsandbox.config import load_config
from routerlab.toolsandbox.contracts import ACTIONS, MUTATION_TOOLS, EpisodeState
from routerlab.toolsandbox.official import RAPID_API_TOOLS, OfficialEnvironment, load_named_scenarios
from routerlab.toolsandbox.policies import TypedPolicy
from routerlab.toolsandbox.workflow import _dispatch, _router_payload, _run_from_state


def canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), default=str)


def digest(value):
    return hashlib.sha256(canonical(value).encode()).hexdigest()


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def write_json(path, value):
    temp = path.with_suffix(".tmp")
    temp.write_text(json.dumps(value, indent=2, ensure_ascii=False), encoding="utf-8")
    temp.replace(path)


def read_trace(path):
    with path.open(encoding="utf-8") as stream:
        return {row.get("archive_key", row["task_id"]): row for row in map(json.loads, stream)}


class ArchivedExecutor:
    def __init__(self, record):
        self.messages = iter(message for message in record["request_messages"] if message.get("tool_calls"))
        self.failures = iter(record["artifact_failures"])
        self.record = record

    def call(self, messages, **_options):
        message = next(self.messages, None)
        if message is None:
            failure = next(self.failures, None)
            if failure is not None:
                invalid_call = failure["message"] == "Executor returned tool calls during artifact-only output"
                return {"text": failure["raw_output"], "tool_calls": [{}] if invalid_call else [], "usage": {}}
            return {"text": self.record["raw_output"], "tool_calls": [], "usage": {}}
        return {
            "tool_calls": [
                {"id": call["id"], "name": call["function"]["name"],
                 "arguments": json.loads(call["function"]["arguments"])}
                for call in message["tool_calls"]
            ],
            "assistant_message": message,
            "usage": {},
        }


class ArchivedUser:
    def __init__(self, text):
        self.text = text

    def call(self, messages, **options):
        if self.text is None:
            raise ValueError("Unexpected user turn in archived prefix")
        return {"text": self.text, "usage": {}}


class ReplayEnvironment(OfficialEnvironment):
    """Replay archived read results through the original tool trace and evaluator."""

    replay_events = None

    def __init__(self, scenarios, task_id):
        super().__init__(scenarios, task_id)
        self.archived_reads = {}
        self.archived_read_hits = 0

    @staticmethod
    def _arguments(tool, arguments):
        bound = inspect.signature(tool).bind(**arguments)
        bound.apply_defaults()
        return bound.arguments

    def _read_key(self, tool, arguments):
        try:
            bound = self._arguments(tool, arguments)
        except TypeError:
            return None
        settings = self.context.get_database(self.api["DatabaseNamespace"].SETTING).to_dicts()
        return digest((tool.__name__, bound, settings))

    def execute_tool_calls(self, role, calls, *, start_index):
        available = self.available_tools(role)
        events = []
        for offset, call in enumerate(calls):
            name = call["name"]
            index = start_index + offset
            tool = available.get(name)
            key = (
                self._read_key(tool, call["arguments"])
                if tool is not None and tool.__name__ in RAPID_API_TOOLS else None
            )
            expected = next(self.replay_events) if self.replay_events is not None else None
            if expected is None:
                recorded = self.archived_reads.get(key)
                if recorded is None:
                    event = super().execute_tool_calls(role, [call], start_index=index)[0]
                else:
                    self.archived_read_hits += 1
                    event = self._replay_tool(role, call, recorded, index)
                events.append(event)
                continue
            facing_name = expected.get("agent_facing_tool", expected["tool"])
            if facing_name != name or expected["arguments"] != call["arguments"]:
                raise ValueError(f"Archived tool call changed at {expected['event_id']}")
            event = self._replay_tool(role, call, expected, index)
            archived = {key: value for key, value in expected.items() if key != "source_role"}
            if event != archived:
                raise ValueError(f"Archived tool outcome changed at {expected['event_id']}: {event['tool']}")
            if key is not None and not event.get("error"):
                self.archived_reads[key] = event
            events.append(event)
        return events

    def _replay_tool(self, role, call, expected, index):
        tool = self.available_tools(role).get(call["name"])
        if tool is None or tool.__name__ in MUTATION_TOOLS:
            return super().execute_tool_calls(role, [call], start_index=index)[0]

        def recorded(**arguments):
            if expected.get("error"):
                error_name, separator, message = expected["error"].partition(": ")
                components = error_name.split(".")
                if not separator or not all(part.isidentifier() for part in components):
                    raise ValueError(f"Unsupported archived exception format at {expected['event_id']}")
                module = ".".join(components[:-1]) or "builtins"
                error_type = type(components[-1], (Exception,), {"__module__": module})
                raise error_type(message)
            from tool_sandbox.common.utils import add_tool_trace

            result = ast.literal_eval(expected["result"])
            add_tool_trace(tool, result, **self._arguments(tool, arguments))
            return result

        console = self.context.interactive_console.locals
        original = console[tool.__name__]
        console[tool.__name__] = recorded
        try:
            return super().execute_tool_calls(role, [call], start_index=index)[0]
        finally:
            self.context.interactive_console.locals[tool.__name__] = original


def replay_prefix(case, archived, scenarios, config):
    environment = ReplayEnvironment(scenarios, case["task_id"])
    state = EpisodeState(case["task_id"], environment.categories, dialogue=environment.dialogue())
    split = case["step"]
    if archived["trajectory"][split]["action"] != case["original"]:
        raise ValueError(f"Selected action changed for {case['id']}")
    for step in archived["trajectory"][:split]:
        if _router_payload(state, environment, config) != step["router_state"]:
            raise ValueError(f"Router state differs before archived step {step['step']} of {case['id']}")
        executor = step["executor"]
        environment.replay_events = iter(executor["tool_calls"])
        actual = _dispatch(
            step["action"], state, environment, ArchivedExecutor(executor),
            ArchivedUser(executor["user_simulator_output"]), config, time.monotonic() + 60,
        )
        if next(environment.replay_events, None) is not None or canonical(actual["artifact"]) != canonical(executor["artifact"]):
            raise ValueError(f"Archived dispatch changed at step {step['step']} of {case['id']}")
        state.trajectory.append(step)
    environment.replay_events = None
    if _router_payload(state, environment, config) != archived["trajectory"][split]["router_state"]:
        raise ValueError(f"Fork state does not match the archived router state for {case['id']}")
    return state, environment


class ForcedFirstAction:
    def __init__(self, action, policy):
        if action not in ACTIONS:
            raise ValueError(f"Unknown forced action: {action}")
        self.action = action
        self.policy = policy

    def select(self, payload, state, deadline):
        if self.action is not None:
            action, self.action = self.action, None
            return {"action": action, "valid": True, "usage": {}, "source": "counterfactual_intervention"}
        return self.policy.select(payload, state, deadline)


class PairedResponses:
    def __init__(self, path):
        self.path = path
        self.data = read_json(path) if path.exists() else {"user": {}, "rapidapi": {}}
        self.hits = {"user": 0, "rapidapi": 0}

    def once(self, kind, request, fetch, *, reusable=lambda result: True):
        key = digest(request)
        bucket = self.data[kind]
        if key in bucket:
            self.hits[kind] += 1
            return copy.deepcopy(bucket[key])
        result = fetch()
        if reusable(result):
            bucket[key] = result
            write_json(self.path, self.data)
        return result


class SharedUser:
    def __init__(self, client, responses):
        self.client = client
        self.responses = responses

    def call(self, messages, **options):
        return self.responses.once("user", messages, lambda: self._call(messages, **options))

    def _call(self, messages, **options):
        answer = self.client.call(messages, **options)
        return {"text": answer["text"], "usage": answer["usage"]}


def frozen_clock(prefix):
    observations = [
        float(event["result"])
        for step in prefix for event in step.get("executor", {}).get("tool_calls", [])
        if event["tool"] == "get_current_timestamp" and not event.get("error")
    ]
    anchor = observations[0] if observations else 1797332562.0

    class PilotDateTime(datetime):
        @classmethod
        def now(cls, tz=None):
            return cls.fromtimestamp(anchor, tz)

    from tool_sandbox.tools import utilities

    namespace = dict(vars(utilities.datetime))
    return anchor, SimpleNamespace(**(namespace | {"datetime": PilotDateTime}))


def verify_pair_state(state, environment, config):
    return digest({
        "router": _router_payload(state, environment, config),
        "world": environment.context.to_dict(serialize_console=False),
        "internal": vars(state),
    })


def clone_fork(base_state, base_environment):
    environment = copy.copy(base_environment)
    environment.scenario = copy.deepcopy(base_environment.scenario)
    environment.context = copy.deepcopy(base_environment.context)
    environment.api["set_current_context"](environment.context)
    return copy.deepcopy(base_state), environment


def rollout(case, arm, state, environment, config, responses):
    from tool_sandbox.tools import messaging, rapid_api_search_tools, reminder, utilities

    clients = {alias: ChatClient(settings, config["requests"]) for alias, settings in config["models"].items()}
    user_alias = config["user_simulator_model"]
    clients[user_alias] = SharedUser(clients[user_alias], responses)
    live_request = rapid_api_search_tools.rapid_api_get_request

    def shared_request(url, params, headers):
        if not rapid_api_search_tools.get_wifi_status():
            return live_request(url, params, headers)
        return responses.once(
            "rapidapi", (url, params), lambda: live_request(url, params, headers),
            reusable=lambda value: isinstance(value, dict)
            and str(value.get("status", "")).lower() not in {"error", "failure", "failed"}
            and not ("message" in value and "data" not in value and "rates" not in value),
        )

    anchor, clock = frozen_clock(state.trajectory)
    before = dict(responses.hits)
    policy = ForcedFirstAction(case[arm], TypedPolicy(config))
    with (
        patch.object(rapid_api_search_tools, "rapid_api_get_request", shared_request),
        patch.object(utilities, "datetime", clock),
        patch.object(reminder, "datetime", clock),
        patch.object(messaging, "datetime", clock),
    ):
        public, private = _run_from_state(state, environment, config, clients, policy)
    suffix = public["trajectory"][case["step"]:]
    if not suffix or suffix[0]["action"] != case[arm]:
        raise RuntimeError(f"Forced action was not executed for {case['id']}/{arm}")
    simulator_cost = sum(step.get("executor", {}).get("usage", {}).get("user_simulator_cost_usd", 0) for step in suffix)
    return {
        "public": public, "private": private, "arm": arm, "clock": anchor,
        "suffix": {
            "cost_usd": public["usage"].get("cost_usd", 0) + simulator_cost,
            "executor_steps": public["executor_steps"] - case["step"],
            "tool_calls": sum(len(step.get("executor", {}).get("tool_calls", [])) for step in suffix),
            "cache_hits": {key: value - before[key] for key, value in responses.hits.items()},
            "archived_read_hits": environment.archived_read_hits,
        },
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", required=True, type=Path)
    parser.add_argument("--plan", required=True, type=Path)
    parser.add_argument("--archive", required=True, type=Path)
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--cases", nargs="+")
    parser.add_argument("--validate-only", action="store_true")
    args = parser.parse_args()
    _load_environment()
    config = load_config(args.config)
    plan = read_json(args.plan)
    cases = [case for case in plan["cases"] if not args.cases or case["id"] in args.cases]
    if not cases:
        raise ValueError("No planned cases selected")
    if not args.validate_only:
        preflight = _preflight(config)
        if not preflight["ok"]:
            raise RuntimeError(f"ToolSandbox preflight failed: {preflight['errors']}")
    scenarios = load_named_scenarios(plan["seed"])
    archive = read_trace(args.archive)
    args.out.mkdir(parents=True, exist_ok=True)
    for case in cases:
        archived = archive[case.get("archive_key", case["task_id"])]
        base_state, base_environment = replay_prefix(case, archived, scenarios, config)
        snapshot = verify_pair_state(base_state, base_environment, config)
        if verify_pair_state(*clone_fork(base_state, base_environment), config) != snapshot:
            raise RuntimeError(f"Cloned branch state differs for {case['id']}")
        print(f"{case['id']} state verified at step {case['step']}", flush=True)
        if args.validate_only:
            continue
        responses = PairedResponses(args.out / f"{case['id']}_cache.json")
        arms = ("alternative", "original") if int(case["id"][1:]) % 2 == 0 else ("original", "alternative")
        for arm in arms:
            target = args.out / f"{case['id']}_{arm}.json"
            if target.exists():
                saved = read_json(target)
                if saved["case"] != case or saved["snapshot_sha256"] != snapshot:
                    raise ValueError(f"Stale branch result at {target}")
                continue
            for attempt in range(3):
                state, environment = clone_fork(base_state, base_environment)
                if verify_pair_state(state, environment, config) != snapshot:
                    raise RuntimeError(f"Cloned branch state differs for {case['id']}")
                try:
                    result = rollout(case, arm, state, environment, config, responses)
                    break
                except DecisionHTTPError as error:
                    print(f"{case['id']} {arm} router HTTP error, attempt {attempt + 1}", flush=True)
                    if attempt == 2:
                        raise
                    time.sleep(8 * (attempt + 1))
            write_json(target, {**result, "case": case, "snapshot_sha256": snapshot})
            print(f"{case['id']} {arm} completed ({result['public']['termination_reason']})", flush=True)


if __name__ == "__main__":
    main()
