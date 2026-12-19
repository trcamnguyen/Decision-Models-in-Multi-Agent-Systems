from __future__ import annotations

import json
import hashlib
import time

from . import PROTOCOL
from .continuation import DEVICE_WRITES, executor_continuation, observed_device_state
from .contracts import ACTIONS, Artifact, EpisodeState, MUTATION_TOOLS, TRANSACTION_TOOLS
from .current_state import (
    CURRENT_STATE_CONTRACT, CURRENT_STATE_CONTRACTS, OUTCOME_STATE_CONTRACT, TOOL_RESPONSE_CONTRACT,
    current_payload, deliverable_response, has_new_user_reply, uses_exact_tools,
)
from .handoff import DIRECT_CLARIFICATION_EXECUTOR, EXECUTOR_INSTRUCTIONS, handoff_view
from .official import OfficialEnvironment
from .operations import (
    EXECUTOR_INSTRUCTIONS as OPERATION_EXECUTOR_INSTRUCTIONS, VERIFIER_CARD,
    clock_view, dispatch_boundary, grounded_executor_prompt, guarded_tool_call, operation_payload, pending_operation,
    proposes_write,
)
from .parsing import ARTIFACT_SCHEMA, OUTCOME_ARTIFACT_SCHEMA, parse_artifact
from .prompts import (
    ARTIFACT_ONLY_INSTRUCTIONS,
    CONTINUATION_INSTRUCTIONS,
    CURRENT_STATE_INSTRUCTIONS,
    OUTCOME_ARTIFACT_ONLY_INSTRUCTIONS,
    PRIVATE_NOTE_INSTRUCTIONS,
    TOOL_RESPONSE_INSTRUCTIONS,
    executor_prompt,
)
from .routing_review import routing_review_view
from .reply_fill import fill_read_reply


class ArtifactOutputError(ValueError):
    def __init__(self, message: str, failures: list[dict], usage: dict):
        super().__init__(message)
        self.failures = failures
        self.usage = usage


def _add_usage(total: dict, current: dict, prefix: str = "") -> None:
    for key in ("input_tokens", "output_tokens", "cost_usd"):
        target = f"{prefix}{key}" if prefix else key
        total[target] = total.get(target, 0) + current.get(key, 0)


def _router_payload(state: EpisodeState, environment: OfficialEnvironment,
                    config: dict) -> dict:
    max_steps, max_tools = config["budget"]["max_executor_steps"], config["budget"]["max_tool_calls"]
    workflow = config["workflow"]
    contract = workflow.get("state_contract")
    if contract in CURRENT_STATE_CONTRACTS:
        payload = current_payload(state, max_steps, max_tools, contract=contract)
        last = state.step_evidence[-1] if state.step_evidence else None
        payload["last_dispatch"] = {key: last[key] for key in ("role", "progress")} if last else None
        if contract == CURRENT_STATE_CONTRACT:
            payload["coordination"] = {"final_response_ready": deliverable_response(state) is not None}
        if workflow.get("routing_streaks"):
            payload["coordination"].update(state.dispatch_streaks())
        payload["allowed_actions"] = list(ACTIONS)
    else:
        payload = state.public(max_steps, max_tools, evidence_only=workflow.get("router_state") == "evidence_only")
    if uses_exact_tools(workflow):
        payload["available_tools_by_role"] = environment.available_tools_by_role(
            single_agent=workflow["method"] == "e1",
        )
    else:
        payload["available_capabilities_by_role"] = environment.available_capabilities_by_role()
    if workflow.get("evidence_handoff"):
        payload["handoff"] = handoff_view(state)
    if workflow.get("routing_review"):
        review = routing_review_view(workflow["routing_review"], state, payload)
        if review is not None:
            payload["routing_review"] = review
    if workflow.get("operation_handoff"):
        operation_payload(payload, state, for_router=True)
        if workflow.get("operation_grounding") and (clock := clock_view(state)):
            payload["observed_clock"] = clock
    return payload


