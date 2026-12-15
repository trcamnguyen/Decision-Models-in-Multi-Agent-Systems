import json
import io
import tempfile
import time
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from routerlab.alfworld.dataset import TASK_TYPES, census, select_pilot, validate_manifest
from routerlab.alfworld.environment import AlfredEpisode
from routerlab.alfworld.cli import _compare, load
from routerlab.alfworld.workflow import parse_worker, run_episode
from routerlab.alfworld.workflow import CONTRACT, ROLES
from routerlab.alfworld.client import ChatClient
from routerlab.config import DecisionModelConfig
from routerlab.decision_models import SystemOneHTTPAdapter, resolve_decision_model


CONFIG = {"budget": {"max_environment_steps": 3, "max_dispatches": 3,
                     "option_length": 2, "wall_time_seconds": 30},
          "worker": {"max_tokens": 100, "context_limit": 8192},
          "requests": {"worker_timeout_seconds": 5}}


class FakeEpisode:
    def __init__(self):
        self.private_won = False
        self.steps = []

    def reset(self):
        return {"observation": "Your task is to: put a mug on a table. PRIVATE_SENTINEL_NOT_HERE",
                "admissible_commands": ["take mug 1", "put mug 1 on table 1"]}

    def step(self, action):
        self.steps.append(action)
        self.private_won = len(self.steps) == 2
        return {"observation": "The command worked.",
                "admissible_commands": ["put mug 1 on table 1"]}, self.private_won


class FakeClient:
    def __init__(self, responses):
        self.responses = iter(responses)
        self.payloads = []

    def call(self, messages, **_kwargs):
        self.payloads.append(json.dumps(messages))
        return {"text": next(self.responses), "usage": {"input_tokens": 1, "output_tokens": 1}}


class FakePolicy:
    def __init__(self, choices):
        self.choices = iter(choices)
        self.states = []

    def select(self, state, deadline):
        self.states.append(json.dumps(state))
        choice = next(self.choices)
        return choice, {"valid": state["available"].get(choice, False), "usage": {}}


