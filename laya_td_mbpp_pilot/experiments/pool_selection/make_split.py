"""Tạo split.json: bỏ Mbpp/793 (0 test Plus) rồi chia dev/test = 100/277 với seed 2026.

Dùng: python make_split.py [--dataset ../../data/private/mbpp_plus.jsonl] [--out split.json]
Từ chối ghi đè split.json đã có (split phải cố định).
"""
import argparse
import hashlib
import json
from pathlib import Path
import random

SEED = 2026
N_DEV = 100
EXCLUDED = {"Mbpp/793": "zero_plus_tests"}


def main():
    here = Path(__file__).resolve().parent
    ap = argparse.ArgumentParser()
    ap.add_argument("--dataset", default=str(here.parents[1] / "data/private/mbpp_plus.jsonl"))
    ap.add_argument("--out", default=str(here / "split.json"))
    args = ap.parse_args()
    out = Path(args.out)
    if out.exists():
        raise SystemExit(f"{out} đã tồn tại; không ghi đè split")
    raw = Path(args.dataset).read_bytes()
    rows = [json.loads(line) for line in raw.decode("utf-8").splitlines() if line.strip()]
    ids = sorted((r["task_id"] for r in rows), key=lambda t: int(t.split("/")[-1]))
    if len(ids) != 378 or len(set(ids)) != 378:
        raise SystemExit(f"mong đợi 378 bài, có {len(ids)}")
    plus_counts = {r["task_id"]: len(r["plus_input"]) for r in rows}
    for task_id in EXCLUDED:
        if plus_counts[task_id] != 0:
            raise SystemExit(f"{task_id} có {plus_counts[task_id]} test Plus; lý do loại không còn đúng")
    zero_plus = sorted(t for t, n in plus_counts.items() if n == 0)
    if set(zero_plus) != set(EXCLUDED):
        raise SystemExit(f"tập bài 0 test Plus khác dự kiến: {zero_plus}")
    pool = [t for t in ids if t not in EXCLUDED]
    dev = set(random.Random(SEED).sample(pool, N_DEV))
    split = {
        "seed": SEED,
        "method": "ids sorted by numeric suffix, excluded removed, random.Random(seed).sample(pool, 100) -> dev, rest -> test",
        "dataset": "EvalPlus MBPP+ v0.2.0",
        "dataset_sha256": hashlib.sha256(raw).hexdigest(),
        "n_total": len(ids), "n_pool": len(pool), "n_dev": len(dev), "n_test": len(pool) - len(dev),
        "excluded": EXCLUDED,
        "dev": [t for t in pool if t in dev],
        "test": [t for t in pool if t not in dev],
    }
    out.write_text(json.dumps(split, indent=1) + "\n", encoding="utf-8", newline="\n")
    print(f"dev={split['n_dev']} test={split['n_test']} excluded={list(EXCLUDED)} -> {out}")


if __name__ == "__main__":
    main()
