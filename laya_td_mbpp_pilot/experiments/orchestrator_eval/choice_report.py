"""Stage 3, first report (before any accuracy analysis): what each router chooses on dev, and how the
choice moves when the option order is rotated.

Per router (logs/dev, logs/perm; rotation 0 of the 20 permutation tasks is taken from logs/dev):
  - choice distribution over W_A/W_D/W_E/W_F + invalid, entropy (bits, valid choices), degenerate flag (one
    worker >= 90%), errors by type, probability ties
  - permutation: share of (task, rotation 1-3) whose choice differs from rotation 0, share of tasks with any
    change, and the share of choices by DISPLAYED position (position bias vs worker bias)

Writes results/dev/choice_report.json and prints a table.   Usage:  python choice_report.py
"""
from __future__ import annotations

import collections
import json
import math

import data

DEGENERATE = 0.9


def read(tag: str, router: str) -> list[dict]:
    path = data.LOGS / tag / f"{router}.jsonl"
    if not path.exists():
        return []
    return [json.loads(l) for l in path.read_text(encoding="utf-8").splitlines() if l.strip()]


def entropy(counts: dict[str, int]) -> float:
    n = sum(counts.values())
    return -sum(c / n * math.log2(c / n) for c in counts.values() if c) if n else 0.0


def router_report(router: str) -> dict | None:
    dev = read("dev", router)
    if not dev:
        return None
    steps = [e["steps"][0] for e in dev]
    valid = collections.Counter(s["choice"] for s in steps if s["choice"])
    shares = {w: valid.get(w, 0) / len(steps) for w in data.pool()}
    top_worker, top_share = max(shares.items(), key=lambda kv: kv[1])
    rep = {
        "n_dev": len(steps),
        "choice_share": {**shares, "invalid": sum(1 for s in steps if not s["choice"]) / len(steps)},
        "entropy_bits": entropy(valid), "entropy_max_bits": math.log2(len(data.pool())),
        "degenerate": top_share >= DEGENERATE, "top_worker": top_worker, "top_share": top_share,
        "errors": dict(collections.Counter(s["error_type"] for s in steps if s["error_type"])),
        "prob_ties": sum(1 for s in steps if s["extra"].get("prob_tie")),
    }
    perm = read("perm", router)
    if perm:
        base = {e["task_id"]: e["steps"][0]["choice"] for e in dev}
        flips, tasks_changed, by_pos = 0, collections.defaultdict(bool), collections.Counter()
        rows = [(e["task_id"], e["steps"][0]["option_order"], e["steps"][0]["choice"]) for e in perm]
        rows += [(e["task_id"], e["steps"][0]["option_order"], e["steps"][0]["choice"]) for e in dev
                 if e["task_id"] in {r[0] for r in rows}]
        for task, order, choice in rows:
            by_pos[order.index(choice) + 1 if choice in order else "invalid"] += 1
        for e in perm:
            changed = e["steps"][0]["choice"] != base[e["task_id"]]
            flips += changed
            tasks_changed[e["task_id"]] |= changed
        rep["perm"] = {
            "n_tasks": len(tasks_changed), "n_rotated_decisions": len(perm),
            "flip_rate": flips / len(perm), "tasks_with_any_change": sum(tasks_changed.values()) / len(tasks_changed),
            "share_by_displayed_position": {str(k): v / len(rows) for k, v in sorted(by_pos.items(), key=str)},
        }
    smoke = read("smoke", router)
    if smoke:
        by_task = collections.defaultdict(set)
        for e in smoke:
            by_task[e["task_id"]].add(json.dumps([e["steps"][0]["choice"], e["steps"][0]["probs"]], sort_keys=True))
        rep["smoke_identical_repeats"] = sum(len(v) == 1 for v in by_task.values()) / len(by_task)
    return rep


def main() -> None:
    config_routers = [f"A{i}" for i in range(1, 9)]
    report = {r: rep for r in config_routers if (rep := router_report(r))}
    out = data.RESULTS / "dev" / "choice_report.json"
    out.write_text(json.dumps(report, indent=1) + "\n", encoding="utf-8")
    pool = data.pool()
    print("router | " + " | ".join(pool) + " | invalid | H(bits) | degenerate | perm flip | tasks changed | pos1 pos2 pos3 pos4")
    for r, rep in report.items():
        s = rep["choice_share"]
        p = rep.get("perm", {})
        pos = p.get("share_by_displayed_position", {})
        print(f"{r} | " + " | ".join(f"{s[w]:.2f}" for w in pool) + f" | {s['invalid']:.2f} | {rep['entropy_bits']:.2f}"
              f" | {'YES ' + rep['top_worker'] if rep['degenerate'] else 'no'}"
              f" | {p.get('flip_rate', float('nan')):.2f} | {p.get('tasks_with_any_change', float('nan')):.2f}"
              f" | " + " ".join(f"{pos.get(str(i), 0):.2f}" for i in range(1, 5)))


if __name__ == "__main__":
    main()
