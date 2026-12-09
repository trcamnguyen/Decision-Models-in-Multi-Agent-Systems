from __future__ import annotations

import unittest
from pathlib import Path
from unittest.mock import patch

from routerlab.config import (
    BudgetConfig,
    DatasetConfig,
    DecisionModelConfig,
    ModelConfig,
    ProtocolConfig,
    RunConfig,
    WorkflowConfig,
    load_config,
)
from routerlab.contracts import (
    BaseTestFeedback,
    EvaluationSnapshot,
    ModelUsage,
    RouterDecision,
    TaskSpec,
)
from routerlab.decision_models import AdapterDecision, DecisionHTTPError
from routerlab.evaluator import CodeEvaluator
from routerlab.executors import ExecutorPool, SingleAgent
from routerlab.laya_render import WordCountRenderer
from routerlab.metrics import aggregate_metrics
from routerlab.model import ReplayModelClient
from routerlab.router_view import RouterViewBuilder
from routerlab.routers import DecisionModelRouter, HeuristicRouter, ModelRouter
from routerlab.workflows import WorkflowRunner


CONFIG_DIR = Path(__file__).resolve().parents[1] / "configs"
CODE_FAIL = "def f():\n    return 0"
CODE_PASS = "def f():\n    return 1"


class FakeEvaluator(CodeEvaluator):
    def evaluate(self, task, code, *, include_plus):
        passed = "return 1" in code.source
        feedback = BaseTestFeedback(
            code_version=code.version, status="pass" if passed else "fail", passed=passed,
            passed_tests=int(passed), total_tests=1, failure_count=int(not passed),
            summary=f"Base Tests: {'pass' if passed else 'fail'}; {int(passed)}/1 passed",
        )
        return feedback, EvaluationSnapshot(
            task.task_id, code.version, passed, passed if include_plus else None,
        )


class CountingRouter:
    def __init__(self, actions):
        self.actions = list(actions)
        self.states = []

    def select(self, state):
        self.states.append(state)
        return RouterDecision(self.actions[len(self.states) - 1])


class ScriptedV7Adapter:
    def __init__(self, decisions):
        self.decisions = list(decisions)
        self.requests = []

    def decide_v7(self, request):
        self.requests.append(request)
        item = self.decisions[len(self.requests) - 1]
        if isinstance(item, Exception):
            raise item
        return item


def answer(choice, probabilities=None, refusal=False):
    return AdapterDecision(
        choice=choice, probabilities=probabilities, confidence=None,
        usage=ModelUsage(input_tokens=5), raw={"choice": choice},
        metadata={"refusal": refusal},
    )


def v7_config(*, max_steps=5, max_base=8, mask="masked", style="short") -> RunConfig:
    return RunConfig(
        run_name="v7",
        output_dir="runs",
        dataset=DatasetConfig(limit=1),
        expert_model=ModelConfig(backend="replay", checkpoint="fake"),
        budget=BudgetConfig(max_steps=max_steps, max_base_executions=max_base, max_wall_time_seconds=60),
        workflow=WorkflowConfig(method="e3", router="decision_model"),
        protocol=ProtocolConfig(
            version="v7", feedback_policy="sanitized_diagnostic_v2",
            action_mask=mask, router_option_style=style,
        ),
    )


def run(config, router, responses=(CODE_FAIL, '{"findings": ["wrong"]}', CODE_PASS), *, builder=True):
    client = ReplayModelClient(list(responses) * 4)
    view_builder = (
        RouterViewBuilder(WordCountRenderer(), option_style=config.protocol.effective_option_style,
                          budget_mode="laya_shared")
        if builder else None
    )
    return WorkflowRunner(
        config, FakeEvaluator(), ExecutorPool(client), SingleAgent(client), router,
        router_counts_model_call=True, view_builder=view_builder,
    ).run(TaskSpec("Mbpp/1", "Write f returning 1", "f"))


def router_steps(result):
    return [step for step in result.steps if step.router_decision]