class AlfworldContracts(unittest.TestCase):
    def test_paired_openrouter_worker_request(self):
        configs = [load(str(Path(__file__).parents[1] / "configs" / "alfworld" / name))
                   for name in ("pilot40_single.yaml", "pilot40_jev.yaml")]
        self.assertEqual(configs[0]["worker"], configs[1]["worker"])
        for config in configs:
            with patch.dict("os.environ", {"OPENROUTER_API_KEY": "test-only"}), patch("openai.OpenAI") as api:
                api.return_value.chat.completions.create.return_value = SimpleNamespace(
                    usage=None, model="qwen/qwen3.5-9b", choices=[SimpleNamespace(
                        message=SimpleNamespace(content='{"action":"look"}', refusal=None), finish_reason="stop")])
                client = ChatClient(config["worker"], config["requests"])
                client.call([{"role": "user", "content": "look"}], max_tokens=256,
                            deadline=time.monotonic() + 10, timeout=5)
                self.assertEqual("https://openrouter.ai/api/v1", api.call_args.kwargs["base_url"])
                self.assertEqual("test-only", api.call_args.kwargs["api_key"])
                request = api.return_value.chat.completions.create.call_args.kwargs
                self.assertEqual("qwen/qwen3.5-9b", request["model"])
                self.assertEqual({"reasoning": {"enabled": False}}, request["extra_body"])

    def test_compare_requires_identical_games_and_reports_paired_wins(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            for name in ("single", "jev"):
                path = root / name
                path.mkdir()
                (path / "config.json").write_text(json.dumps({"policy": name}))
                (path / "manifest.json").write_text(json.dumps({"episodes": list(range(40))}))
                (path / "episodes.jsonl").write_text("".join(json.dumps({
                    "episode_id": str(i), "task_type": TASK_TYPES[i % 6],
                    "model_calls": 1, "environment_steps": 1}) + "\n" for i in range(40)))
                (path / "private_eval.jsonl").write_text("".join(json.dumps({
                    "episode_id": str(i), "evaluation_available": True,
                    "won": i == (0 if name == "single" else 1)}) + "\n" for i in range(40)))
            report = root / "paired.json"
            with redirect_stdout(io.StringIO()):
                self.assertEqual(0, _compare(SimpleNamespace(single=root / "single",
                                                               jev=root / "jev", output=report)))
            result = json.loads(report.read_text())
            self.assertEqual((1, 1, 38), (result["single_wins"], result["jev_wins"], result["both_fail"]))

    def test_jev_wire_has_exact_five_stable_choices(self):
        captured = []
        def transport(url, payload, headers, timeout):
            captured.append(payload)
            return {"answers": {"next_action": {"choice": "operator"}}}
        model = resolve_decision_model(DecisionModelConfig(name="jev", provider="typesafe"))
        with patch.dict("os.environ", {"TYPESAFE_API_KEY": "test-only"}):
            result = SystemOneHTTPAdapter(model, transport, contract=CONTRACT).decide({"available": {"operator": True}})
        self.assertEqual("operator", result.choice)
        self.assertEqual(ROLES + ("STOP",), tuple(captured[0]["questions"]["next_action"]["criteria"]))

    def test_census_filters_unsolvable_and_manifest_hash(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            game = root / "json_2.1.1" / "valid_seen" / "pick_and_place_simple-Test" / "trial_1"
            game.mkdir(parents=True)
            (game / "traj_data.json").write_text(json.dumps({"task_type": TASK_TYPES[0]}))
            (game / "game.tw-pddl").write_text('{"solvable":true}')
            rows = census(root)
            self.assertEqual(1, len(rows))
            manifest = {"dataset": "alfworld", "split": "valid_seen", "episodes": rows}
            validate_manifest(manifest, root)
            (game / "game.tw-pddl").write_text('{"solvable":false}')
            with self.assertRaises(ValueError):
                validate_manifest(manifest, root)

    def test_runtime_allowlist_keeps_won_private(self):
        public = AlfredEpisode._public(["A mug is here"], {
            "admissible_commands": [["take mug 1"]], "won": [True],
            "extra.gamefile": ["secret path"], "extra.expert_plan": [["take mug 1"]]})
        self.assertEqual({"observation": "A mug is here", "admissible_commands": ["take mug 1"]}, public)

    def test_balanced_manifest_selection(self):
        rows = [{"episode_id": f"{t}-{j}", "task_type": t} for t in TASK_TYPES for j in range(10)]
        selected = select_pilot(rows)
        self.assertEqual(40, len(selected["episodes"]))
        self.assertEqual({6, 7}, {sum(r["task_type"] == t for r in selected["episodes"]) for t in TASK_TYPES})
        self.assertEqual(selected, select_pilot(rows))

    def test_single_finishes_and_private_won_never_enters_payload(self):
        episode = FakeEpisode()
        client = FakeClient(['{"action":"take mug 1"}', '{"action":"put mug 1 on table 1"}'])
        result = run_episode(CONFIG, {"episode_id": "g", "task_type": TASK_TYPES[0]}, episode, client)
        self.assertEqual((True, 2, "environment_done"),
                         (result["won"], result["environment_steps"], result["termination_reason"]))
        self.assertNotIn('"won"', "".join(client.payloads))

    def test_single_yield_terminates_without_repeated_model_calls(self):
        episode = FakeEpisode()
        client = FakeClient(['{"yield":true}'])
        result = run_episode(CONFIG, {"episode_id": "g", "task_type": TASK_TYPES[0]}, episode, client)
        self.assertEqual("single_no_action", result["termination_reason"])
        self.assertEqual((0, 1), (result["environment_steps"], result["model_calls"]))
        self.assertEqual([], episode.steps)
        messages = json.loads(client.payloads[0])
        self.assertNotIn("dispatch_left", json.loads(messages[1]["content"])["budget"])
        self.assertNotIn('or {"yield":true}', messages[0]["content"])

    def test_model_failure_has_no_evaluation_result(self):
        class FailingClient:
            def call(self, messages, **kwargs):
                raise ValueError("worker_input_overflow")

        result = run_episode(CONFIG, {"episode_id": "g", "task_type": TASK_TYPES[0]},
                             FakeEpisode(), FailingClient())
        self.assertEqual("model_or_context_error", result["termination_reason"])
        self.assertIsNone(result["won"])

    def test_router_masks_diagnosis_and_invalid_action_does_not_step(self):
        episode = FakeEpisode()
        client = FakeClient(['{"action":"made up"}', '{"action":"made up"}',
                             '{"advice":"Search a different place","evidence":"invalid action"}'])
        router = FakePolicy(["operator", "grounding_diagnostician", "STOP"])
        logs = []
        result = run_episode(CONFIG, {"episode_id": "g", "task_type": TASK_TYPES[0]},
                             episode, client, router, lambda k, v: logs.append((k, v)))
        self.assertEqual(0, result["environment_steps"])
        self.assertEqual([], episode.steps)
        self.assertIn('"grounding_diagnostician": false', router.states[0])
        self.assertIn('"grounding_diagnostician": true', router.states[1])
        self.assertEqual("router_stop", result["termination_reason"])

    def test_parse_rejects_unstructured_and_analyst_action(self):
        self.assertFalse(parse_worker("take mug 1", "operator")["valid"])
        self.assertFalse(parse_worker('{"action":"take mug 1"}', "subgoal_planner")["valid"])


if __name__ == "__main__":
    unittest.main()
