"""Replay the retained v1 traces through the harness in ``src/`` (no API calls).

Every model output is taken from the trace: router choices, executor responses (tool-call
turns, unparsable outputs, final artifact) and user-simulator replies. Tool events are also
returned from the trace, so external services are never called. The real ToolSandbox
environment supplies dialogue, tool schemas and capabilities. The harness under test
rebuilds every router request and executor request; these are compared with the trace.

A full match means the harness turns the same model outputs into the same requests,
decisions, terminations and final responses as the code that produced the v1 runs.
Tool execution itself is not replayed (see the separate call-id check in the report).

  python scripts/toolsandbox_supplement/replay_v1.py [--methods jev114 deepseek ...]
"""

from __future__ import annotations

import argparse
import copy
import json
from collections import Counter, deque
from dataclasses import asdict

import common
from common import OLD_ROUTERS, old_rows
from routerlab.decision_models import AdapterDecision
from routerlab.contracts import ModelUsage
from routerlab.toolsandbox import workflow
from routerlab.toolsandbox.config import load_config
from routerlab.toolsandbox.official import OfficialEnvironment, load_named_scenarios
from routerlab.toolsandbox.policies import GenerativePolicy, TypedPolicy

COMPARED = ("termination_reason", "executor_steps", "tool_calls", "role_counts", "finalization",
            "diagnostics", "state_contract", "routing_streaks")


NEW_ARTIFACT_FIELDS = ("task_outcome", "blocked_tool", "outcome_check")
NULL_FIELD_ARTIFACTS = [0]


class Exhausted(RuntimeError):
    pass


def _client_calls(tool_calls: list[dict]) -> list[dict]:
    out = []
    for call in tool_calls or []:
        raw = call["function"].get("arguments")
        try:
            arguments = json.loads(raw or "{}")
        except json.JSONDecodeError:
            arguments = {}
        out.append({"id": call["id"], "type": "function", "name": call["function"]["name"],
                    "arguments": arguments, "raw_arguments": raw})
    return out


def executor_script(event: dict) -> list[dict]:
    """Responses the executor model gave in one dispatch, in call order."""
    executor = event.get("executor")
    error = event.get("executor_error")
    responses = []
    source = executor["request_messages"] if executor else []
    for message in source[2:]:
        if message.get("role") == "assistant":
            responses.append({"text": message.get("content") or "", "tool_calls": _client_calls(message.get("tool_calls")),
                              "assistant_message": message, "usage": {}})
    failures = (executor or {}).get("artifact_failures") or (error or {}).get("artifact_failures") or []
    for failure in failures:
        responses.append({"text": failure["raw_output"], "tool_calls": [], "assistant_message": {}, "usage": {},
                          "finish_reason": failure.get("finish_reason")})
    if executor:
        responses.append({"text": executor["raw_output"], "tool_calls": [], "assistant_message": {}, "usage": {},
                          "resolved_model": executor.get("resolved_model"),
                          "finish_reason": executor.get("finish_reason")})
    elif error and not failures:
        responses.append({"raise": error})
    return responses


class ReplayClient:
    def __init__(self, responses):
        self.responses = deque(responses)
        self.requests = []

    def call(self, messages, **kwargs):
        self.requests.append(copy.deepcopy(messages))
        if not self.responses:
            raise Exhausted("executor replay exhausted")
        item = self.responses.popleft()
        if "raise" in item:
            raise type(item["raise"]["type"], (RuntimeError,), {})(item["raise"]["message"])
        return item


class UserReplay:
    def __init__(self, replies):
        self.replies = deque(replies)

    def call(self, messages, **kwargs):
        return {"text": self.replies.popleft(), "usage": {}}


def replay_environment(scenarios, events: deque):
    class Env(OfficialEnvironment):
        def execute_tool_calls(self, role, calls, *, start_index):
            out = []
            for call in calls:
                logged = dict(events.popleft())
                logged.pop("source_role", None)
                logged.pop("step", None)
                if (logged.get("tool"), logged.get("arguments")) != (call.get("name"), call.get("arguments")) \
                        and not logged.get("error"):
                    raise AssertionError(f"tool call order differs at {logged.get('event_id')}")
                out.append(logged)
            return out

        def evaluate(self):
            class R:
                def as_dict(self):
                    return {}
            return R()
    return lambda scenarios_, task: Env(scenarios_, task)


def first_diff(a, b, path="$"):
    if type(a) is not type(b):
        return f"{path}: {type(a).__name__} != {type(b).__name__}"
    if isinstance(a, dict):
        for key in list(a) + [k for k in b if k not in a]:
            if key not in a or key not in b:
                return f"{path}.{key}: missing on one side"
            if (d := first_diff(a[key], b[key], f"{path}.{key}")):
                return d
        return None if list(a) == list(b) else f"{path}: key order"
    if isinstance(a, list):
        if len(a) != len(b):
            return f"{path}: len {len(a)} != {len(b)}"
        for i, (x, y) in enumerate(zip(a, b)):
            if (d := first_diff(x, y, f"{path}[{i}]")):
                return d
        return None
    return None if a == b else f"{path}: {str(a)[:100]!r} != {str(b)[:100]!r}"


def canon(value):
    return json.loads(json.dumps(value, ensure_ascii=False, default=str))