def _evidence_signature(event: dict) -> str:
    value = {
        "tool": event.get("tool"),
        "arguments": event.get("arguments", {}),
        "result": event.get("result"),
    }
    raw = json.dumps(value, ensure_ascii=False, sort_keys=True, default=str).encode()
    return hashlib.sha256(raw).hexdigest()


def _is_immediate_user_question(role: str, artifact, *, direct_clarification: bool = False) -> bool:
    return bool(
        artifact.message_to_user
        and artifact.status == "needs_input"
        and (direct_clarification or role in ("clarification_specialist", "single_agent"))
    )


def _legacy_response(state: EpisodeState) -> Artifact | None:
    for artifact in reversed(state.artifacts):
        if (
            artifact.artifact_id in state.emitted_message_artifact_ids
            and artifact.status == "needs_input"
        ):
            break
        if not artifact.message_to_user:
            continue
        if artifact.artifact_id in state.emitted_message_artifact_ids:
            continue
        if artifact.producer == "clarification_specialist":
            continue
        return artifact
    return None


def _emit_final_response(state: EpisodeState, environment: OfficialEnvironment,
                         *, use_current_state: bool = False) -> dict:
    artifact = deliverable_response(state) if use_current_state else _legacy_response(state)
    if artifact is None:
        return {"response_emitted": False, "reason": "no_candidate_response"}
    environment.add_agent_message(artifact.message_to_user)
    state.emitted_message_artifact_ids.add(artifact.artifact_id)
    state.dialogue = environment.dialogue()
    return {
        "response_emitted": True,
        "source_artifact_id": artifact.artifact_id,
        "source_role": artifact.producer,
    }


