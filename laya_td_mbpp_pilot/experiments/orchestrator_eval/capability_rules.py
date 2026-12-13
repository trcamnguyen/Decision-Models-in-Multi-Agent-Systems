"""Rule routers R1-R3 (offline, no model call): the same dev information as the capability cards, without a model.

  R1 (t1-devstats)  always the worker with most dev tasks solved
  R2 (t1-devcat)    the worker with most dev tasks of the task's category solved
  R3 (t1-devknn)    the worker that solved most of the k neighbours
Ties: R1 by pool order; R2 and R3 by the R1 ranking among the tied workers (configs/capability_cards.yaml).

Usage:  python capability_rules.py [--split test]
Writes results/<split>/per_task_capability_rules.csv (same columns as per_task_test.csv). Test needs tag capcards-frozen.
"""
from __future__ import annotations

import argparse
import csv

import capability
import data
import metrics
import run

RULES = {"R1": "t1-devstats", "R2": "t1-devcat", "R3": "t1-devknn"}
FIELDS = ["config", "task_id", "choice", "invalid", "pass", "error_type", "retries", "prob_chosen", "r_in", "r_out", "r_in_laya",
          "r_m8_in", "r_m8_out", "r_latency", "r_usd", "w_in", "w_out", "w_m8_in", "w_m8_out", "w_latency", "w_usd"]


def ranking() -> list[str]:
    """Workers by dev tasks solved, best first; equal -> pool order (sort is stable)."""
    return sorted(data.pool(), key=lambda w: -capability.dev_stats()[w][0])


def choose(rule: str, task_id: str) -> str:
    if rule == "R1":
        score = {w: 0 for w in data.pool()}
    elif rule == "R2":
        cat = capability.category_of(task_id)
        score = {w: capability.category_table()[cat, w][0] for w in data.pool()}
    elif rule == "R3":
        near = capability.dev_neighbors(task_id, capability.config()["knn_k"])
        score = {w: sum(w in capability.solved_by(t) for t in near) for w in data.pool()}
    else:
        raise ValueError(rule)
    return max(ranking(), key=lambda w: score[w])            # max keeps the first of the tied = R1 ranking


def rows(split: str) -> list[dict]:
    _, pricing, speed = metrics.load_context()
    out = []
    for rule in RULES:
        for t in data.split_ids()[split]:
            w = choose(rule, t)
            out.append({"config": rule, "task_id": t, "choice": w, "invalid": 0, "pass": data.matrix()[t]["pass"][w],
                        "error_type": "", "retries": 0, "prob_chosen": None, "r_in": 0, "r_out": 0, "r_in_laya": 0, "r_m8_in": 0,
                        "r_m8_out": 0, "r_latency": 0.0, "r_usd": 0.0, **metrics.worker_cost(t, w, speed, pricing)})
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--split", choices=data.SPLITS, default="test")
    args = ap.parse_args()
    if args.split == "test":
        run.require_capcards_frozen()
    table = rows(args.split)
    with (data.RESULTS / args.split / "per_task_capability_rules.csv").open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, FIELDS, lineterminator="\n")
        writer.writeheader()
        writer.writerows(table)
    for rule in RULES:
        sel = [r for r in table if r["config"] == rule]
        print(rule, args.split, f"pass@1={sum(r['pass'] for r in sel) / len(sel):.3f}",
              {w: sum(r["choice"] == w for r in sel) for w in data.pool()})


if __name__ == "__main__":
    main()
