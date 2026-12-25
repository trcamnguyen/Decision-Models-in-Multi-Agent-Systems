"""Freeze family-disjoint development and validation manifests for the policy study."""

import argparse
import json
import random
import re
from collections import defaultdict
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
GROUPS = ("state_change", "factual_answer", "insufficient_information")
VARIANTS = re.compile(
    r"_(alt|multiple_user_turn|canonicalize|implicit|wifi_off|low_battery_mode|insufficient_information)(?=_|$)"
)


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def family(task):
    return VARIANTS.sub("", task)


def choose(tasks, n, rng):
    buckets = defaultdict(list)
    for task in sorted(tasks):
        buckets[family(task)].append(task)
    keys = sorted(buckets)
    rng.shuffle(keys)
    for bucket in buckets.values():
        rng.shuffle(bucket)
    result = []
    while len(result) < n:
        added = [buckets[key].pop() for key in keys if buckets[key]]
        if not added:
            raise ValueError(f"Only {len(result)} eligible tasks for target of {n}")
        result.extend(added)
    return result[:n]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args()
    runs = ROOT / "runs"
    pilot = read(runs / "freeze-ts-handoff-pilot30-20261215/freeze.json")["cohort"]
    holdout = read(runs / "freeze-ts-forks12-pplx-20261215/manifests/holdout_sources.json")["episodes"]
    gold = read(runs / "freeze-ts-v2-20261215/analysis/gold.json")
    source = read(ROOT / "manifests/toolsandbox_inventory_s42.json")
    episodes = {episode["task_id"]: episode for episode in source["episodes"]}
    previous_tasks = set(pilot) | {episode["task_id"] for episode in holdout}
    previous_families = {family(task) for task in previous_tasks}
    rng = random.Random(142)
    validation = {}
    for group in GROUPS:
        eligible = [task for task, spec in gold.items()
                    if spec["group"] == group and family(task) not in previous_families]
        validation.update(dict.fromkeys(choose(eligible, 8, rng), group))
    validation_families = {family(task) for task in validation}
    development = {}
    for group in GROUPS:
        eligible = [task for task, spec in gold.items() if spec["group"] == group
                    and task not in previous_tasks and family(task) not in validation_families]
        development.update(dict.fromkeys(choose(eligible, 6, rng), group))
    args.out.mkdir(parents=True, exist_ok=True)
    for name, cohort in (("development", development), ("validation", validation)):
        manifest = {**source, "episodes": [episodes[task] for task in sorted(cohort)]}
        (args.out / f"policy_{name}_s42.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    freeze = {
        "sampling_seed": 142, "scenario_seed": 42,
        "development": development, "validation": validation,
        "validation_family_overlap": sorted(validation_families & (previous_families | {family(t) for t in development})),
        "selection_inputs": "task IDs and frozen rubric groups, without scores",
        "advance_vs_handoff": "at least two more ETP with spend <=110%, or no loss of ETP with at least 10% less spend",
        "advance_vs_e1": "at least three more ETP with spend <=110%, or at most one fewer pass with at least 25% lower spend",
    }
    (args.out.parent / "study_plan.json").write_text(json.dumps(freeze, indent=2), encoding="utf-8")
    print(json.dumps({k: len(freeze[k]) for k in ("development", "validation", "validation_family_overlap")}))


if __name__ == "__main__":
    main()