def _dispatch(role: str, state: EpisodeState, environment: OfficialEnvironment,
              client, user_client, config: dict, deadline: float, *,
              single_agent_history: list[dict] | None = None, write_gate=None,
              private_note: str | None = None) -> dict:
    """Run one expert turn. ``write_gate(calls, events)`` may hold proposed writes before they run.

    It returns None to run them, or (note, final): the note is shown privately to the expert in its
    next request, and ``final`` ends its tool use. ``private_note`` starts the turn with such a note.
    """
    schemas = environment.tool_schemas(role)
    usage, audit = {}, []
    budget, workflow = config["budget"], config.get("workflow", {})
    max_steps, max_tools = budget["max_executor_steps"], budget["max_tool_calls"]
    remaining = max_tools - state.tool_calls
    per_dispatch = budget["max_tool_calls_per_dispatch"]
    if role == "single_agent" and single_agent_history is None:
        per_dispatch = remaining
    max_calls = min(remaining, per_dispatch)
    contract = workflow.get("state_contract")
    use_current_state = contract in CURRENT_STATE_CONTRACTS
    use_tool_response = contract == TOOL_RESPONSE_CONTRACT
    use_outcomes = contract == OUTCOME_STATE_CONTRACT
    operation_handoff = workflow.get("operation_handoff", False)
    grounding = workflow.get("operation_grounding", False)
    observe_repeats = workflow.get("observe_tool_repeats", False)
    observed_repeats = []
    evidence_handoff = workflow.get("evidence_handoff", False)
    direct_clarification = workflow.get("direct_clarification", False)
    exact_tools = uses_exact_tools(workflow)
    artifact_schema = OUTCOME_ARTIFACT_SCHEMA if use_outcomes else ARTIFACT_SCHEMA
    use_journal = workflow.get("executor_context") == "journal_v1"
    prompt = executor_prompt(
        role, use_outcomes=use_outcomes, allow_clarifier_blocker=evidence_handoff,
    )
    if operation_handoff:
        if role == "outcome_verifier":
            prompt = VERIFIER_CARD + "\n" + prompt[prompt.index(" You are one capability executor"):]
        prompt += OPERATION_EXECUTOR_INSTRUCTIONS
    if use_current_state:
        payload = current_payload(state, max_steps, max_tools, contract=contract)
        device_before = payload["current_state"]["device"]
        prompt += CURRENT_STATE_INSTRUCTIONS
    else:
        payload = state.executor_public(role, max_steps, max_tools, max_calls)
    if use_journal:
        # Journal mode has a separate executor view; the router projection stays independent.
        del payload["current_state"]
        del payload["recent_events"]
        if len(state.dialogue) > 16:
            initial_request = next((turn for turn in state.dialogue if turn["role"] == "user"), None)
            if initial_request is not None:
                payload["initial_user_request"] = initial_request["content"]
        payload.update(executor_continuation(state, role))
        prompt += CONTINUATION_INSTRUCTIONS
    available_tools = (
        environment.available_tools_by_role(single_agent=role == "single_agent") if exact_tools else {}
    )
    available_tool_names = frozenset(tool for tools in available_tools.values() for tool in tools)
    if use_tool_response:
        prompt += TOOL_RESPONSE_INSTRUCTIONS
    if evidence_handoff:
        prompt += EXECUTOR_INSTRUCTIONS
    if direct_clarification:
        prompt += DIRECT_CLARIFICATION_EXECUTOR
    if grounding:
        prompt = grounded_executor_prompt(role)
    messages = [
        {"role": "system", "content": prompt},
        {"role": "user", "content": json.dumps(payload, ensure_ascii=False)},
    ]
    if single_agent_history is not None:
        messages.extend(single_agent_history)
    prior_evidence = {
        _evidence_signature(event)
        for event in state.tool_events
        if not event.get("error")
    }
    prior_candidates = {
        item.message_to_user for item in state.artifacts if item.message_to_user
    }
    dialogue_before = len(state.dialogue)
    model_alias = config.get("expert_pool", {}).get(role)
    model_settings = config.get("models", {}).get(model_alias, {})
    structured = model_settings.get("structured_artifacts") is True
    artifact_failures = []
    boundary = None
    while True:
        if use_current_state:
            if audit:
                payload = current_payload(state, max_steps, max_tools, contract=contract)
            if exact_tools:
                payload["available_tools_by_role"] = available_tools
            if evidence_handoff:
                payload["handoff"] = handoff_view(state)
            payload["selected_role"] = role
            payload["budget"]["tool_calls_this_dispatch"] = 0 if boundary else max_calls - len(audit)
            if operation_handoff:
                operation_payload(payload, state)
                if grounding and (clock := clock_view(state)):
                    payload["observed_clock"] = clock
                if boundary:
                    payload["dispatch_boundary"] = boundary
            messages[1] = {"role": "user", "content": json.dumps(payload, ensure_ascii=False)}
        tools = schemas if not boundary and not artifact_failures and len(audit) < max_calls else None
        request_messages = messages
        options = {}
        if not tools:
            instructions = OUTCOME_ARTIFACT_ONLY_INSTRUCTIONS if use_outcomes else ARTIFACT_ONLY_INSTRUCTIONS
            if artifact_failures:
                instructions += " The previous response could not be parsed. Start a fresh, concise JSON object."
            request_messages = [
                {**messages[0], "content": messages[0]["content"] + instructions},
                *messages[1:],
            ]
            if structured:
                provider = model_settings.get("extra_body", {}).get("provider", {})
                options = {
                    "response_format": {
                        "type": "json_schema",
                        "json_schema": {"name": "capability_report", "strict": True, "schema": artifact_schema},
                    },
                    "extra_body": {
                        "reasoning": {"enabled": False},
                        "provider": {**provider, "require_parameters": True},
                    },
                }
        if private_note:
            request_messages = [
                {**request_messages[0], "content": request_messages[0]["content"] + PRIVATE_NOTE_INSTRUCTIONS},
                *request_messages[1:],
                {"role": "user", "content": private_note},
            ]
        response = client.call(
            request_messages,
            max_tokens=config["output_caps"]["executor"],
            deadline=deadline,
            timeout=config["requests"]["executor_timeout_seconds"],
            tools=tools,
            **options,
        )
        _add_usage(usage, response["usage"], prefix="repair_" if private_note else "")
        calls = response["tool_calls"]
        if not tools or not calls:
            try:
                if calls:
                    raise ValueError("Executor returned tool calls during artifact-only output")
                artifact = parse_artifact(
                    response["text"],
                    role,
                    artifact_id=f"artifact-{len(state.artifacts) + 1}",
                    evidence_refs=tuple(event["event_id"] for event in audit),
                    strict=structured and not tools,
                    tool_event_outcomes=(
                        {event["event_id"]: not event.get("error") and (
                            not grounding or event.get("result") not in ("None", "[]", None)
                            or event.get("mutation") or event.get("cached_from")
                        ) for event in state.tool_events}
                        if use_outcomes else None
                    ),
                    available_tool_names=available_tool_names,
                    allow_clarifier_blocker=evidence_handoff,
                )
                break
            except ValueError as exc:
                artifact_failures.append({
                    "type": type(exc).__name__,
                    "message": str(exc)[:500],
                    "artifact_only": not tools,
                    "raw_output": response["text"][:12000],
                    "finish_reason": response.get("finish_reason"),
                    "reasoning_tokens": response.get("reasoning_tokens"),
                    "usage": response["usage"],
                })
                if len(artifact_failures) == 2:
                    raise ArtifactOutputError(str(exc), artifact_failures, usage) from exc
                continue
        allowed_calls = calls[: max_calls - len(audit)]
        if write_gate and proposes_write(environment, role, allowed_calls, state, grounding=grounding):
            try:
                held = write_gate(allowed_calls, audit)
            except Exception as exc:
                exc.expert_usage = usage
                raise
            if held:
                # The proposal leaves no trace in the expert's history; only the note mentions it.
                private_note, final = held
                if final:
                    boundary = "write_withdrawn"
                continue
        private_note = None
        messages.append(response["assistant_message"])
        events = (
            (guarded_tool_call(environment, role, call, state, grounding=grounding) for call in allowed_calls)
            if operation_handoff else
            iter(environment.execute_tool_calls(role, allowed_calls, start_index=state.tool_calls))
        )
        for call, event in zip(allowed_calls, events):
            state.tool_calls += 1
            event["source_role"] = role
            if use_journal or operation_handoff:
                event["step"] = state.executor_steps + 1
            if operation_handoff:
                device = observed_device_state([*state.tool_events, event], use_tool_errors=True)
                current_boundary = dispatch_boundary(event, audit, device)
                if current_boundary in ("already_completed_write", "same_tool_result_repeated", "repeated_input_rejection"):
                    if observe_repeats:
                        observed_repeats.append({"event_id": event["event_id"], "reason": current_boundary})
                    else:
                        boundary = current_boundary
                elif role not in ("single_agent", "device_state_recovery_specialist"):
                    if current_boundary == "device_prerequisite_blocked":
                        boundary = current_boundary
                elif role == "device_state_recovery_specialist" and current_boundary == "device_setting_changed":
                    pending = pending_operation(state, device)
                    if pending and pending["prerequisite_satisfied"] and pending["tool"] not in available_tools[role]:
                        boundary = "original_operation_can_resume"
            audit.append(event)
            state.tool_events.append(event)
            if event.get("mutation"):
                state.action_ledger.append({
                    "event_id": event["event_id"],
                    "tool": event["tool"],
                    "arguments": event["arguments"],
                    "error": event.get("error"),
                    "source_role": role,
                })
            messages.append({
                "role": "tool",
                "tool_call_id": call["id"],
                "content": json.dumps(event, ensure_ascii=False, default=str),
            })
        if operation_handoff:
            # Keep tool message IDs matched even when the model proposed more than the available budget.
            for call in calls[len(allowed_calls):]:
                messages.append({
                    "role": "tool", "tool_call_id": call["id"], "content": "Tool budget exhausted; call not executed.",
                })
    if single_agent_history is not None:
        # A cap-induced break retains the tool transcript for the same agent's next turn.
        capped = not boundary and len(audit) == per_dispatch and state.tool_calls < max_tools
        single_agent_history[:] = messages[2:] if capped else []
    reply_fill = None
    if workflow.get("fill_read_reply"):
        artifact, reply_fill = fill_read_reply(
            state, artifact, client, deadline=deadline, timeout=config["requests"]["executor_timeout_seconds"],
            provider=model_settings.get("extra_body", {}).get("provider"),
        )
        if reply_fill:
            _add_usage(usage, reply_fill["usage"])
    state.artifacts.append(artifact)
    user_response = None
    message_delivery = "internal_candidate" if artifact.message_to_user else "none"
    if (
        _is_immediate_user_question(role, artifact, direct_clarification=direct_clarification)
        and (not use_outcomes or artifact.task_outcome == "needs_user")
    ):
        question = " ".join(artifact.message_to_user.casefold().split())
        repeated = operation_handoff and any(
            previous.artifact_id in state.emitted_message_artifact_ids
            and previous.status == "needs_input"
            and " ".join((previous.message_to_user or "").casefold().split()) == question
            for previous in state.artifacts[:-1]
        )
        if repeated:
            message_delivery = "duplicate_question_withheld"
        else:
            environment.add_agent_message(artifact.message_to_user)
            state.emitted_message_artifact_ids.add(artifact.artifact_id)
            message_delivery = "clarification_question"
            user_response = environment.simulate_user(user_client, config, deadline)
            _add_usage(usage, user_response["usage"], prefix="user_simulator_")
    state.dialogue = environment.dialogue()
    successful_events = [event for event in audit if not event.get("error") and not event.get("cached_from")]
    failed_events = [event for event in audit if event.get("error")]
    novel_evidence = [
        event for event in successful_events
        if _evidence_signature(event) not in prior_evidence
    ]
    successful_mutations = [
        event for event in successful_events if event.get("mutation")
    ]
    dialogue_turns_added = max(0, len(state.dialogue) - dialogue_before)
    candidate_updated = bool(
        artifact.message_to_user
        and artifact.message_to_user not in prior_candidates
    )
    environment_changed = bool(
        novel_evidence or successful_mutations or dialogue_turns_added
    )
    progress = (
        "state_changed" if environment_changed
        else "failed" if failed_events
        else "no_state_change"
    )
    execution_status = (
        "success" if environment_changed
        else "failed" if failed_events
        else "no_progress"
    )
    if use_current_state:
        device_after = observed_device_state(state.tool_events, use_tool_errors=True)
        known_value_changed = any(
            device_before[key]["value"] is not None and device_before[key]["value"] != latest["value"]
            for key, latest in device_after.items()
        )
        device_changed = known_value_changed and any(event["tool"] in DEVICE_WRITES for event in successful_mutations)
        mutation_applied = any(event["tool"] in TRANSACTION_TOOLS for event in successful_mutations)
        evidence_added = any(not event.get("mutation") for event in novel_evidence) or any(
            device_before[key]["value"] != latest["value"]
            for key, latest in device_after.items()
        )
        user_progress = has_new_user_reply(state.dialogue, dialogue_before) if use_outcomes else dialogue_turns_added
        if device_changed or mutation_applied or user_progress:
            progress, execution_status = "state_changed", "success"
        elif evidence_added:
            progress, execution_status = "evidence_added", "success"
        elif failed_events:
            progress, execution_status = "failed", "failed"
        else:
            progress, execution_status = "no_state_change", "no_progress"
        if successful_mutations or dialogue_turns_added or evidence_added or failed_events:
            pending = deliverable_response(state) if use_outcomes else None
            state.response_revision += 1
            # Additional reads or failed calls cannot add a tool to the scenario's fixed inventory.
            if (
                pending is not None
                and pending.outcome_check == "reported_tool_absent_from_scenario"
                and not (dialogue_turns_added or successful_mutations)
            ):
                state.pending_response = (state.response_revision, pending)
        terminal = (
            artifact.task_outcome in ("task_result", "system_blocker") if use_outcomes
            else artifact.status in ("complete", "infeasible")
        )
        clarifier_blocker = evidence_handoff and artifact.outcome_check == "reported_tool_absent_from_scenario"
        if (role != "clarification_specialist" or clarifier_blocker) and terminal and artifact.message_to_user:
            state.pending_response = (state.response_revision, artifact)
            state.clarification_revision = None
        if use_tool_response and artifact.status == "needs_input" and message_delivery == "internal_candidate":
            state.clarification_revision = state.response_revision
    state.step_evidence.append({
        "step": state.executor_steps + 1,
        "role": role,
        "artifact_id": artifact.artifact_id,
        "executor_reported_status": artifact.status,
        "execution_status": execution_status,
        "progress": progress,
        "state_delta": {
            "new_tool_evidence": len(novel_evidence),
            "successful_mutations": len(successful_mutations),
            "dialogue_turns_added": dialogue_turns_added,
            "candidate_response_updated": candidate_updated,
            "reported_requirements_resolved": len(artifact.resolved_requirements),
            "reported_requirements_added": len(artifact.unresolved_requirements),
        },
        "evidence_refs": [event["event_id"] for event in successful_events],
        "issue_event_refs": [event["event_id"] for event in failed_events],
        "final_response_candidate": bool(artifact.message_to_user),
        "message_delivery": message_delivery,
    })
    state.executor_steps += 1
    state.role_counts[role] = state.role_counts.get(role, 0) + 1
    return {
        "artifact": artifact.__dict__,
        "tool_calls": audit,
        "request_messages": request_messages,
        "raw_output": response["text"],
        "artifact_failures": artifact_failures,
        **({"reply_fill": reply_fill} if reply_fill else {}),
        "user_simulator_output": None if user_response is None else user_response["text"],
        "message_delivery": message_delivery,
        **({"dispatch_boundary": boundary} if boundary else {}),
        **({"observed_tool_repeats": observed_repeats} if observe_repeats else {}),
        "usage": usage,
        "resolved_model": response.get("resolved_model"),
        "finish_reason": response.get("finish_reason"),
    }