def replay_task(row: dict, scenarios, config: dict, kind: str):
    trajectory = row["trajectory"]
    responses, tool_events, user_replies, choices = [], deque(), [], deque()
    for event in trajectory:
        choices.append(event["decision"])
        responses += executor_script(event)
        if event.get("executor"):
            tool_events.extend(event["executor"]["tool_calls"])
            if event["executor"].get("user_simulator_output") is not None:
                user_replies.append(event["executor"]["user_simulator_output"])
    executor, user = ReplayClient(responses), UserReplay(user_replies)
    captured = []
    if kind == "decision_model":
        policy = TypedPolicy.__new__(TypedPolicy)
        policy.config = config
        from routerlab.toolsandbox.policies import _routing_contract
        policy.contract, policy.cards = _routing_contract(config)
        from routerlab.decision_models import resolve_decision_model
        from routerlab.config import DecisionModelConfig
        policy.model = resolve_decision_model(DecisionModelConfig(**config["router_model"]))

        class Adapter:
            model = policy.model

            def decide(self, state):
                logged = choices.popleft()
                captured.append({"state": copy.deepcopy(state)})
                return AdapterDecision(logged.get("action"), None, None, ModelUsage(), logged.get("raw"),
                                       logged.get("metadata") or {})
        policy.adapter = Adapter()
    else:
        class Router:
            def call(self, messages, **kwargs):
                logged = choices.popleft()
                captured.append({"messages": copy.deepcopy(messages)})
                return {"text": logged.get("text", ""), "usage": {}, "resolved_model": logged.get("resolved_model"),
                        "finish_reason": logged.get("finish_reason"), "tool_calls": []}
        policy = GenerativePolicy(Router(), config)
    original_env = workflow.OfficialEnvironment
    workflow.OfficialEnvironment = replay_environment(scenarios, tool_events)
    try:
        public, _ = workflow.run_episode({"task_id": row["task_id"]}, scenarios, config,
                                         {"qwen35_9b": executor, "qwen35_9b_user_simulator": user}, policy)
    finally:
        workflow.OfficialEnvironment = original_env
    diffs = []
    new = public["trajectory"]
    if len(new) != len(trajectory):
        diffs.append(f"trajectory length {len(new)} != {len(trajectory)}")
    for i, (a, b) in enumerate(zip(new, trajectory)):
        if (d := first_diff(canon(a["router_state"]), b["router_state"], f"step{i}.router_state")):
            diffs.append(d)
        if a["action"] != b["action"]:
            diffs.append(f"step{i}.action {a['action']} != {b['action']}")
        logged_request = b["decision"].get("request") or {}
        got = captured[i] if i < len(captured) else {}
        if kind == "decision_model":
            if (d := first_diff(canon(got.get("state")), logged_request.get("state"), f"step{i}.decision.state")):
                diffs.append(d)
            if (d := first_diff(canon(asdict(policy.contract)), logged_request.get("contract"), f"step{i}.contract")):
                diffs.append(d)
        elif (d := first_diff(canon(got.get("messages")), logged_request.get("messages"), f"step{i}.router_messages")):
            diffs.append(d)
        ea, eb = a.get("executor"), b.get("executor")
        if bool(ea) != bool(eb):
            diffs.append(f"step{i}: executor presence differs")
        elif ea:
            for key in ("request_messages", "artifact", "message_delivery", "user_simulator_output", "artifact_failures"):
                va, vb = canon(ea.get(key)), eb.get(key)
                if key == "artifact":
                    # Artifact gained three optional fields; they are None unless an opt-in contract is used.
                    added = {k: va[k] for k in NEW_ARTIFACT_FIELDS if k in va and k not in vb}
                    if any(v is not None for v in added.values()):
                        diffs.append(f"step{i}.executor.artifact: new fields set {added}")
                    va = {k: v for k, v in va.items() if k not in added}
                    NULL_FIELD_ARTIFACTS[0] += bool(added)
                if key == "artifact_failures":
                    va = [{k: v for k, v in x.items() if k != "usage"} for x in va or []]
                    vb = [{k: v for k, v in x.items() if k not in ("usage", "reasoning_tokens")} for x in vb or []]
                    va = [{k: v for k, v in x.items() if k != "reasoning_tokens"} for x in va]
                if (d := first_diff(va, vb, f"step{i}.executor.{key}")):
                    diffs.append(d)
        if bool(a.get("executor_error")) != bool(b.get("executor_error")):
            diffs.append(f"step{i}: executor_error presence differs")
    for key in COMPARED:
        if (d := first_diff(canon(public.get(key)), row.get(key), key)):
            diffs.append(d)
    return diffs, len(executor.responses) == 0 and not tool_events and not choices


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--methods", nargs="+", default=list(OLD_ROUTERS))
    parser.add_argument("--output", default=str(common.RESULTS / "replay_v1.json"))
    args = parser.parse_args()
    scenarios = load_named_scenarios(42)
    report = {}
    for method in args.methods:
        config = load_config(common.ORIGINAL_CONFIGS / f"{method}.json")
        kind = config["workflow"]["router"]
        counts, examples = Counter(), []
        for row in old_rows(method).values():
            try:
                diffs, consumed = replay_task(row, scenarios, config, kind)
            except Exception as exc:  # a crash is a mismatch, recorded with the task
                diffs, consumed = [f"replay error {type(exc).__name__}: {str(exc)[:200]}"], False
            counts["tasks"] += 1
            counts["exact"] += not diffs
            counts["all_logged_outputs_consumed"] += consumed
            if diffs and len(examples) < 8:
                examples.append({"task_id": row["task_id"], "attempt_count": row.get("attempt_count"),
                                 "diffs": diffs[:4]})
        counts["artifacts_with_new_null_fields"], NULL_FIELD_ARTIFACTS[0] = NULL_FIELD_ARTIFACTS[0], 0
        report[method] = {**counts, "examples": examples}
        print(method, dict(counts), flush=True)
    common.write_json(__import__("pathlib").Path(args.output), report)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