class MaskedWorkflowTests(unittest.TestCase):
    def test_router_is_not_called_when_steps_run_out(self):
        router = CountingRouter(["coder", "logic_reviewer", "coder", "coder"])
        result = run(v7_config(max_steps=2), router)
        self.assertEqual(len(router.states), 2)
        self.assertEqual(result.termination_reason, "step_budget_exhausted")
        metrics = aggregate_metrics([result])
        self.assertEqual(metrics["routing"]["budget_violation_decisions"], 0)
        self.assertEqual(metrics["router_errors"]["episodes_ended_by_router_error"], 0)
        self.assertIsNotNone(result.final_code)

    def test_router_only_sees_legal_actions(self):
        router = CountingRouter(["coder", "STOP"])
        run(v7_config(), router)
        self.assertEqual(router.states[0].action_space, ("coder", "logic_reviewer", "edge_case_analyst"))
        self.assertEqual(len(router.states[1].action_space), 5)
        self.assertNotIn("repair_agent", router.states[0].view.options)
        self.assertEqual(router.states[0].to_router_payload()["legal_actions"], list(router.states[0].action_space))

    def test_illegal_choice_ends_episode_without_substitution(self):
        router = CountingRouter(["repair_agent"])
        result = run(v7_config(), router)
        self.assertEqual(result.termination_reason, "router_error:router_invalid_choice")
        self.assertEqual(result.total_steps, 0)
        step = router_steps(result)[0]
        self.assertEqual(step.metadata["error_category"], "router_invalid_choice")
        self.assertEqual(step.metadata["invalid_choice"], "repair_agent")
        self.assertFalse(step.metadata["executable"])

    def test_router_error_submits_existing_code(self):
        adapter = ScriptedV7Adapter([answer("coder"), answer("nonsense")])
        result = run(v7_config(), DecisionModelRouter(DecisionModelConfig("laya", "local"), adapter=adapter))
        self.assertEqual(result.termination_reason, "router_error:router_invalid_choice")
        self.assertIsNotNone(result.final_code)
        self.assertIsNotNone(result.final_evaluation)

    def test_heuristic_stays_inside_the_mask(self):
        result = run(
            v7_config(max_steps=6, max_base=2), HeuristicRouter(),
            responses=(CODE_FAIL, '{"findings": ["a"]}', '{"findings": ["b"]}'),
            builder=False,
        )
        for step in router_steps(result):
            self.assertIn(step.action_id, step.metadata["legal_actions"])
        self.assertEqual(result.termination_reason, "router_stop")

    def test_single_legal_action_is_forced_without_router_call(self):
        router = CountingRouter([])
        with patch("routerlab.workflows.legal_actions", side_effect=[("coder",), ("STOP",)]):
            result = run(v7_config(), router)
        self.assertEqual(router.states, [])
        steps = router_steps(result)
        self.assertTrue(all(step.metadata["forced_action"] for step in steps))
        self.assertFalse(any(step.metadata["counts_model_call"] for step in steps))
        self.assertEqual(result.termination_reason, "router_stop")

    def test_view_overflow_ends_episode_without_router_call(self):
        router = CountingRouter(["coder"])
        config = v7_config()
        client = ReplayModelClient([CODE_FAIL])
        result = WorkflowRunner(
            config, FakeEvaluator(), ExecutorPool(client), SingleAgent(client), router,
            view_builder=RouterViewBuilder(WordCountRenderer(max_len=256), option_style="short",
                                           budget_mode="laya_shared"),
        ).run(TaskSpec("Mbpp/1", "word " * 400, "f"))
        self.assertEqual(router.states, [])
        self.assertEqual(result.termination_reason, "router_error:router_input_overflow")
        self.assertFalse(router_steps(result)[0].metadata["counts_model_call"])

    def test_decision_router_requires_a_view_builder(self):
        adapter = ScriptedV7Adapter([answer("coder")])
        with self.assertRaises(ValueError):
            run(v7_config(), DecisionModelRouter(DecisionModelConfig("laya", "local"), adapter=adapter),
                builder=False)