def run_episode(spec: dict, scenarios: dict, config: dict, clients: dict, policy) -> tuple[dict, dict]:
    started_at = time.monotonic()
    environment = OfficialEnvironment(scenarios, spec["task_id"])
    state = EpisodeState(
        task_id=spec["task_id"],
        categories=environment.categories,
        dialogue=environment.dialogue(),
    )
    registry = environment.validate_registry()
    if not registry["ok"]:
        raise ValueError(f"Unclassified ToolSandbox tools: {registry['unclassified_tools']}")
    # A policy that owns its whole control loop (Jev-LiteMAS) replaces the default one.
    run_from_state = getattr(policy, "run_from_state", _run_from_state)
    return run_from_state(state, environment, config, clients, policy, started_at=started_at)


def _run_from_state(state: EpisodeState, environment: OfficialEnvironment, config: dict,
                    clients: dict, policy, *, started_at: float | None = None) -> tuple[dict, dict]:
    started_at = time.monotonic() if started_at is None else started_at
    deadline = time.monotonic() + config["budget"]["wall_time_seconds"]
    usage, termination = {}, "policy_stop"
    finalization = {"response_emitted": False, "reason": "episode_did_not_stop"}
    method = config["workflow"]["method"]
    single_agent_history = [] if config["workflow"].get("single_agent_dispatch_cap") else None
    use_current_state = config["workflow"].get("state_contract") in CURRENT_STATE_CONTRACTS
    operation_handoff = config["workflow"].get("operation_handoff", False)
    if operation_handoff:
        environment.operation_pool = True
        environment.operation_grounding = config["workflow"].get("operation_grounding", False)
    rejected_stop = None
    while True:
        if time.monotonic() >= deadline:
            termination = "wall_time"
            break
        router_state = _router_payload(state, environment, config)
        if rejected_stop is not None:
            router_state["rejected_stop"] = rejected_stop
        if method == "e1":
            terminal = state.artifacts and state.artifacts[-1].status in ("complete", "infeasible")
            if operation_handoff:
                terminal = router_state["completion"] in ("reply_ready", "action_completed")
            action = "STOP" if terminal else "single_agent"
            decision = {"action": action, "valid": True, "usage": {}}
        else:
            decision = policy.select(router_state, state, deadline)
            action = decision.get("action") if decision.get("valid") else "STOP"
        _add_usage(usage, decision.get("usage", {}))
        event = {
            "step": len(state.artifacts),
            "router_state": router_state,
            "decision": decision,
            "action": action,
        }
        if action == "STOP":
            if (
                operation_handoff and decision.get("valid")
                and router_state["completion"] not in ("reply_ready", "action_completed")
                and state.executor_steps < config["budget"]["max_executor_steps"]
            ):
                event["stop_rejected"] = router_state["completion"]
                state.trajectory.append(event)
                if rejected_stop is not None:
                    termination = "stop_incomplete"
                    finalization = {"response_emitted": False, "reason": "stop_incomplete"}
                    break
                rejected_stop = router_state["completion"]
                continue
            termination = "policy_stop" if decision.get("valid") else "invalid_router_output"
            finalization = (
                _emit_final_response(state, environment, use_current_state=use_current_state)
                if decision.get("valid")
                else {"response_emitted": False, "reason": "invalid_router_output"}
            )
            state_event = {**event, "termination": True, "finalization": finalization}
            state.trajectory.append(state_event)
            break
        if state.executor_steps >= config["budget"]["max_executor_steps"]:
            event["blocked"] = "executor_budget"
            state.trajectory.append(event)
            termination = "executor_budget"
            break
        alias = config["expert_pool"][action]
        rejected_stop = None
        try:
            result = _dispatch(
                action,
                state,
                environment,
                clients[alias],
                clients[config["user_simulator_model"]],
                config,
                deadline,
                single_agent_history=single_agent_history,
            )
            event["executor"] = result
            _add_usage(usage, result["usage"])
        except Exception as exc:
            event["executor_error"] = {"type": type(exc).__name__, "message": str(exc)[:500]}
            if isinstance(exc, ArtifactOutputError):
                event["executor_error"]["artifact_failures"] = exc.failures
                _add_usage(usage, exc.usage)
            state.executor_steps += 1
            termination = "executor_error"
            state.trajectory.append(event)
            break
        state.trajectory.append(event)
    return _finish_episode(
        state, environment, config, usage, termination, finalization, started_at,
        single_agent_dispatch_cap=single_agent_history is not None,
    )


