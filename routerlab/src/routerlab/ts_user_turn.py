"""Offline ToolSandbox dialogue boundary. One isolated process per episode.

The dispatcher, controllers, prompts, budgets and scoring are the pinned versions.
Only the user may terminate via the benchmark's end_conversation tool.
"""
import json
import time
from threading import Lock
from unittest.mock import patch

from . import ts_sr_journal
from .litemas_v2 import systems
from .toolsandbox import operations, workflow as wf
from .toolsandbox.official import _tool_schema

VERSION = "ts-user-turn-offline-1"
_BUSY = Lock()


def parse_user(response):
    calls = response["tool_calls"]
    text = response["text"].strip()
    if not calls:
        if response.get("finish_reason") != "stop" or not text:
            raise ValueError("Incomplete simulator reply")
        return text
    if len(calls) != 1 or response.get("finish_reason") not in ("tool_calls", "stop"):
        raise ValueError("Invalid simulator tool call")
    call = calls[0]
    if (call["name"] != "end_conversation" or call.get("arguments") != {}
            or json.loads(call.get("raw_arguments", "{}")) != {}):
        raise ValueError("Only end_conversation() is available to the simulator")
    return None


def close_conversation(env, call):
    # Only constant code is sent to the native execution environment.
    roles = env.api["RoleType"]
    env._add_message(env.api["Message"](
        sender=roles.USER, recipient=roles.EXECUTION_ENVIRONMENT,
        content="end_conversation()", openai_tool_call_id=call["id"],
        openai_function_name="end_conversation"))
    env.execution_environment.respond()
    env.context = env.api["get_current_context"]()
    if env.context.get_database(env.api["DatabaseNamespace"].SANDBOX)["conversation_active"][-1]:
        raise RuntimeError("Native user termination was not applied")


class Conversation:
    def __init__(self, env):
        self.env = env
        self.ended = False
        self.turns = []
        self.usage = {}

    def receive(self, client, config, deadline):
        if self.ended:
            raise RuntimeError("Conversation already ended")
        if time.monotonic() >= deadline:
            raise TimeoutError("Simulator deadline")
        tool = self.env.context.get_available_tools(scrambling_allowed=False)["end_conversation"]
        response = client.call(self.env.user_simulator_messages(),
                               tools=[_tool_schema("end_conversation", tool)],
                               max_tokens=config["output_caps"]["user_simulator"],
                               deadline=deadline, timeout=config["requests"]["executor_timeout_seconds"])
        wf._add_usage(self.usage, response["usage"], prefix="user_simulator_")
        text = parse_user(response)
        if text is None:
            close_conversation(self.env, response["tool_calls"][0])
            self.ended = True
        else:
            self.env.add_user_message(text)
        self.turns.append(dict(ended=self.ended, reply=text, usage=response["usage"]))
        # _dispatch counts simulator usage itself. Use the full ledger below once.
        return dict(response, text=text)


def next_turn(state):
    state.response_revision += 1
    state.pending_response = None
    state.clarification_revision = None
    state.turn_start = len(state.artifacts)


def run(state, environment, config, clients, policy, *, started_at=None):
    conversation = Conversation(environment)
    original_completion = operations.completion

    def completion(current, operation):
        # A prior completed write cannot resolve a newly received user turn.
        if current is state and getattr(state, "turn_start", -1) == len(state.artifacts):
            return "open"
        return original_completion(current, operation)

    with patch.object(environment, "simulate_user", conversation.receive), \
            patch.object(operations, "completion", completion):
        return solve(state, environment, config, clients, policy, conversation, started_at)


