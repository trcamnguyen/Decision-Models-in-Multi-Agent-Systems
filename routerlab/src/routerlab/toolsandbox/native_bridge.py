"""ToolSandbox I/O shared by the standalone orchestration baselines."""

from __future__ import annotations

import json
import time
from collections import Counter
from pathlib import Path

import yaml

from ..database.clients import ChatClient, ServiceError
from .contracts import ROUTED_ROLES
from .native_gate import in_flight_credit_error, model_slot
from .official import OfficialEnvironment


ROLE_DESCRIPTIONS = {
    "clarification_specialist": "Ask the simulated user for a necessary missing fact.",
    "personal_context_retriever": "Find contacts, messages, reminders and relevant personal records.",
    "world_information_retriever": "Look up external information and resolve time, location and calculations.",
    "device_state_recovery_specialist": "Inspect and change device settings needed to complete the request.",
    "transactional_action_executor": "Carry out requested changes, send messages, and find the inputs they need.",
    "outcome_verifier": "Check the resulting state and tool evidence and report what was actually achieved.",
}
ASK_USER = {
    "type": "function",
    "function": {
        "name": "ask_user",
        "description": "Send a clarification question to the simulated user and return their reply.",
        "parameters": {
            "type": "object",
            "properties": {"question": {"type": "string"}},
            "required": ["question"],
            "additionalProperties": False,
        },
    },
}
REQUESTS = {"max_transient_retries": 1, "executor_timeout_seconds": 90}
USER_CONFIG = {"output_caps": {"user_simulator": 512}, "requests": REQUESTS}


class EpisodeLimit(RuntimeError):
    pass


def read_config(path: Path) -> dict:
    path = path.resolve()
    config = yaml.safe_load(path.read_text(encoding="utf-8"))
    config["manifest"] = (path.parent / config["manifest"]).resolve()
    config["skillorchestra"]["upstream"] = (
        path.parent / config["skillorchestra"]["upstream"]
    ).resolve()
    for key in ("dispatches", "tool_calls", "user_turns", "wall_seconds"):
        value = config["budget"][key]
        if type(value) is not int or value <= 0:
            raise ValueError(f"budget.{key} must be a positive integer")
    if config["budget"]["dispatches"] < 2:
        raise ValueError("budget.dispatches must allow at least one worker turn and a final response")
    return config


def make_clients(config: dict) -> dict:
    return {name: ChatClient(settings, REQUESTS) for name, settings in config["models"].items()}


def accumulate(total: dict, usage: dict) -> None:
    for key in ("input_tokens", "output_tokens", "cost_usd"):
        total[key] = total.get(key, 0) + usage.get(key, 0)


def as_json(value) -> str:
    return json.dumps(value, ensure_ascii=False, default=str)