def _finish_episode(state: EpisodeState, environment: OfficialEnvironment, config: dict, usage: dict,
                    termination: str, finalization: dict, started_at: float, *,
                    single_agent_dispatch_cap: bool = False) -> tuple[dict, dict]:
    """Score the final world state and build the public and private records."""
    use_current_state = config["workflow"].get("state_contract") in CURRENT_STATE_CONTRACTS
    operation_handoff = config["workflow"].get("operation_handoff", False)
    solve_seconds = time.monotonic() - started_at
    official = environment.evaluate().as_dict()
    official["solve_seconds"] = solve_seconds
    public = {
        "task_id": state.task_id,
        "protocol": PROTOCOL,
        "termination_reason": termination,
        "solve_seconds": solve_seconds,
        "executor_steps": state.executor_steps,
        "tool_calls": state.tool_calls,
        "role_counts": state.role_counts,
        "usage": usage,
        "trajectory": state.trajectory,
        "finalization": finalization,
        **({"single_agent_dispatch_cap": config["budget"]["max_tool_calls_per_dispatch"]}
           if single_agent_dispatch_cap else {}),
        "diagnostics": {
            **({
                "reused_writes": sum(bool(event.get("cached_from")) for event in state.tool_events),
                "rejected_stops": sum("stop_rejected" in event for event in state.trajectory),
            } if operation_handoff else {}),
            "unnecessary_mutations": sum(
                1 for event in state.action_ledger if event.get("error")
            ),
            "duplicate_role_dispatches": sum(max(0, count - 1) for count in state.role_counts.values()),
            "clarification_turns": state.role_counts.get("clarification_specialist", 0),
            "tool_errors": sum(bool(event.get("error")) for event in state.tool_events),
            "clarification_messages_sent": sum(
                _is_immediate_user_question(
                    artifact.producer, artifact,
                    direct_clarification=config["workflow"].get("direct_clarification", False),
                )
                and artifact.artifact_id in state.emitted_message_artifact_ids
                for artifact in state.artifacts
            ),
            "internal_response_candidates": sum(
                bool(artifact.message_to_user)
                and artifact.artifact_id not in state.emitted_message_artifact_ids
                for artifact in state.artifacts
            ),
        },
    }
    private = {"task_id": state.task_id, "categories": list(state.categories), "metrics": official}
    if config["workflow"].get("executor_context") == "journal_v1":
        public["executor_context"] = "journal_v1"
    if use_current_state:
        public["state_contract"] = config["workflow"]["state_contract"]
        if operation_handoff:
            public["operation_handoff"] = True
            if config["workflow"].get("operation_grounding"):
                public["operation_grounding"] = True
            if config["workflow"].get("observe_tool_repeats"):
                public["observe_tool_repeats"] = True
        if config["workflow"].get("routing_streaks"):
            public["routing_streaks"] = True
        if config["workflow"].get("evidence_handoff"):
            public["evidence_handoff"] = True
        if config["workflow"].get("direct_clarification"):
            public["direct_clarification"] = True
        if config["workflow"].get("routing_review"):
            public["routing_review"] = config["workflow"]["routing_review"]
        if config["workflow"].get("fill_read_reply"):
            public["fill_read_reply"] = True
    return public, private


