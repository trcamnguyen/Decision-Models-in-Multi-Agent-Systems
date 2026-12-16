"""Paired, scenario-clustered inference for the official ToolSandbox router table."""

import argparse
import csv
import json
from pathlib import Path
import re

import numpy as np


RESULTS = Path(__file__).resolve().parents[1] / "docs/results/toolsandbox_official"
TYPED = ("clef2", "gemini", "jev", "jev114", "liquid", "luna", "mammoth", "pplx", "nemotron")
GENERATIVE = ("deepseek", "gemini38", "luna_json", "qwen4")
SINGLE = ("single_cap7",)
ALL = TYPED + GENERATIVE
CONTRASTS = {"all_vs_single": (ALL, SINGLE), "typed_vs_single": (TYPED, SINGLE),
             "generative_vs_single": (GENERATIVE, SINGLE), "typed_vs_generative": (TYPED, GENERATIVE)}
METRICS = ("etp", "similarity", "solve_seconds")
FIELDS = (*METRICS, "executor_steps", "tool_calls", "executor_tokens", "router_tokens", "cost_usd")
SEED, DRAWS, BLOCK = 42, 300000, 10000
VARIANTS = re.compile(r"_(?:alt|implicit|canonicalize|insufficient_information|multiple_user_turn|"
                      r"low_battery_mode|wifi_off|cellular_off)(?=_|$)")


def holm(results):
    adjusted = 0.0
    for index, result in enumerate(sorted(results, key=lambda record: record["p_two_sided"])):
        adjusted = max(adjusted, min(1.0, (len(results) - index) * result["p_two_sided"]))
        result["p_holm"] = adjusted


def paired_inference(differences, families):
    names, ids = np.unique(families, return_inverse=True)
    n_clusters = len(names)
    sizes = np.bincount(ids)
    sums = np.stack([np.bincount(ids, weights=col) for col in differences.T], axis=1)
    means = sums.sum(axis=0) / sizes.sum()
    extremes = np.zeros(len(means), dtype=int)
    bootstrap = np.empty((DRAWS, len(means)))
    sign_rng, boot_rng = np.random.default_rng(SEED), np.random.default_rng(SEED + 1)
    for start in range(0, DRAWS, BLOCK):
        count = min(BLOCK, DRAWS - start)
        signs = sign_rng.integers(0, 2, (count, n_clusters), dtype=np.int8) * 2 - 1
        permuted = signs @ sums / sizes.sum()
        extremes += np.count_nonzero(np.abs(permuted) >= np.abs(means) - 1e-12, axis=0)
        draw = boot_rng.multinomial(n_clusters, np.full(n_clusters, 1 / n_clusters), size=count)
        bootstrap[start:start + count] = (draw @ sums) / (draw @ sizes)[:, None]
    intervals = np.quantile(bootstrap, (0.025, 0.975), axis=0).T
    return [{"delta": float(mean), "ci95": ci.tolist(), "p_two_sided": (int(extreme) + 1) / (DRAWS + 1)}
            for mean, ci, extreme in zip(means, intervals, extremes)]


def read_audit(path):
    records = {}
    with path.open(encoding="utf-8-sig", newline="") as handle:
        for row in csv.DictReader(handle):
            if row["method"] not in SINGLE + ALL:
                continue
            key = row["method"], row["task_id"]
            if key in records or row["etp"] not in {"True", "False"}:
                raise ValueError(f"Duplicate or unscored observation: {key}")
            records[key] = row
    tasks = sorted(task for method, task in records if method in SINGLE)
    if len(tasks) != 129 or len(records) != 129 * len(SINGLE + ALL):
        raise ValueError("Expected the same 129 tasks for all 14 shared-harness methods")
    data = {field: {method: np.array([
        float(records[method, task][field] == "True") if field == "etp" else float(records[method, task][field])
        for task in tasks]) for method in SINGLE + ALL} for field in FIELDS}
    groups = np.array([records[SINGLE[0], task]["group"] for task in tasks])
    return tasks, data, groups


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--audit", type=Path, default=RESULTS / "audit-with-baselines.csv")
    parser.add_argument("--maps-task-ids", type=Path, default=RESULTS / "maps-task-ids.json")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    tasks, data, groups = read_audit(args.audit)
    families = np.array([VARIANTS.sub("", task) for task in tasks])
    if len(set(families)) != 47:
        raise ValueError("Expected 47 scenario families")
    maps = set(json.loads(args.maps_task_ids.read_text(encoding="utf-8"))["task_ids"])
    if len(maps) != 18 or not maps <= set(tasks):
        raise ValueError("Expected 18 Maps-eligible tasks within the shared inventory")
    no_maps = np.array([task not in maps for task in tasks])
    all_pass = np.all([data["etp"][method] == 1 for method in SINGLE + ALL], axis=0)

    def pooled(field, methods):
        return np.mean([data[field][method] for method in methods], axis=0)

    def tests(contrasts, metrics, scope):
        keys = [(name, metric) for name in contrasts for metric in metrics]
        diffs = np.stack([pooled(metric, contrasts[name][0]) - pooled(metric, contrasts[name][1])
                          for name, metric in keys], axis=1)[scope]
        raw = paired_inference(diffs, families[scope])
        result = {name: {} for name in contrasts}
        for (name, metric), metric_result in zip(keys, raw):
            result[name][metric] = metric_result
        return result

    full = np.full(len(tasks), True)
    primary = tests(CONTRASTS, METRICS, full)
    for metric in METRICS:
        holm([primary[contrast][metric] for contrast in CONTRASTS])
    individual = tests({m: ((m,), SINGLE) for m in ALL}, METRICS, full)
    for metric in METRICS:
        holm([individual[method][metric] for method in ALL])
    by_group = {}
    for group in sorted(set(groups)):
        group_test = tests({"all_vs_single": CONTRASTS["all_vs_single"]}, ("etp",), groups == group)
        by_group[group] = group_test["all_vs_single"]["etp"]
    holm(list(by_group.values()))
    descriptives = {
        name: {field: float(pooled(field, methods).mean()) for field in FIELDS}
        for name, methods in {"single": SINGLE, "all_routers": ALL, "typed": TYPED, "generative": GENERATIVE}.items()
    }
    results = {"tasks": len(tasks), "clusters": len(set(families)), "draws": DRAWS, "seed": SEED,
               "typed": TYPED, "generative": GENERATIVE, "group_tests": primary,
               "single_router_tests": individual, "descriptives": descriptives, "etp_by_task_group": by_group,
               "no_maps": {"tasks": int(no_maps.sum()), "clusters": len(set(families[no_maps])),
                           "tests": tests(CONTRASTS, ("etp", "solve_seconds"), no_maps)},
               "common_pass_latency": {"tasks": int(all_pass.sum()), "clusters": len(set(families[all_pass])),
                                       "tests": tests(CONTRASTS, ("solve_seconds",), all_pass)},
               "task_families": dict(zip(tasks, families.tolist()))}
    path = args.output
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(results, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(path)


if __name__ == "__main__":
    main()