def solve(state, env, config, clients, policy, conversation, started_at):
    """Mirror the pinned operation-handoff loop, retaining one state and deadline across turns."""
    cfg, budget = config["workflow"], config["budget"]
    if not cfg.get("operation_handoff") or cfg.get("state_contract") != "current_state_v3":
        raise ValueError("Only the frozen operation-handoff profile is supported")
    env.operation_pool = True
    env.operation_grounding = cfg.get("operation_grounding", False)
    single = cfg["method"] == "e1"
    history = [] if cfg.get("single_agent_dispatch_cap") else None
    start = time.monotonic() if started_at is None else started_at
    deadline = time.monotonic() + budget["wall_time_seconds"]
    usage, rejected, termination = {}, None, "wall_time"
    final = dict(response_emitted=False, reason="episode_did_not_stop")
    while time.monotonic() < deadline:
        payload = wf._router_payload(state, env, config)
        if rejected is not None:
            payload["rejected_stop"] = rejected
        ready = payload["completion"] in ("reply_ready", "action_completed")
        if single:
            decision = dict(action="STOP" if ready else "single_agent", valid=True, usage={})
        else:
            decision = policy.select(payload, state, deadline)
        action = decision["action"] if decision.get("valid") else "STOP"
        wf._add_usage(usage, decision.get("usage", {}))
        event = dict(step=len(state.artifacts), router_state=payload, decision=decision, action=action)
        at_limit = state.executor_steps >= budget["max_executor_steps"]
        if action == "STOP":
            if decision.get("valid") and not ready and not at_limit:
                event["stop_rejected"] = payload["completion"]
                state.trajectory.append(event)
                if rejected is not None:
                    termination = "stop_incomplete"
                    final = dict(response_emitted=False, reason=termination)
                    break
                rejected = payload["completion"]
                continue
            termination = "policy_stop" if decision.get("valid") else "invalid_router_output"
            final = (wf._emit_final_response(state, env, use_current_state=True)
                     if decision.get("valid") else dict(response_emitted=False, reason=termination))
            event.update(termination=True, finalization=final)
            state.trajectory.append(event)
            if not final["response_emitted"] or at_limit or time.monotonic() >= deadline:
                break
            try:
                conversation.receive(clients[config["user_simulator_model"]], config, deadline)
            except (ValueError, TimeoutError) as exc:
                event["simulator_error"] = dict(type=type(exc).__name__, message=str(exc)[:500])
                termination = "simulator_error"
                break
            state.dialogue = env.dialogue()
            event["user_turn"] = conversation.turns[-1]
            if conversation.ended:
                break
            event.update(termination=False, turn_complete=True)
            next_turn(state)
            rejected = None
            final = dict(response_emitted=False, reason="episode_did_not_stop")
            termination = "wall_time"
            continue
        if at_limit:
            event["blocked"] = "executor_budget"
            state.trajectory.append(event)
            termination = "executor_budget"
            break
        rejected = None
        try:
            result = wf._dispatch(action, state, env, clients[config["expert_pool"][action]],
                                  clients[config["user_simulator_model"]], config, deadline,
                                  single_agent_history=history)
            event["executor"] = result
            wf._add_usage(usage, result["usage"])
        except Exception as exc:
            event["executor_error"] = dict(type=type(exc).__name__, message=str(exc)[:500])
            if isinstance(exc, wf.ArtifactOutputError):
                event["executor_error"]["artifact_failures"] = exc.failures
                wf._add_usage(usage, exc.usage)
            state.executor_steps += 1
            state.trajectory.append(event)
            termination = "executor_error"
            break
        state.trajectory.append(event)
        if conversation.ended:
            termination = "user_end"
            final = dict(response_emitted=False, reason="user_ended_after_question")
            event.update(termination=True, user_turn=conversation.turns[-1])
            break
    elapsed = time.monotonic() - start
    metrics = dict(env.evaluate().as_dict(), solve_seconds=elapsed)
    usage.update(conversation.usage)
    diagnostics = dict(
        reused_writes=sum(bool(e.get("cached_from")) for e in state.tool_events),
        rejected_stops=sum("stop_rejected" in e for e in state.trajectory),
        unnecessary_mutations=sum(bool(e.get("error")) for e in state.action_ledger),
        duplicate_role_dispatches=sum(max(0,n-1) for n in state.role_counts.values()),
        clarification_turns=state.role_counts.get("clarification_specialist",0),
        tool_errors=sum(bool(e.get("error")) for e in state.tool_events),
        clarification_messages_sent=sum(
            wf._is_immediate_user_question(a.producer,a,direct_clarification=cfg.get("direct_clarification",False))
            and a.artifact_id in state.emitted_message_artifact_ids for a in state.artifacts),
        internal_response_candidates=sum(bool(a.message_to_user) and
            a.artifact_id not in state.emitted_message_artifact_ids for a in state.artifacts))
    public = dict(task_id=state.task_id, protocol=wf.PROTOCOL, dialogue_adapter=VERSION,
                  termination_reason=termination, solve_seconds=elapsed, executor_steps=state.executor_steps,
                  tool_calls=state.tool_calls, role_counts=state.role_counts, usage=usage,
                  trajectory=state.trajectory, finalization=final, diagnostics=diagnostics,
                  simulator_turns=conversation.turns, state_contract=cfg["state_contract"])
    for key in ("operation_handoff", "operation_grounding", "observe_tool_repeats", "routing_streaks",
                "evidence_handoff", "direct_clarification", "routing_review", "fill_read_reply"):
        if cfg.get(key):
            public[key] = True
    if history is not None:
        public["single_agent_dispatch_cap"] = budget["max_tool_calls_per_dispatch"]
    return public, dict(task_id=state.task_id, categories=list(state.categories), metrics=metrics)


def unit(context, task, send, *, scenarios, gates=None):
    if (context.get("phase") != "offline" or context.get("benchmark") != "toolsandbox"
            or context.get("method") not in {"Single","Random","Fixed","M1","M2","M3","M4"}):
        raise ValueError("Offline ToolSandbox dispatcher only")
    runner = ts_sr_journal.unit if context["method"]=="M4" else systems.unit
    return _with_turns(context, task, send, scenarios=scenarios, gates=gates, runner=runner)


def _with_turns(context, task, send, *, scenarios, gates, runner):
    if not _BUSY.acquire(blocking=False):
        raise RuntimeError("Use an isolated process per episode")
    try:
        with patch.object(wf, "_run_from_state", run):
            return runner(context, task, send, scenarios=scenarios, gates=gates)
    finally:
        _BUSY.release()
