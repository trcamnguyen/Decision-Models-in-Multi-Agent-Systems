"""Regression snapshot: v5/v6 behaviour must not change when v7 is added.

The snapshot in ``fixtures/regression_v5_v6_snapshot.json`` was recorded on the
routerlab code imported from ``mbpp_dynamic_routing@4fae54e`` before any v7 edit.
Set ``ROUTERLAB_UPDATE_SNAPSHOT=1`` only to re-record it deliberately.
"""

from __future__ import annotations

import json
import os
import unittest
from pathlib import Path

from routerlab.config import (
    BudgetConfig,
    DatasetConfig,
    DecisionModelConfig,
    ModelConfig,
    ProtocolConfig,
    RunConfig,
    WorkflowConfig,
)
from routerlab.contracts import (
    BaseTestFeedback,
    EvaluationSnapshot,
    ModelUsage,
    RouterDecision,
    TaskSpec,
)
from routerlab.decision_models import AdapterDecision
from routerlab.evaluator import CodeEvaluator
from routerlab.executors import ExecutorPool, SingleAgent
from routerlab.metrics import aggregate_metrics
from routerlab.model import ReplayModelClient
from routerlab.routers import DecisionModelRouter, HeuristicRouter
from routerlab.workflows import WorkflowRunner


SNAPSHOT = Path(__file__).parent / "fixtures" / "regression_v5_v6_snapshot.json"
VOLATILE_KEYS = {"latency_ms", "mean_wall_time_ms", "wall_time_ms", "remaining_wall_time_ms"}


class FakeEvaluator(CodeEvaluator):
    def evaluate(self, task, code, *, include_plus):
        passed = "return 1" in code.source
        feedback = BaseTestFeedback(
            code_version=code.version,
            status="pass" if passed else "fail",
            passed=passed,
            passed_tests=int(passed),
            total_tests=1,
            failure_count=int(not passed),
            summary="public diagnostic",
        )
        return feedback, EvaluationSnapshot(
            task_id=task.task_id,
            code_version=code.version,
            base_passed=passed,
            plus_passed=passed if include_plus else None,
            base_passed_tests=int(passed),
            base_total_tests=1,
            plus_passed_tests=int(passed) if include_plus else None,
            plus_total_tests=1 if include_plus else None,
        )


class QueueRouter:
    def __init__(self, actions):
        self.actions = iter(actions)

    def select(self, state):
        return RouterDecision(next(self.actions))


class ScriptedAdapter:
    def __init__(self, choices):
        self.choices = iter(choices)

    def decide(self, state):
        choice = next(self.choices)
        return AdapterDecision(
            choice=choice,
            probabilities=None,
            confidence=None,
            usage=ModelUsage(input_tokens=3),
            raw={"choice": choice},
        )


def _config(version: str, *, max_steps: int, router: str = "heuristic") -> RunConfig:
    protocol = (
        ProtocolConfig(version="v6", feedback_policy="sanitized_diagnostic_v2")
        if version == "v6"
        else ProtocolConfig()
    )
    return RunConfig(
        run_name="regression",
        output_dir="runs",
        dataset=DatasetConfig(limit=1),
        expert_model=ModelConfig(backend="replay", checkpoint="fake"),
        budget=BudgetConfig(
            max_steps=max_steps, max_base_executions=8, max_wall_time_seconds=60
        ),
        workflow=WorkflowConfig(method="e3", fixed_rounds=1, router=router),
        protocol=protocol,
    )


RESPONSES = [
    "def f():\n    return 0",
    '{"findings": ["wrong result"]}',
    '{"findings": ["check boundary"]}',
    "def f():\n    return 1",
] + ["def f():\n    return 1"] * 6

SCENARIOS = {
    "heuristic": (lambda: HeuristicRouter(), 7),
    "repair_before_code": (lambda: QueueRouter(["repair_agent", "coder", "STOP"]), 5),
    "zero_step_violation": (lambda: QueueRouter(["coder", "logic_reviewer", "coder"]), 2),
    "stop_before_code": (lambda: QueueRouter(["STOP"]), 5),
    "invalid_choice_becomes_stop": (
        lambda: DecisionModelRouter(
            DecisionModelConfig(name="laya", provider="local"),
            adapter=ScriptedAdapter(["coder", "nonsense"]),
        ),
        5,
    ),
}


def _scrub(value):
    if isinstance(value, dict):
        return {k: _scrub(v) for k, v in value.items() if k not in VOLATILE_KEYS}
    if isinstance(value, list):
        return [_scrub(v) for v in value]
    return value


def run_scenarios() -> dict:
    task = TaskSpec("Mbpp/1", "Write f", "f")
    snapshot: dict = {}
    for version in ("v5", "v6"):
        for name, (make_router, max_steps) in SCENARIOS.items():
            client = ReplayModelClient(list(RESPONSES))
            result = WorkflowRunner(
                _config(version, max_steps=max_steps),
                FakeEvaluator(),
                ExecutorPool(client),
                SingleAgent(client),
                make_router(),
                router_counts_model_call=True,
            ).run(task)
            steps = [
                {
                    "action_id": step.action_id,
                    "router_decision": step.router_decision,
                    "valid": step.metadata.get("valid"),
                    "executable": step.metadata.get("executable"),
                    "budget_violation": step.metadata.get("budget_violation"),
                    "non_execution_reason": step.metadata.get("non_execution_reason"),
                    "status": step.metadata.get("status"),
                    "code_version_after": step.code_version_after,
                }
                for step in result.steps
            ]
            snapshot[f"{version}/{name}"] = {
                "steps": steps,
                "termination_reason": result.termination_reason,
                "total_steps": result.total_steps,
                "total_model_calls": result.total_model_calls,
                "total_base_executions": result.total_base_executions,
                "metrics": _scrub(aggregate_metrics([result])),
            }
    return json.loads(json.dumps(snapshot, sort_keys=True))


class RegressionSnapshotTests(unittest.TestCase):
    def test_v5_v6_behaviour_matches_pre_v7_snapshot(self):
        actual = run_scenarios()
        if os.getenv("ROUTERLAB_UPDATE_SNAPSHOT") == "1":
            SNAPSHOT.parent.mkdir(parents=True, exist_ok=True)
            SNAPSHOT.write_text(
                json.dumps(actual, indent=2, sort_keys=True) + "\n", encoding="utf-8"
            )
        expected = json.loads(SNAPSHOT.read_text(encoding="utf-8"))
        self.assertEqual(sorted(actual), sorted(expected))
        for key in expected:
            with self.subTest(scenario=key):
                self.assertEqual(actual[key], expected[key])


if __name__ == "__main__":
    unittest.main()