def _first_executor_error(public: dict) -> dict | None:
    for event in public.get("trajectory", []):
        if event.get("executor_error"):
            return event["executor_error"]
    return None


def run_episode_with_retry(spec: dict, scenarios: dict, config: dict, clients: dict,
                           policy) -> tuple[dict, dict]:
    """Run a fresh environment per attempt and return only the final attempt trace."""
    retry_config = config.get("retry", {})
    max_retries = retry_config.get("max_episode_retries", 0)
    retry_reasons = set(retry_config.get("termination_reasons", []))
    attempts: list[dict] = []
    private = {}

    for attempt_index in range(max_retries + 1):
        public, private = run_episode(spec, scenarios, config, clients, policy)
        attempts.append(public)
        if public.get("termination_reason") not in retry_reasons or attempt_index >= max_retries:
            break

    final = attempts[-1]
    combined_usage: dict[str, float] = {}
    for attempt in attempts:
        for key, value in attempt.get("usage", {}).items():
            if isinstance(value, (int, float)) and not isinstance(value, bool):
                combined_usage[key] = combined_usage.get(key, 0) + value
    final["usage"] = combined_usage
    solve_seconds = sum(attempt["solve_seconds"] for attempt in attempts)
    final["solve_seconds"] = solve_seconds
    private["metrics"]["solve_seconds"] = solve_seconds
    final["attempt_count"] = len(attempts)
    final["retry_reason"] = (
        attempts[0].get("termination_reason") if len(attempts) > 1 else None
    )
    final["first_attempt_error"] = (
        _first_executor_error(attempts[0]) if len(attempts) > 1 else None
    )
    return final, private
