from __future__ import annotations

import time
from copy import copy
from dataclasses import asdict, replace

from ..config import DecisionModelConfig
from ..decision_models import build_decision_adapter
from .contracts import ACTIONS, CONTRACT, ROLES, SINGLE, STOP_MARKER, allowed_tools, check_inventory, worker_instructions
from .state import NativeInputViolation, ProtocolViolation, field, public_messages, reported_cost, routing_state, validate_proposal


def worker_action(reply, names, mode):
    """Decode one action. A tool preamble is never a second native message."""
    calls = field(reply, "tool_calls") or []
    omitted = mode == "tool_only" and len(calls) == 1 and bool((field(reply, "content") or "").strip())
    if omitted:
        # Keep the untouched provider raw_data in private native results.
        reply = copy(reply)
        reply.content = None
    proposal = validate_proposal(reply, names, stop_marker=STOP_MARKER)
    return reply, proposal, omitted


class TypedPolicy:
    def __init__(self, settings):
        self.resolved, self.adapter = build_decision_adapter(DecisionModelConfig(**settings), contract=CONTRACT)

    def select(self, state, deadline):
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise TimeoutError("Telecom routing deadline")
        self.adapter.model = replace(self.resolved, timeout_seconds=min(self.resolved.timeout_seconds, remaining))
        result = self.adapter.decide(state)
        meta = dict(result.metadata)
        valid = result.choice in ACTIONS and not meta.get("refusal") and not meta.get("input_truncated")
        raw_usage = result.raw.get("usage", {}) if isinstance(result.raw, dict) else {}
        usage = asdict(result.usage)
        if not isinstance(raw_usage, dict) or raw_usage.get("cost_usd", raw_usage.get("cost")) is None:
            usage["cost_usd"] = None
        return {"action": result.choice, "valid": bool(valid), "usage": usage, "metadata": meta,
                "confidence": result.confidence, "probabilities": result.probabilities}


def choose_role(method: str, turn: int, state: dict, policy, deadline: float):
    if method == "single":
        return {"action": SINGLE, "valid": True, "usage": {}}
    if method == "fixed":
        # A genuine state-independent cyclic control with the same specialty
        # pool; no automatic switching based on tool results.
        return {"action": ROLES[turn % len(ROLES)], "valid": True, "usage": {}}
    if method == "dynamic":
        result = policy.select(state, deadline)
        if result.get("action") not in ACTIONS:
            result = {**result, "valid": False}
        return result
    raise ValueError(f"Unknown method: {method}")


