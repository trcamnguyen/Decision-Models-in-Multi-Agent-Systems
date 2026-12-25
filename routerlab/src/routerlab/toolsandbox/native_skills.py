"""ToolSandbox port of SkillOrchestra's mode/worker orchestration."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

from .native_bridge import EpisodeLimit, NativeEpisode, as_json
from .native_gate import model_slot


MODES = {
    "search": ("personal_context_retriever", "world_information_retriever", "outcome_verifier"),
    "act": ("device_state_recovery_specialist", "transactional_action_executor"),
    "verify": ("outcome_verifier", "personal_context_retriever", "device_state_recovery_specialist"),
    "clarify": ("clarification_specialist",),
    "answer": ("outcome_verifier",),
}
MODE_DESCRIPTIONS = {
    "search": "Read personal records, device observations or external information.",
    "act": "Change device settings or carry out the user's requested transaction.",
    "verify": "Check tool evidence and the resulting state against the request.",
    "clarify": "Ask the user for a missing prerequisite or detail.",
    "answer": "Communicate an evidence-backed outcome or blocker to the user.",
}


def load_upstream(config: dict) -> None:
    settings = config["skillorchestra"]
    root = settings["upstream"]
    if not (root / "skillorchestra" / "learning" / "pipeline.py").is_file():
        raise ValueError(f"SkillOrchestra checkout is missing at {root}")
    revision = subprocess.check_output(["git", "-C", str(root), "rev-parse", "HEAD"], text=True).strip()
    if revision != settings["upstream_revision"]:
        raise ValueError(f"SkillOrchestra revision {revision} does not match {settings['upstream_revision']}")
    if str(root) not in sys.path:
        sys.path.insert(0, str(root))


def _schema(mode: str, roles: list[str], descriptions: dict[str, str]) -> dict:
    return {
        "type": "function",
        "function": {
            "name": mode,
            "description": MODE_DESCRIPTIONS[mode] + " Workers: " + "; ".join(
                f"{role}: {descriptions[role]}" for role in roles
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "worker": {"type": "string", "enum": roles},
                    "instruction": {"type": "string", "description": "Task for the selected worker"},
                },
                "required": ["worker", "instruction"],
                "additionalProperties": False,
            },
        },
    }


def run(episode: NativeEpisode, handbook, *, intervention: tuple[str, str] | None = None) -> str:
    modes = {mode: [role for role in roles if role in episode.roles] for mode, roles in MODES.items()}
    modes = {mode: roles for mode, roles in modes.items() if roles}
    handbook_text = handbook.as_prompt() if handbook is not None else "Exploration mode. Use the workers' capabilities."
    system = (
        "You orchestrate ToolSandbox specialists using operational modes and their worker choices. "
        "At each step call exactly one mode. Use observations to infer the needed skills, then choose "
        "a worker based on competence and cost. Use answer to delegate the final response when done. "
        "Use clarify to contact the user if needed. Report concrete blockers if the request cannot be completed.\n"
        f"Cost trade-off coefficient: {episode.config['skillorchestra']['lambda_cost']}\n\n"
        f"Skill Handbook\n{handbook_text}"
    )
    history: list[dict] = []
    for index in range(episode.budget["dispatches"]):
        at_limit = index == episode.budget["dispatches"] - 1
        choices = {"answer": modes["answer"]} if at_limit else modes
        available = [_schema(mode, roles, episode.roles) for mode, roles in choices.items()]
        messages = [
            {"role": "system", "content": system},
            {"role": "user", "content": as_json({"task": episode.task, "history": history})},
        ]
        action = None
        for _ in range(2):
            response = episode.model("orchestrator", messages, tools=available)
            calls = response["tool_calls"]
            if len(calls) == 1:
                call = calls[0]
                mode, args = call["name"], call["arguments"]
                if args.get("worker") in choices.get(mode, ()) and isinstance(args.get("instruction"), str):
                    action = (mode, args["worker"], args["instruction"])
                    break
            episode.coordination.append({"kind": "invalid_mode_call", "output": response["text"], "calls": calls})
            messages.append({"role": "user", "content": "Call exactly one available mode with a listed worker and instruction."})
        if action is None:
            return "invalid_router_output"
        mode, worker, instruction = action
        selected = worker
        if intervention and intervention[0] == mode and intervention[1] in choices[mode]:
            selected = intervention[1]
            intervention = None
        episode.coordination.append({"kind": "mode", "mode": mode, "worker": selected,
                                     "proposed_worker": worker, "instruction": instruction})
        output = episode.dispatch(selected, instruction, history, final=mode == "answer")
        episode.dispatches[-1]["mode"] = mode
        history.append({"mode": mode, "worker": selected, "output": json.loads(output)})
        if mode == "answer":
            episode.finish(history[-1]["output"]["report"])
            return "executor_budget" if at_limit else "policy_stop"
    raise EpisodeLimit("executor_budget")


def collect(episode_factory, task_ids: list[str], worker_model: str) -> list[dict]:
    from skillorchestra.core.traces import ExecutionStep, ExecutionTrace, ExplorationBundle

    bundles = []
    for task_id in task_ids:
        print(f"Exploring {task_id}", flush=True)
        baseline = episode_factory(task_id)
        try:
            baseline_end = run(baseline, None)
        except EpisodeLimit as exc:
            baseline_end = str(exc)
        first_workers = {}
        for row in baseline.dispatches:
            if mode := row.get("mode"):
                first_workers.setdefault(mode, row["role"])
        trajectories = []
        baseline_result = baseline.result("skillorchestra-explore", baseline_end)
        for mode, first_worker in first_workers.items():
            for role in (candidate for candidate in MODES[mode] if candidate in baseline.roles):
                if role == first_worker:
                    episode, termination = baseline, baseline_end
                    public, private = baseline_result
                else:
                    episode = episode_factory(task_id)
                    try:
                        termination = run(episode, None, intervention=(mode, role))
                    except EpisodeLimit as exc:
                        termination = str(exc)
                    public, private = episode.result("skillorchestra-explore", termination)
                if not any(row.get("mode") == mode for row in episode.dispatches):
                    continue
                steps = [ExecutionStep(
                    step_idx=index, mode=row.get("mode", ""), agent_id=row["role"], model_name=worker_model,
                    tools_used=[event["tool"] for event in row["observations"] if "tool" in event],
                    input_text=row["instruction"], output_text=row.get("report", ""),
                    observation=as_json(row["observations"]), cost_usd=row["usage"].get("cost_usd", 0),
                    prompt_tokens=row["usage"].get("input_tokens", 0),
                    completion_tokens=row["usage"].get("output_tokens", 0),
                ) for index, row in enumerate(episode.dispatches)]
                trajectories.append(ExecutionTrace(
                    query_id=task_id, query=episode.task, steps=steps, final_answer=episode.final_answer,
                    task_success=private["metrics"]["similarity"] == 1.0,
                    total_cost_usd=public["usage"].get("cost_usd", 0), varied_mode=mode, varied_agent_id=role,
                    metadata={"metrics": private["metrics"], "termination": termination},
                ))
        if trajectories:
            bundles.append(ExplorationBundle(query_id=task_id, query=baseline.task, trajectories=trajectories).to_dict())
    return bundles


def learn(config: dict, rows: list[dict], output: Path, *, refinement_rounds: int = 3) -> None:
    from skillorchestra.core.traces import ExplorationBundle
    from skillorchestra.learning.discoverer import SkillDiscoverer
    from skillorchestra.learning.pipeline import LearningConfig, LearningPipeline
    from skillorchestra.learning.refiner import MergeOutput
    from skillorchestra.llm.client import LLMClient

    if len(rows) < 2:
        raise ValueError("SkillOrchestra learning requires traces for at least two distinct development tasks")

    class ToolSandboxDiscoverer(SkillDiscoverer):
        def _build_discovery_prompt(self, bundles, mode, handbook, use_agent_orchestration):
            prompt = super()._build_discovery_prompt(bundles, mode, handbook, use_agent_orchestration)
            _, heading, examples = prompt.partition("## Sample Problems")
            guidance = (
                "Discover skills from ToolSandbox development episodes. "
                f"Focus on the {mode} stage. {MODE_DESCRIPTIONS[mode]}\n\n"
            )
            return guidance + heading + examples.replace('"search|code|answer"', f'"{mode}"')

    class NullableMergeOutput(MergeOutput):
        alternative_explanation: str | None = None

    class ToolSandboxLearningClient(LLMClient):
        def _call_with_retry(self, *args, **kwargs):
            with model_slot():
                return super()._call_with_retry(*args, **kwargs)

        def complete_structured(self, prompt, response_model, **kwargs):
            if response_model is not MergeOutput:
                return super().complete_structured(prompt, response_model, **kwargs)
            value = super().complete_structured(prompt, NullableMergeOutput, **kwargs)
            normalized = value.model_dump()
            normalized["alternative_explanation"] = value.alternative_explanation or ""
            return MergeOutput.model_validate(normalized)

    settings = config["models"]["orchestrator"]
    model = settings["checkpoint"]
    client = ToolSandboxLearningClient(model=model, provider="custom", api_key=os.environ[settings["api_key_env"]],
                                       base_url=settings["base_url"])
    learner = LearningPipeline(llm=client, config=LearningConfig(
        discovery_prompt_type="agent_orchestration", learning_llm_model=model, router_model=model,
        lambda_c=config["skillorchestra"]["lambda_cost"], use_full_router_eval=False,
        max_refinement_rounds=refinement_rounds,
        output_dir=str(output.parent / f"{output.stem}-learning"),
    ))
    learner.discoverer = ToolSandboxDiscoverer(llm=client, max_pairs_per_prompt=learner.config.max_pairs_per_prompt)
    result = learner.run([ExplorationBundle.from_dict(row) for row in rows])
    if not result.handbook.skills:
        raise ValueError("Skill discovery returned no skills. Check contrastive coverage of the development traces.")
    result.handbook.learning_stats["toolsandbox_fit_ids"] = sorted(row["query_id"] for row in rows)
    result.handbook.learning_stats["toolsandbox_refinement_rounds_requested"] = refinement_rounds
    result.handbook.save(output)


def select(config: dict, handbook, episode_factory, task_ids: list[str], output: Path) -> list[dict]:
    from skillorchestra.selection.candidates import generate_candidates
    from skillorchestra.selection.pareto import EvaluationResult, select_pareto_optimal_live

    candidates = generate_candidates(handbook, include_ablations=False)
    results = []
    for candidate in candidates:
        successes, total_cost = 0, 0.0
        for task_id in task_ids:
            episode = episode_factory(task_id)
            try:
                termination = run(episode, candidate.handbook)
            except EpisodeLimit as exc:
                termination = str(exc)
            public, private = episode.result("skillorchestra-validation", termination)
            successes += private["metrics"]["similarity"] == 1.0
            total_cost += public["usage"].get("cost_usd", 0)
        results.append(EvaluationResult(
            name=candidate.name, accuracy=successes / len(task_ids), avg_cost=total_cost / len(task_ids),
            num_skills=candidate.handbook.num_skills, granularity=candidate.granularity,
        ))
    best, scores = select_pareto_optimal_live(candidates, results, config["skillorchestra"]["lambda_cost"])
    best.handbook.learning_stats["toolsandbox_selection_ids"] = sorted(task_ids)
    best.handbook.save(output)
    return [score.to_dict() for score in scores]
