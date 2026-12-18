"""Pinned official tau2 adapter. Imports tau2 lazily so offline tests work."""
from __future__ import annotations

import hashlib
import os
import subprocess
from collections import Counter
from pathlib import Path
from time import monotonic

from . import UPSTREAM_REVISION, FRAME_REVISION, BINDING_REVISION, SUBSET_SHA256
from .agent import make_agent
from .config import llm_args
from .contracts import check_inventory
from .state import NativeInputViolation, ProtocolViolation, field, reported_cost


def verify_installation():
    root_value = os.getenv("TAU2_ROOT")
    if not root_value:
        raise RuntimeError("Set TAU2_ROOT to an editable checkout of the pinned tau2-bench repository")
    root = Path(root_value).resolve()
    if not (root / "src" / "tau2").is_dir() or not (root / "data" / "tau2").is_dir():
        raise RuntimeError("TAU2_ROOT does not contain tau2 source and data")
    result = subprocess.run(["git", "-C", str(root), "rev-parse", "HEAD"], capture_output=True, text=True, check=True)
    if result.stdout.strip() != UPSTREAM_REVISION:
        raise RuntimeError(f"tau2 checkout must be pinned to {UPSTREAM_REVISION}")
    dirty = subprocess.run(["git", "-C", str(root), "diff", "--quiet", "HEAD", "--"], check=False)
    if dirty.returncode != 0:
        raise RuntimeError("Pinned upstream checkout has tracked modifications or could not be checked")
    data = root / "data"
    if os.getenv("TAU2_DATA_DIR") and Path(os.environ["TAU2_DATA_DIR"]).resolve() != data:
        raise RuntimeError("TAU2_DATA_DIR must refer to the pinned checkout's data directory")
    os.environ["TAU2_DATA_DIR"] = str(data)
    import tau2
    from importlib.metadata import version
    from tau2.utils import DATA_DIR
    if not Path(tau2.__file__).resolve().is_relative_to(root / "src" / "tau2") or Path(DATA_DIR).resolve() != data:
        raise RuntimeError("Imported tau2 is not the pinned editable checkout, or runtime data differs")
    subset = data / "tau2" / "task_subsets" / "telecom_50.json"
    if hashlib.sha256(subset.read_bytes()).hexdigest() != SUBSET_SHA256:
        raise RuntimeError("Frozen telecom subset digest differs from official release")
    return {"revision": UPSTREAM_REVISION, "version": version("tau2"), "root": str(root), "data": str(data)}


def _criteria_summary(tasks):
    counts = Counter()
    for task in tasks:
        criteria = task.evaluation_criteria
        if criteria is None:
            raise RuntimeError("Official Telecom task is missing evaluator criteria")
        for basis in criteria.reward_basis:
            counts[str(getattr(basis, "value", basis))] += 1
    return dict(counts)


