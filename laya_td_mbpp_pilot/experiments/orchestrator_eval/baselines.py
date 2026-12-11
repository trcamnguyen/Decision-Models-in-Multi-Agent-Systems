"""Stage 1 - reference points B0-B6, computed from matrix.csv and the raw worker token logs.

No model is called. Writes, for each split:
  results/<split>/per_task_baselines.csv  one row per (config, task): pass, chosen worker, worker tokens
  results/baselines.json                  pass@1 per config and split + the cross-check against test_eval.json

Usage:  python baselines.py
"""
from __future__ import annotations

import csv
import json

import data

POOL = data.pool()
CONFIGS = {
    "B0": "random in pool (exact expectation)",
    "B1": "single agent chosen on dev (W_E, BSW on dev; static workflow)",
    "B2": "best single agent on test (W_D; main comparison point)",
    "B3": "best single agent overall (W_B, outside the pool; descriptive only)",
    "B4": "always the cheapest worker (W_A)",
    "B5": "oracle (solved if any pool worker solves it)",
    "B6": "cheapest oracle (cheapest correct worker by M8, else W_A)",
}
FIXED = {"B1": "W_E", "B2": "W_D", "B3": "W_B", "B4": "W_A"}
CROSS_CHECK = {"B0": "random", "B2": "bsw", "B5": "oracle"}   # keys of test_eval.json["test"]
FIELDS = ["config", "task_id", "split", "choice", "pass", "worker_in", "worker_out", "worker_m8_in", "worker_m8_out"]


def lookup(task_id: str, worker: str) -> dict:
    """Outcome and worker cost of sending `task_id` to `worker` (a matrix lookup, eps = 0)."""
    tin, tout = data.worker_tokens()[worker][task_id]
    size = data.worker_specs()[worker]["size_b"]
    return {"choice": worker, "pass": data.matrix()[task_id]["pass"][worker], "worker_in": tin, "worker_out": tout,
            "worker_m8_in": size * tin, "worker_m8_out": size * tout}


def baseline_row(config: str, task_id: str) -> dict:
    passes = data.matrix()[task_id]["pass"]
    if config in FIXED:
        return lookup(task_id, FIXED[config])
    if config == "B0":
        rows = [lookup(task_id, w) for w in POOL]
        mean = {k: sum(r[k] for r in rows) / len(rows) for k in FIELDS[4:]}
        return {"choice": "", **mean}
    if config == "B5":
        return {"choice": "", "pass": int(any(passes[w] for w in POOL)),
                **{k: "" for k in FIELDS[5:]}}       # accuracy only; B6 is the costed oracle
    if config == "B6":
        correct = [w for w in POOL if passes[w]]
        if not correct:
            return lookup(task_id, "W_A")
        m8 = lambda w: (lambda r: r["worker_m8_in"] + r["worker_m8_out"])(lookup(task_id, w))  # noqa: E731
        return lookup(task_id, min(correct, key=lambda w: (m8(w), POOL.index(w))))
    raise KeyError(config)


def per_task(split: str) -> list[dict]:
    return [{"config": c, "task_id": t, "split": split, **baseline_row(c, t)}
            for c in CONFIGS for t in data.split_ids()[split]]


def main() -> None:
    summary = {"pool": list(POOL), "configs": CONFIGS, "pass_at_1": {}, "cross_check": {}}
    for split in data.SPLITS:
        rows = per_task(split)
        out = data.RESULTS / split / "per_task_baselines.csv"
        out.parent.mkdir(parents=True, exist_ok=True)
        with out.open("w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, FIELDS, lineterminator="\n")
            writer.writeheader()
            writer.writerows(rows)
        n = len(data.split_ids()[split])
        summary["pass_at_1"][split] = {c: sum(r["pass"] for r in rows if r["config"] == c) / n for c in CONFIGS}

    expected = json.loads((data.POOL_DIR / "results/test_eval.json").read_text(encoding="utf-8"))["test"]
    ok = True
    for config, key in CROSS_CHECK.items():
        got, want = summary["pass_at_1"]["test"][config], expected[key]
        match = abs(got - want) < 1e-12
        ok &= match
        summary["cross_check"][config] = {"computed": got, "test_eval_json": want, "match": match}
    summary["cross_check_ok"] = ok

    data.RESULTS.mkdir(exist_ok=True)
    (data.RESULTS / "baselines.json").write_text(json.dumps(summary, indent=1) + "\n", encoding="utf-8")
    for split in data.SPLITS:
        print(split, " ".join(f"{c}={v:.3f}" for c, v in summary["pass_at_1"][split].items()))
    print("cross-check vs test_eval.json:", "OK" if ok else "MISMATCH", summary["cross_check"])
    if not ok:
        raise SystemExit("B0/B2/B5 do not match results/test_eval.json - stop and report")


if __name__ == "__main__":
    main()