def make_agent(tools, domain_policy, *, settings, llm, llm_args, policy=None, generate_fn=None):
    """Native HalfDuplexAgent factory. Task and environment are deliberately not accepted."""
    from tau2.agent.base_agent import HalfDuplexAgent
    from tau2.agent.llm_agent import AGENT_INSTRUCTION, SYSTEM_PROMPT
    from tau2.data_model.message import AssistantMessage, SystemMessage, ToolCall, ToolMessage, UserMessage
    from tau2.utils.llm_utils import generate

    model_generate = generate_fn or generate
    tool_index = {tool.name: tool for tool in tools}
    check_inventory(tool_index)
    method = settings["method"]
    budget = settings["budget"]
    if method == "dynamic" and policy is None:
        policy = TypedPolicy(settings["router_model"])

    def native_public(rows):
        # Rebuild messages rather than handing provider raw_data, annotations or
        # native private metadata to the executor. Preserve tool call linkage.
        out = []
        for row in rows:
            role = row["role"]
            if role == "assistant":
                calls = [ToolCall(**c, requestor="assistant") for c in row.get("tool_calls", [])]
                out.append(AssistantMessage(role=role, content=row["content"] or None, tool_calls=calls or None))
            elif role == "user":
                out.append(UserMessage(role=role, content=row["content"]))
            else:
                out.append(ToolMessage(role=role, id=row["id"], content=row["content"], requestor="assistant",
                                       error=row["error"], execution_status=row["execution_status"]))
        return out

    class RoutedTelecomAgent(HalfDuplexAgent):
        def __init__(self):
            super().__init__(tools=tools, domain_policy=domain_policy)
            self.dispatches = []
            self.public_history = []
            self.deadline = None
            self.last_role = None

        def get_init_state(self, message_history=None):
            self.dispatches = []
            self.public_history = []
            self.last_role = None
            self.deadline = time.monotonic() + budget["wall_time_seconds"]
            for message in message_history or []:
                self.public_history.extend(public_messages(message))
            return native_public(self.public_history)

        def set_seed(self, seed):
            # Native runner also seeds the official user. Worker API seed is
            # passed via call kwargs, not implemented by choosing a gold plan.
            self.seed = seed

        @classmethod
        def is_stop(cls, message):
            return field(message, "content") == STOP_MARKER and field(message, "tool_calls") is None

        def generate_next_message(self, message, state):
            if message is None:
                raise NativeInputViolation("Unexpected solo-mode initial call")
            rows = public_messages(message)
            self.public_history.extend(rows)
            state.extend(native_public(rows))
            turn = len(self.dispatches)
            view = routing_state(self.public_history, tool_index, assistant_turns=turn,
                                 max_native_steps=budget["max_native_steps"], last_role=self.last_role)
            decision = choose_role(method, turn, view, policy, self.deadline)
            role = decision.get("action")
            record = {"dispatch": turn + 1, "selected_role": role, "router_decision": decision,
                      "state": view, "allowed_tools": []}
            self.dispatches.append(record)
            if not decision.get("valid"):
                record["status"] = "invalid_router_choice"
                raise ProtocolViolation("Invalid or truncated router decision")
            if role == "STOP":
                # tau2 Orchestrator checks agent.is_stop before delivery to
                # the caller; this sentinel performs no environment action.
                reply = AssistantMessage(role="assistant", content=STOP_MARKER, cost=0.0,
                                         usage={"prompt_tokens": 0, "completion_tokens": 0})
                record["status"] = "router_stop"
            else:
                names = allowed_tools(role, tool_index)
                record["allowed_tools"] = names
                prompt = SYSTEM_PROMPT.format(agent_instruction=AGENT_INSTRUCTION, domain_policy=domain_policy)
                prompt += "\n\n" + worker_instructions(role)
                if self.deadline - time.monotonic() <= 0:
                    raise TimeoutError("Telecom worker deadline")
                kwargs = dict(llm_args or {})
                kwargs["parallel_tool_calls"] = False
                kwargs["timeout"] = min(float(kwargs.get("timeout", 60)), self.deadline - time.monotonic())
                if getattr(self, "seed", None) is not None:
                    kwargs.setdefault("seed", self.seed)
                record["worker_called"] = True
                reply = model_generate(model=llm,
                                       messages=[SystemMessage(role="system", content=prompt), *state],
                                       tools=[tool_index[name] for name in names],
                                       call_name="routerlab_telecom_worker", **kwargs)
                record["worker_usage"] = dict(field(reply, "usage") or {})
                record["worker_cost"] = reported_cost(reply)
                try:
                    reply, record["proposal"], record["omitted_tool_text"] = worker_action(
                        reply, names, settings.get("worker", {}).get("mixed_response", "reject"))
                    prior_ids = {c["id"] for m in self.public_history for c in m.get("tool_calls", [])}
                    if any(c["id"] in prior_ids for c in record["proposal"].get("tool_calls", [])):
                        raise ProtocolViolation("Duplicate assistant tool call ID")
                except ProtocolViolation:
                    record["status"] = "invalid_worker_proposal"
                    raise
                record["status"] = "dispatched"
            rows = public_messages(reply)
            self.public_history.extend(rows)
            state.extend(native_public(rows))
            self.last_role = role
            return reply, state

    return RoutedTelecomAgent()