class NativeRuntime:
    def __init__(self, config, manifest, output_dir):
        self.installation = verify_installation()
        from tau2.data_model.simulation import TextRunConfig
        from tau2.registry import registry
        from tau2.runner.presets import load_frame, verify_frame, resolve_configs, load_cell_language
        from tau2.runner.helpers import select_run_tasks

        self.settings = config
        self.manifest = manifest
        self._registry = registry
        # This factory ignores the upstream Task argument (IDs encode issues).
        # It receives assistant-only tools and the same public domain policy as
        # the stock half-duplex agent. No environment/task/criteria object enters
        # the executor or router.
        agent_name = "experimental:routerlab_telecom_" + config["method"]
        def factory(tools, domain_policy, llm=None, llm_args=None, **_ignored):
            return make_agent(tools, domain_policy, settings=config, llm=llm, llm_args=llm_args)
        if registry.get_agent_factory(agent_name) is not None:
            raise RuntimeError("Native runtime already registered in this process; start a new CLI invocation")
        registry.register_agent_factory(factory, name=agent_name, metadata={"solo_mode": False})

        budget = config["budget"]
        frame = load_frame("text", num_trials=1)
        verify_frame(frame, "text")
        if frame.benchmark_version != "text-v1" or frame.revision != FRAME_REVISION:
            raise RuntimeError("Unexpected native benchmark frame")
        cells = [cell for cell in frame.cells if cell.language == "en" and cell.domain == "telecom"]
        if len(cells) != 1 or cells[0].binding_revision != BINDING_REVISION or len(cells[0].canonical_task_ids) != 50:
            raise RuntimeError("Native Telecom English cell differs from locked release")
        official_ids = list(cells[0].canonical_task_ids)
        selected = [x["canonical_task_id"] for x in manifest["episodes"]]
        custom = manifest["benchmark"] == "custom"
        if custom:
            # The manifest is pinned before any CLI limit is applied.
            if selected[:50] != official_ids[:len(selected)]:
                raise RuntimeError("Main300 must begin with the frozen Telecom cell")
            for source in manifest["sources"].values():
                path = Path(self.installation["data"]) / "tau2" / source["path"]
                if hashlib.sha256(path.read_bytes()).hexdigest() != source["sha256"]:
                    raise RuntimeError(f"Main300 source changed: {path.name}")
        elif selected != [i for i in official_ids if i in set(selected)]:
            raise RuntimeError("Manifest membership/order differs from official frozen cell")
        for index, row in enumerate(manifest["episodes"], 1):
            ordinal = index if custom else official_ids.index(row["canonical_task_id"]) + 1
            expected_id = f"telecom-{ordinal:03d}"
            if row["episode_id"] != expected_id:
                raise RuntimeError("Opaque episode ID does not map to the frozen task order")
        template = TextRunConfig(
            domain="telecom", agent=agent_name, user="user_simulator", language="en",
            task_ids=selected, llm_agent=config["worker"]["checkpoint"], llm_args_agent=llm_args(config["worker"]),
            llm_user=config["user_simulator"]["checkpoint"], llm_args_user=llm_args(config["user_simulator"]),
            max_steps=budget["max_native_steps"], max_errors=budget["max_errors"], timeout=budget["wall_time_seconds"],
            seed=manifest["seed"], num_trials=1, max_concurrency=1, workers=0,
            # Preserve the strict behavior of legacy configs used by --reuse-pilot.
            enforce_communication_protocol=config.get("enforce_communication_protocol", True),
            auto_review=False, max_retries=0, hallucination_retries=0,
        )
        if custom:
            from tau2.multilingual.runtime import pin_language_artifacts
            from tau2.runner.presets import binding_revision

            # Native custom mode retains the English replacements and persona
            # metadata, while the released text preset only accepts its 50 IDs.
            self.config = template.model_copy(update={"task_split_name": "full", "benchmark": None})
            loaded = pin_language_artifacts(self.config)
            if binding_revision(loaded) != BINDING_REVISION:
                raise RuntimeError("Main300 English language binding differs from pilot")
            self._loaded = loaded
        else:
            plan = resolve_configs(frame, template, Path(output_dir), languages=["en"], domains=["telecom"])
            if len(plan.configs) != 1:
                raise RuntimeError("Expected one text-v1 cell")
            self.config = plan.configs[0]
            loaded = load_cell_language("en", "telecom", "text", canonical_tasks=False)
        self.config.validate()
        tasks = select_run_tasks(self.config, loaded)
        # select_run_tasks filters in registry order, not manifest order.
        by_id = {loaded.metadata[task.id].canonical_task_id: task for task in tasks}
        if set(by_id) != set(selected):
            raise RuntimeError("Native task mapping differs from manifest")
        self.tasks = {row["episode_id"]: by_id[row["canonical_task_id"]] for row in manifest["episodes"]}
        self.criteria = _criteria_summary(self.tasks.values())

    def check_pilot_context(self, episode_id, simulation):
        from tau2.multilingual.runtime import resolve_task

        task = self.tasks[episode_id]
        context = resolve_task(self._loaded, task, self.config.seed).model_dump(mode="json")
        # The official frame uses None for the same full registry population.
        context["task_selection"]["task_split_name"] = None
        if (simulation["seed"] != self.config.seed or simulation["task_id"] != task.id
                or simulation["language_context"] != context):
            raise ValueError(f"Pilot task, seed or caller context differs for {episode_id}")

    def build(self, episode_id):
        from tau2.runner.build import build_text_orchestrator
        orchestrator = build_text_orchestrator(self.config, self.tasks[episode_id], seed=self.manifest["seed"])
        if orchestrator.solo_mode:
            raise RuntimeError("Telecom benchmark must remain in dual-control mode")
        assistant = {tool.name for tool in orchestrator.environment.get_tools()}
        caller = {tool.name for tool in orchestrator.environment.get_user_tools()}
        check_inventory(assistant)
        if assistant & caller or {t.name for t in orchestrator.agent.tools} != assistant:
            raise RuntimeError("Native assistant/user tool isolation violated")
        return orchestrator

    def inspect(self):
        # Construct the native objects without model calls or state-changing
        # simulation actions. The live API is only called by run_episode.
        first = "telecom-115" if "telecom-115" in self.tasks else next(iter(self.tasks))
        orchestrator = self.build(first)
        return {"runtime": self.installation, "episodes": len(self.tasks),
                "reward_basis_counts": self.criteria,
                "assistant_tools": sorted(t.name for t in orchestrator.environment.get_tools()),
                "caller_tool_count": len(orchestrator.environment.get_user_tools())}

    def run_episode(self, row):
        from tau2.runner.simulation import run_simulation
        from tau2.evaluator.evaluator import EvaluationType
        from tau2.runner.build import _build_env_kwargs

        ep = row["episode_id"]
        start = monotonic()
        orchestrator = None
        simulation = None
        error = None
        try:
            orchestrator = self.build(ep)
            env_kwargs = _build_env_kwargs(self.config, orchestrator.task,
                                           language_context=orchestrator.call_context.language) or None
            simulation = run_simulation(orchestrator, evaluation_type=EvaluationType.ALL,
                                        env_kwargs=env_kwargs, canonical_tasks=False)
        except NativeInputViolation as exc:
            error = {"kind": "infrastructure_error", "type": type(exc).__name__}
        except ProtocolViolation as exc:
            error = {"kind": "protocol_failure", "type": type(exc).__name__, "message": str(exc)[:200]}
        except Exception as exc:
            # Do not turn a failed provider/runtime/evaluator call into a task
            # failure, and do not store exception strings that may contain keys.
            error = {"kind": "infrastructure_error", "type": type(exc).__name__}
            status = getattr(exc, "status_code", None) or getattr(exc, "status", None)
            if isinstance(status, int):
                error["http_status"] = status
            import traceback
            error["location"] = [f"{Path(f.filename).name}:{f.name}:{f.lineno}"
                                 for f in traceback.extract_tb(exc.__traceback__)[-5:]]
        agent = getattr(orchestrator, "agent", None)
        dispatches = getattr(agent, "dispatches", [])
        public = {"episode_id": ep, "method": self.settings["method"], "dispatches": dispatches,
                  "assistant_history": getattr(agent, "public_history", []),
                  "wall_time_seconds": monotonic() - start}
        messages = simulation.get_messages() if simulation is not None else getattr(orchestrator, "trajectory", [])
        caller = [m for m in messages if field(m, "role") == "user"]
        public["user_message_count"] = len(caller)
        public["user_tool_calls"] = sum(len(field(m, "tool_calls") or []) for m in caller)
        public["user_tokens"] = _tokens([field(m, "usage") or {} for m in caller])
        public["native_user_cost"] = _total_cost([reported_cost(m) for m in caller])
        public["native_agent_cost"] = _total_cost([d.get("worker_cost") for d in dispatches if d.get("worker_called")])
        if simulation is not None:
            public["termination_reason"] = simulation.termination_reason.value
            reward = simulation.reward_info.reward if simulation.reward_info is not None else None
            private = {"episode_id": ep, "evaluation_available": reward is not None,
                       "official_reward": reward, "passed": reward == 1.0 if reward is not None else None,
                       "native_simulation": simulation.model_dump(mode="json")}
        else:
            public["termination_reason"] = error["kind"]
            public["error"] = error
            private = {"episode_id": ep, "evaluation_available": False, "official_reward": None,
                       "passed": False if error["kind"] == "protocol_failure" else None, "error": error}
        public["worker_calls"] = sum(bool(x.get("worker_called")) for x in dispatches)
        public["router_calls"] = len(dispatches) if self.settings["method"] == "dynamic" else 0
        public["worker_tokens"] = _tokens([x.get("worker_usage", {}) for x in dispatches])
        public["router_tokens"] = _tokens([x["router_decision"].get("usage", {}) for x in dispatches])
        router_costs = [x["router_decision"].get("usage", {}).get("cost_usd") for x in dispatches]
        public["router_cost"] = _total_cost(router_costs) if self.settings["method"] == "dynamic" else 0.0
        public["assistant_tool_calls"] = sum(len(x.get("proposal", {}).get("tool_calls") or []) for x in dispatches if x.get("status") == "dispatched")
        private["canonical_task_id"] = row["canonical_task_id"]
        return public, private


def _total_cost(costs):
    return sum(costs) if costs and all(c is not None for c in costs) else None


def _tokens(usages):
    return {"input_tokens": sum(int(u.get("input_tokens", u.get("prompt_tokens", 0)) or 0) for u in usages),
            "output_tokens": sum(int(u.get("output_tokens", u.get("completion_tokens", 0)) or 0) for u in usages)}
