"""GĐ6 – đánh giá pool đã đóng băng trên 277 bài test (không sinh lại, đọc matrix.csv).

Từ chối chạy nếu chưa có pool_frozen.yaml hoặc pool không khớp results/selection.json.
Dùng lại đúng hàm M2/M3 và bootstrap (seed 2026) của select_pool.py.
Dùng: python evaluate_pool_on_test.py   (ghi results/test_eval.json)
"""
import csv
import json
from pathlib import Path
import sys

import numpy as np
import yaml

HERE = Path(__file__).resolve().parent
FROZEN = HERE / "pool_frozen.yaml"
if not FROZEN.exists():
    raise SystemExit("pool_frozen.yaml chưa có – pool chưa được duyệt/đóng băng. Không chạy đánh giá test.")
sys.path.insert(0, str(HERE))
from select_pool import (SEED, N_BOOT, OUT, bootstrap_indices, m1_accuracy,  # noqa: E402
                         m2_bsw_oracle_gap_random, m3_gap_ci, m5_unique)


def load_split(name):
    with (HERE / "matrix.csv").open(encoding="utf-8") as f:
        rows = [r for r in csv.DictReader(f) if r["split"] == name]
    split = json.loads((HERE / "split.json").read_text(encoding="utf-8"))
    if sorted(r["task_id"] for r in rows) != sorted(split[name]):
        raise SystemExit(f"{name} rows in matrix.csv do not match split.json")
    return rows


def arrays(rows, workers):
    plus = {w: np.array([int(r[f"{w}_pass_plus"]) for r in rows], dtype=bool) for w in workers}
    cost = {w: np.array([float(r[f"{w}_cost"]) for r in rows]) for w in workers}
    return plus, cost


def evaluate(rows, pool, all_workers, dev_bsw):
    plus, cost = arrays(rows, all_workers)
    n = len(rows)
    r = m2_bsw_oracle_gap_random(pool, plus, cost)
    lo, hi = m3_gap_ci(pool, plus, bootstrap_indices(n))
    dev_bsw_acc = m1_accuracy(plus[dev_bsw])
    return {
        "n": n, "bsw_worker": r["bsw_worker"], "bsw": r["bsw"], "oracle": r["oracle"], "gap": r["gap"],
        "ci95": [lo, hi], "random": r["random"],
        "dev_bsw_worker": dev_bsw, "dev_bsw_acc": dev_bsw_acc, "gap_vs_dev_bsw": r["oracle"] - dev_bsw_acc,
        "acc": {w: m1_accuracy(plus[w]) for w in all_workers},
        "unique_in_pool": {w: m5_unique(w, pool, plus) for w in pool},
        "oracle_all6": float(np.any([plus[w] for w in all_workers], axis=0).mean()),
    }


def main():
    frozen = yaml.safe_load(FROZEN.read_text(encoding="utf-8"))
    pool = list(frozen["workers"])
    sel = json.loads((OUT / "selection.json").read_text(encoding="utf-8"))["selected"]
    if "+".join(pool) != sel["combo"]:
        raise SystemExit(f"pool_frozen.yaml {pool} khác selection.json {sel['combo']}")
    all_workers = ["W_A", "W_B", "W_C", "W_D", "W_E", "W_F"]
    dev = evaluate(load_split("dev"), pool, all_workers, sel["bsw_worker"])
    if abs(dev["gap"] - sel["gap"]) > 1e-9:
        raise SystemExit("dev gap tính lại khác selection.json")
    test = evaluate(load_split("test"), pool, all_workers, sel["bsw_worker"])
    out = {"pool": pool, "frozen": frozen["frozen_at"], "seed": SEED, "n_bootstrap": N_BOOT,
           "dev": dev, "test": test, "gap_shrink": dev["gap"] - test["gap"]}
    (OUT / "test_eval.json").write_text(json.dumps(out, indent=1) + "\n", encoding="utf-8", newline="\n")
    print(json.dumps(out, indent=1))


if __name__ == "__main__":
    main()
