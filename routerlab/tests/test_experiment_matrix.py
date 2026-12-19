"""Portable consistency checks for the published tables, without the local runs archive."""
import csv
import json
import unittest
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REPORT = ROOT / "reports/litemas_v1"


def rows(name):
    with (REPORT / (name + ".csv")).open(encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def key(r):
    return r["benchmark"], r["method"], r["router"], r.get("split", r.get("n"))


class MatrixTest(unittest.TestCase):
    def test_scores(self):
        groups = defaultdict(dict)
        for r in rows("paired"):
            g = groups[key(r)]
            self.assertNotIn(r["task"], g)
            self.assertIn(r["score"], ("0", "1"))
            g[r["task"]] = (int(r["score"]), float(r["usd"]), r["status"])
        results = rows("results")
        self.assertEqual(len(groups), len(results))
        self.assertEqual(set(groups), set(map(key, results)))
        cohorts = {}
        for r in results:
            pairs = groups[key(r)]
            self.assertEqual(len(pairs), int(r["n"]))
            self.assertEqual({v[2] for v in pairs.values()}, {r["status"]})
            passed = sum(v[0] for v in pairs.values())
            self.assertEqual(passed, int(r["passed"]))
            self.assertEqual(round(100*passed/len(pairs), 2), float(r["pct"]))
            self.assertAlmostEqual(sum(v[1] for v in pairs.values()), float(r["observed_usd"]), places=6)
            c = (r["benchmark"], r["split"])
            self.assertEqual(cohorts.setdefault(c, set(pairs)), set(pairs))
        for (b, m, r, split), pairs in groups.items():
            if b == "toolsandbox" and split == "73":
                larger = groups[b, m, r, "86" if m == "SkillOrchestra" else "129"]
                self.assertTrue(all(larger[t][:2] == v[:2] for t, v in pairs.items()))
        self.assertTrue(cohorts["toolsandbox", "73"].isdisjoint(cohorts["toolsandbox", "13"]))
        self.assertEqual(cohorts["toolsandbox", "86"],
                         cohorts["toolsandbox", "73"] | cohorts["toolsandbox", "13"])

    def test_plan(self):
        matrix = rows("matrix")
        spec = json.loads((ROOT / "configs/litemas/v1.json").read_bytes())
        self.assertEqual(len(matrix), len(set(map(key, matrix))))
        self.assertEqual(len(matrix), 51)
        existing = {key(r): r for r in rows("results") if r["status"] == "inherited"}
        for b, contract in spec["benchmarks"].items():
            data = json.loads((ROOT / contract["cohort"]).read_bytes())
            size = len(data.get("episodes", data))
            block = [r for r in matrix if r["benchmark"] == b]
            self.assertEqual(len(block), 17)
            for mode in spec["modes"]:
                self.assertEqual(len({r["router"] for r in block if r["method"] == mode}), 4)
            for r in block:
                n = 73 if b == "toolsandbox" and r["method"] == "SkillOrchestra" else size
                self.assertEqual(n, int(r["n"]))
                self.assertEqual(r["metric"], contract["metric"])
                old = existing.get(key(r))
                self.assertEqual(r["status"], "inherited" if old else "pending")
                self.assertEqual(int(r["remaining_n"]), 0 if old else n)
                for f in ("passed", "pct"):
                    self.assertEqual(r[f], old[f] if old else "")
                for resource in ("api", "gpu"):
                    self.assertEqual(float(r[f"remaining_{resource}_usd"]),
                                     0 if old else float(r[f"full_{resource}_usd"]))
        for r in rows("budget"):
            group = [x for x in matrix if r["benchmark"] in (x["benchmark"], "total")]
            self.assertEqual(int(r["pending"]), sum(int(x["remaining_n"]) for x in group))
            self.assertEqual(int(r["tasks"]), sum(int(x["n"]) for x in group))
            self.assertEqual(int(r["inherited"]), sum(x["status"] == "inherited" for x in group))
            for prefix, total, decision in [("remaining", "total", "decision_arms"),
                                            ("full", "fresh", "decision_fresh")]:
                costs = [float(x[prefix+"_api_usd"]) + float(x[prefix+"_gpu_usd"]) for x in group]
                self.assertAlmostEqual(sum(costs), float(r[total]))
                self.assertAlmostEqual(sum(v for x,v in zip(group,costs) if x["router"]), float(r[decision]))


if __name__ == "__main__":
    unittest.main()
