from __future__ import annotations

import json
import sys
import tempfile
import unittest
from dataclasses import asdict, replace
from pathlib import Path

from routerlab.cli import _load_existing_results
from routerlab.contracts import TaskSpec
from routerlab.executors import ExecutorPool, SingleAgent
from routerlab.laya_render import WordCountRenderer
from routerlab.metrics import aggregate_metrics
from routerlab.model import ReplayModelClient
from routerlab.router_view import RouterViewBuilder
from routerlab.runlog import RunLogger
from routerlab.workflows import WorkflowRunner

from test_workflows_v7 import CODE_FAIL, CODE_PASS, CountingRouter, FakeEvaluator, v7_config

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import shards  # noqa: E402


TASKS = [f"Mbpp/{n}" for n in (11, 12, 13, 14, 15)]


def make_run(run_dir: Path, task_ids: list[str], manifest: str | None = None) -> list:
    config = v7_config()
    config = replace(config, dataset=replace(config.dataset, manifest=manifest, limit=None))
    run_dir.mkdir(parents=True)
    (run_dir / "config.json").write_text(json.dumps(asdict(config)), encoding="utf-8")
    logger = RunLogger(run_dir)
    results = []
    for task_id in task_ids:
        # Mbpp/13 ends with a router error, the others with STOP after one coder step.
        actions = ["repair_agent"] if task_id == "Mbpp/13" else ["coder", "STOP"]
        client = ReplayModelClient([CODE_PASS if task_id != "Mbpp/12" else CODE_FAIL])
        result = WorkflowRunner(
            config, FakeEvaluator(), ExecutorPool(client), SingleAgent(client),
            CountingRouter(actions), router_counts_model_call=True,
            view_builder=RouterViewBuilder(WordCountRenderer(), option_style="short", budget_mode="laya_shared"),
        ).run(TaskSpec(task_id, "Write f returning 1", "f"))
        logger.log_episode(result)
        results.append(result)
    return results


class ShardTests(unittest.TestCase):
    def test_round_robin_split_covers_manifest_once(self):
        manifest = {"dataset_hash": "h", "task_ids": [f"Mbpp/{i}" for i in range(10)]}
        parts = shards.shard_manifests(manifest, 3)
        ids = [task for part in parts for task in part["task_ids"]]
        self.assertEqual(sorted(ids), sorted(manifest["task_ids"]))
        self.assertEqual([len(p["task_ids"]) for p in parts], [4, 3, 3])
        self.assertEqual(parts[0]["task_ids"][:2], ["Mbpp/0", "Mbpp/3"])

    def test_reloaded_v7_results_keep_v7_metrics(self):
        with tempfile.TemporaryDirectory() as tmp:
            original = make_run(Path(tmp, "run"), TASKS)
            reloaded = _load_existing_results(Path(tmp, "run"))
            self.assertEqual(
                aggregate_metrics(reloaded)["router_errors"],
                aggregate_metrics(original)["router_errors"],
            )

    def test_merge_equals_single_run_metrics(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            manifest_path = root / "manifest.json"
            manifest_path.write_text(json.dumps({"dataset_hash": "h", "task_ids": TASKS}), encoding="utf-8")
            single = make_run(root / "single", TASKS)
            parts = shards.shard_manifests({"dataset_hash": "h", "task_ids": TASKS}, 2)
            for index, part in enumerate(parts, start=1):
                make_run(root / f"shard{index}", part["task_ids"], manifest=f"shard{index}.json")
            code = shards.main([
                "merge", "--manifest", str(manifest_path), "--out", str(root / "merged"),
                str(root / "shard1"), str(root / "shard2"),
            ])
            self.assertEqual(code, 0)
            merged = json.loads((root / "merged" / "metrics.json").read_text(encoding="utf-8"))
            expected = json.loads(json.dumps(aggregate_metrics(single)))
            for volatile in ("mean_wall_time_ms",):
                merged["efficiency"].pop(volatile)
                expected["efficiency"].pop(volatile)
            self.assertEqual(merged, expected)
            self.assertEqual(merged["router_errors"]["by_category"]["router_invalid_choice"], 1)
            rows = (root / "merged" / "public_trace.jsonl").read_text(encoding="utf-8").splitlines()
            self.assertEqual([json.loads(r)["task_id"] for r in rows], TASKS)
            self.assertTrue((root / "merged" / "episodes" / "Mbpp_13" / "decisions.jsonl").exists())

    def test_merge_rejects_duplicate_tasks(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            manifest_path = root / "manifest.json"
            manifest_path.write_text(json.dumps({"dataset_hash": "h", "task_ids": TASKS[:2]}), encoding="utf-8")
            make_run(root / "a", TASKS[:2])
            make_run(root / "b", TASKS[1:2])
            with self.assertRaises(SystemExit):
                shards.main(["merge", "--manifest", str(manifest_path), "--out", str(root / "m"),
                             str(root / "a"), str(root / "b")])


if __name__ == "__main__":
    unittest.main()
