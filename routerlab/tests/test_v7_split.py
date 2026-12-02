from __future__ import annotations

import json
import random
import tempfile
import unittest
from pathlib import Path

from routerlab.cli import MANIFEST_DIR, check_locked_test_tasks, locked_test_task_ids


def load(name: str) -> dict:
    return json.loads((MANIFEST_DIR / name).read_text(encoding="utf-8"))


class V7SplitTests(unittest.TestCase):
    def test_dev100_and_test278_partition_the_seed42_order(self):
        full = load("mbpp_plus_full.json")
        dev = load("mbpp_plus_v7_dev100_s42.json")
        test = load("mbpp_plus_v7_test278_s42.json")
        order = sorted(full["task_ids"])
        random.Random(42).shuffle(order)
        self.assertEqual(full["task_ids"], order)  # the order v5/v6 ran in
        self.assertEqual(dev["task_ids"], order[:100])
        self.assertEqual(test["task_ids"], order[100:])
        self.assertFalse(set(dev["task_ids"]) & set(test["task_ids"]))
        self.assertEqual(len(dev["task_ids"]) + len(test["task_ids"]), 378)
        self.assertEqual({dev["dataset_hash"], test["dataset_hash"]}, {full["dataset_hash"]})
        self.assertTrue(test["locked"])
        self.assertFalse(dev["locked"])

    def test_dev_subsets_stay_inside_dev100(self):
        dev = set(load("mbpp_plus_v7_dev100_s42.json")["task_ids"])
        self.assertLessEqual(set(load("mbpp_plus_v7_dev20_s42.json")["task_ids"]), dev)
        self.assertLessEqual(set(load("mbpp_plus_pilot30_s42.json")["task_ids"]), dev)

    def test_only_the_test_split_is_locked(self):
        locked = locked_test_task_ids()
        self.assertEqual(set(locked), set(load("mbpp_plus_v7_test278_s42.json")["task_ids"]))

    def test_guard_refuses_test_tasks_unless_allowed(self):
        dev = load("mbpp_plus_v7_dev100_s42.json")["task_ids"]
        test = load("mbpp_plus_v7_test278_s42.json")["task_ids"]
        check_locked_test_tasks(dev, allow=False)
        with self.assertRaises(SystemExit):
            check_locked_test_tasks(dev + test[:1], allow=False)
        check_locked_test_tasks(test, allow=True)

    def test_guard_ignores_unlocked_manifests(self):
        with tempfile.TemporaryDirectory() as tmp:
            Path(tmp, "a.json").write_text(json.dumps({"task_ids": ["Mbpp/1"]}), encoding="utf-8")
            check_locked_test_tasks(["Mbpp/1"], allow=False, manifest_dir=Path(tmp))
            Path(tmp, "b.json").write_text(
                json.dumps({"locked": True, "task_ids": ["Mbpp/1"]}), encoding="utf-8"
            )
            with self.assertRaises(SystemExit):
                check_locked_test_tasks(["Mbpp/1"], allow=False, manifest_dir=Path(tmp))


if __name__ == "__main__":
    unittest.main()