class DecisionRouterV7Tests(unittest.TestCase):
    def router(self, decisions):
        self.adapter = ScriptedV7Adapter(decisions)
        return DecisionModelRouter(DecisionModelConfig("laya", "local"), adapter=self.adapter)

    def test_valid_decision_logs_distribution_and_view(self):
        probs = {"coder": 0.7, "logic_reviewer": 0.2, "edge_case_analyst": 0.1}
        result = run(v7_config(), self.router([answer("coder", probs), answer("STOP")]))
        first = router_steps(result)[0]
        self.assertEqual(first.metadata["probabilities"], probs)
        self.assertEqual(first.metadata["legal_actions"], ["coder", "logic_reviewer", "edge_case_analyst"])
        self.assertEqual(first.metadata["option_style"], "short")
        self.assertTrue(first.metadata["router_view_hash"])
        self.assertTrue(first.metadata["rendered_input_hash"])
        self.assertIsNone(router_steps(result)[1].metadata["probabilities"])
        self.assertEqual(result.termination_reason, "router_stop")
        request = self.adapter.requests[0]
        self.assertEqual(request.legal_actions, ("coder", "logic_reviewer", "edge_case_analyst"))

    def test_error_categories(self):
        cases = {
            "router_refusal": answer(None, refusal=True),
            "router_invalid_choice": answer(None),
            "router_distribution_invalid": answer("coder", {"coder": 0.9, "logic_reviewer": 0.9, "edge_case_analyst": 0.1}),
            "router_transport_error": DecisionHTTPError(503, "http://x", "down"),
        }
        for category, item in cases.items():
            with self.subTest(category=category):
                result = run(v7_config(), self.router([item]))
                self.assertEqual(result.termination_reason, f"router_error:{category}")
                self.assertIsNone(result.final_code)

    def test_transport_errors_leave_the_valid_denominator(self):
        ok = run(v7_config(), self.router([answer("coder"), answer("STOP")]))
        broken = run(v7_config(), self.router([DecisionHTTPError(503, "http://x", "down")]))
        metrics = aggregate_metrics([ok, broken])["router_errors"]
        self.assertEqual(metrics["by_category"]["router_transport_error"], 1)
        self.assertEqual(metrics["infrastructure_error_episodes"], 1)
        self.assertEqual(metrics["valid_episodes"], 1)

    def test_primary_metric_excludes_task_with_zero_plus_tests(self):
        from dataclasses import replace

        ok = run(v7_config(), self.router([answer("coder"), answer("STOP")]))
        skipped = replace(ok, task_id="Mbpp/793")
        metrics = aggregate_metrics([ok, skipped])["primary_metric"]
        self.assertEqual(metrics["scored_episodes"], 1)
        self.assertEqual(metrics["excluded_tasks"], ["Mbpp/793"])
        self.assertEqual(metrics["plus_passed"], int(ok.final_success))

    def test_generative_router_parses_strictly(self):
        client = ReplayModelClient(['{"action": "repair_agent"}'])
        result = run(v7_config(), ModelRouter(client))
        self.assertEqual(result.termination_reason, "router_error:router_invalid_choice")


class UnmaskedAblationTests(unittest.TestCase):
    def test_unmasked_keeps_v6_rejection_and_budget_violation(self):
        router = CountingRouter(["repair_agent", "coder", "logic_reviewer"])
        result = run(v7_config(max_steps=2, mask="unmasked"), router)
        executor = [step for step in result.steps if not step.router_decision]
        self.assertTrue(executor[0].metadata["action_rejected"])
        self.assertEqual(result.termination_reason, "suppressed_by_budget")
        self.assertTrue(router_steps(result)[-1].metadata["budget_violation"])
        self.assertEqual(len(router.states[0].action_space), 5)


class ConfigTests(unittest.TestCase):
    def test_v7_configs_load(self):
        paths = sorted(CONFIG_DIR.glob("*_v7*.yaml"))
        self.assertGreaterEqual(len(paths), 9)
        for path in paths:
            with self.subTest(config=path.name):
                config = load_config(path)
                self.assertTrue(config.protocol.is_v7)
                self.assertEqual(config.budget.max_steps, 7)
                self.assertEqual(config.budget.max_base_executions, 20)
                self.assertEqual(config.budget.max_wall_time_seconds, 900)
                self.assertIn(
                    config.expert_model.checkpoint,
                    {
                        "Qwen/Qwen2.5-Coder-7B-Instruct:featherless",  # HF router
                        "Qwen/Qwen2.5-Coder-7B-Instruct",  # Modal vLLM
                    },
                )
                self.assertEqual(config.expert_model.temperature, 0.0)
                if "_modal_" in path.name:
                    self.assertEqual(config.expert_model.base_url_env, "WORKER_BASE_URL")
                    self.assertEqual(config.expert_model.api_key_env, "WORKER_API_KEY")

    def test_v7_fields_are_rejected_on_old_protocols(self):
        from routerlab.config import validate_v7_protocol

        with self.assertRaises(ValueError):
            validate_v7_protocol(ProtocolConfig(version="v6", action_mask="masked"))
        with self.assertRaises(ValueError):
            validate_v7_protocol(ProtocolConfig(version="v7", router_option_style="tiny"))
        validate_v7_protocol(ProtocolConfig(version="v6"))

    def test_v7_defaults(self):
        protocol = ProtocolConfig(version="v7")
        self.assertEqual(protocol.effective_option_style, "short")
        self.assertTrue(protocol.masked)
        self.assertTrue(protocol.effective_stop_requires_candidate)
        self.assertEqual(protocol.effective_router_view_max_len, 1024)
        self.assertEqual(protocol.effective_laya_head_max_len, 256)
        self.assertEqual(ProtocolConfig(version="v6").effective_option_style, "full")


if __name__ == "__main__":
    unittest.main()