class NativeEpisode:
    def __init__(self, task_id: str, scenarios: dict, config: dict, clients: dict):
        self.task_id = task_id
        self.environment = OfficialEnvironment(scenarios, task_id)
        self.config = config
        self.clients = clients
        self.budget = config["budget"]
        self.started = time.monotonic()
        self.deadline = self.started + self.budget["wall_seconds"]
        self.admission_wait_seconds = 0.0
        self.initial_dialogue = self.environment.dialogue()
        self.task = "\n".join(f"{item['role']}: {item['content']}" for item in self.initial_dialogue)
        self.roles = {}
        for name, description in ROLE_DESCRIPTIONS.items():
            tools = sorted(self.environment.available_tools(name))
            if tools:
                self.roles[name] = f"{description} Scenario tools: {', '.join(tools)}."
            elif name in {"clarification_specialist", "outcome_verifier"}:
                self.roles[name] = description
        self.dispatches: list[dict] = []
        self.events: list[dict] = []
        self.coordination: list[dict] = []
        self.usage: dict[str, dict] = {"orchestrator": {}, "worker": {}, "user": {}}
        self.user_turns = 0
        self.final_answer = ""

    def model(self, kind: str, messages: list[dict], **options) -> dict:
        if time.monotonic() >= self.deadline:
            raise EpisodeLimit("wall_time")
        response = self._request(lambda: self.clients[kind].call(
            messages, deadline=self.deadline, timeout=90, max_tokens=2048, **options,
        ))
        accumulate(self.usage[kind], response["usage"])
        return response

    def _request(self, invoke):
        for attempt in range(4):
            try:
                with model_slot() as waited:
                    self.admission_wait_seconds += waited
                    self.deadline += waited
                    return invoke()
            except ServiceError as exc:
                if time.monotonic() >= self.deadline:
                    raise EpisodeLimit("wall_time") from exc
                if attempt == 3 or not in_flight_credit_error(exc):
                    raise
                wait_started = time.monotonic()
                time.sleep(2 * (2 ** attempt))
                elapsed = time.monotonic() - wait_started
                self.admission_wait_seconds += elapsed
                self.deadline += elapsed
        raise AssertionError("Native requests return or raise")

    def _execute(self, role: str, call: dict) -> dict:
        if time.monotonic() >= self.deadline:
            raise EpisodeLimit("wall_time")
        if call["name"] == "ask_user" and role == "clarification_specialist":
            question = call["arguments"].get("question")
            if not isinstance(question, str) or not question.strip():
                return {"error": "expected a non-empty clarification question"}
            if self.user_turns >= self.budget["user_turns"]:
                return {"error": "user_turn_budget"}
            self.environment.add_agent_message(question.strip())
            self.user_turns += 1
            response = self._request(lambda: self.environment.simulate_user(self.clients["user"], USER_CONFIG, self.deadline))
            accumulate(self.usage["user"], response["usage"])
            return {"question": question, "user_reply": response["text"]}
        if len(self.events) >= self.budget["tool_calls"]:
            return {"error": "tool_budget"}
        event, = self.environment.execute_tool_calls(role, [call], start_index=len(self.events))
        self.events.append(event)
        return event

    def dispatch(self, role: str, instruction: str, context: list[dict], *, final: bool = False) -> str:
        if len(self.dispatches) >= self.budget["dispatches"]:
            raise EpisodeLimit("executor_budget")
        if role not in ROUTED_ROLES or role not in self.roles:
            return as_json({"error": f"role unavailable: {role}"})
        record = {"role": role, "instruction": instruction, "observations": [], "usage": {}}
        self.dispatches.append(record)
        prompt = (
            f"You are {role}. {self.roles[role]} Follow the orchestrator's current instruction. "
            "Use tools to act or observe, and report what happened to your team. "
            "Treat the conversation and actual tool results as evidence. "
            "For a necessary clarification, use ask_user if it is available."
        )
        if final:
            prompt += " Write the actual final message to the user, including concrete results or blockers."
        messages = [
            {"role": "system", "content": prompt},
            {"role": "user", "content": as_json({"conversation": self.environment.dialogue(),
                                                 "team_context": context, "instruction": instruction})},
        ]
        schemas = [] if final else self.environment.tool_schemas(role)
        if role == "clarification_specialist" and self.user_turns < self.budget["user_turns"]:
            schemas = [*schemas, ASK_USER]
        for iteration in range(self.budget["tool_calls"] + self.budget["user_turns"] + 1):
            allow_tools = (
                bool(schemas) and iteration < self.budget["tool_calls"] + self.budget["user_turns"]
                and (len(self.events) < self.budget["tool_calls"] or
                     role == "clarification_specialist" and self.user_turns < self.budget["user_turns"])
            )
            response = self.model("worker", messages, tools=schemas if allow_tools else None)
            accumulate(record["usage"], response["usage"])
            calls = response["tool_calls"] if allow_tools else []
            if not calls:
                record["report"] = response["text"]
                return as_json({"report": record["report"], "observations": record["observations"]})
            assistant = response["assistant_message"]
            messages.append({key: assistant[key] for key in ("role", "content", "tool_calls") if key in assistant})
            for call in calls:
                outcome = self._execute(role, call)
                record["observations"].append(outcome)
                messages.append({"role": "tool", "tool_call_id": call["id"], "content": as_json(outcome)})
        raise AssertionError("Worker loop must end with a tool-free call")

    def finish(self, text: str) -> None:
        self.final_answer = text.strip()
        if self.final_answer:
            self.environment.add_agent_message(self.final_answer)

    def result(self, system: str, termination: str, *, error: Exception | None = None) -> tuple[dict, dict]:
        seconds = time.monotonic() - self.started - self.admission_wait_seconds
        metrics = self.environment.evaluate().as_dict()
        metrics["solve_seconds"] = seconds
        total: dict = {}
        for usage in self.usage.values():
            accumulate(total, usage)
        public = {
            "task_id": self.task_id, "protocol": "toolsandbox-native-systems-v1", "system": system,
            "termination_reason": termination, "solve_seconds": seconds,
            "admission_wait_seconds": self.admission_wait_seconds,
            "executor_steps": len(self.dispatches), "tool_calls": len(self.events),
            "role_counts": dict(Counter(record["role"] for record in self.dispatches)),
            "usage": total, "usage_by_component": self.usage,
            "trajectory": self.dispatches, "coordination": self.coordination,
            "tool_events": self.events, "dialogue": self.environment.dialogue(),
            "finalization": {"response_emitted": bool(self.final_answer), "text": self.final_answer},
            "clarification_turns": self.user_turns,
        }
        if error is not None:
            public["error"] = {"type": type(error).__name__, "message": str(error)[:500]}
        return public, {"task_id": self.task_id, "categories": list(self.environment.categories), "metrics": metrics}
