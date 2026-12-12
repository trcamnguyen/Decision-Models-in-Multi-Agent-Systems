"""Stage 3 (main condition v2), the parts reported before any metric, in this order:
  1. choice distribution on the 100 dev tasks (logs/v2_dev), also by displayed position
  2. D1: cards with vs without cost signal (20 tasks x 4 rotations, logs/v2_d1_cost vs v2_d1_nocost)
  3. D3: Workers block fixed vs rotating with the options (logs/v2_d3 vs v2_d1_nocost; rotation 0 shared)
Diagnostics are reported only; nothing is chosen from them.

Writes results/dev/v2_choice_d1_d3.json and prints the tables.   Usage:  python report_v2.py
"""
from __future__ import annotations

import collections
import json
import math

import data
from choice_report import DEGENERATE, entropy, read

ROUTERS = [f"A{i}" for i in range(1, 9)]


def dist(steps: list[dict]) -> dict:
    n = len(steps)
    valid = collections.Counter(s["choice"] for s in steps if s["choice"])
    shares = {w: valid.get(w, 0) / n for w in data.pool()}
    top = max(shares, key=shares.get)
    pos = collections.Counter(s["option_order"].index(s["choice"]) + 1 for s in steps if s["choice"])
    return {"n": n, "share": {**shares, "invalid": sum(not s["choice"] for s in steps) / n},
            "entropy_bits": entropy(valid), "degenerate": shares[top] >= DEGENERATE, "top": top, "top_share": shares[top],
            "first_position_share": pos.get(1, 0) / n,
            "by_position": {str(i): pos.get(i, 0) / n for i in range(1, 5)},
            "errors": dict(collections.Counter(s["error_type"] for s in steps if s["error_type"]))}


def keyed(eps: list[dict]) -> dict:
    return {(e["task_id"], e["perm"]): e["steps"][0] for e in eps}


def compare(a: dict, b: dict) -> dict:
    """a, b: (task, rotation) -> step. Share of shared keys where the choice differs."""
    common = sorted(set(a) & set(b))
    diff = sum(a[k]["choice"] != b[k]["choice"] for k in common)
    return {"n_pairs": len(common), "changed": diff / len(common) if common else math.nan}


def main() -> None:
    out = {}
    for r in ROUTERS:
        dev, nocost, cost, d3 = (read(t, r) for t in ("v2_dev", "v2_d1_nocost", "v2_d1_cost", "v2_d3"))
        if not dev:
            continue
        rep = {"dev": dist([e["steps"][0] for e in dev])}
        if nocost and cost:
            kn, kc = keyed(nocost), keyed(cost)
            rep["d1"] = {"nocost": dist(list(kn.values())), "cost": dist(list(kc.values())), **compare(kn, kc)}
            # order sensitivity of the main card under rotation (vs rotation 0 of the same task)
            base = {t: s["choice"] for (t, k), s in kn.items() if k == 0}
            rot = [(t, s) for (t, k), s in kn.items() if k]
            rep["d1"]["nocost_rotation_flip"] = sum(s["choice"] != base[t] for t, s in rot) / len(rot)
            base_c = {t: s["choice"] for (t, k), s in kc.items() if k == 0}
            rot_c = [(t, s) for (t, k), s in kc.items() if k]
            rep["d1"]["cost_rotation_flip"] = sum(s["choice"] != base_c[t] for t, s in rot_c) / len(rot_c)
        if d3 and nocost:
            kd = {**{k: v for k, v in keyed(nocost).items() if k[1] == 0}, **keyed(d3)}   # rotation 0 shared
            rep["d3"] = {"cards_fixed": dist(list(kd.values())), "cards_rotating": dist(list(keyed(nocost).values())),
                         **compare(keyed(nocost), keyed(d3))}
        out[r] = rep
    (data.RESULTS / "dev" / "v2_choice_d1_d3.json").write_text(json.dumps(out, indent=1) + "\n", encoding="utf-8")

    pool = data.pool()
    print("## 1. Choice distribution, 100 dev tasks (main condition v2)")
    print("router | " + " | ".join(pool) + " | invalid | H bits | >=90% | pos1 pos2 pos3 pos4 | errors")
    for r, rep in out.items():
        d = rep["dev"]
        print(f"{r} | " + " | ".join(f"{d['share'][w]:.2f}" for w in pool) + f" | {d['share']['invalid']:.2f} | "
              f"{d['entropy_bits']:.2f} | {'YES ' + d['top'] if d['degenerate'] else 'no'} | "
              + " ".join(f"{d['by_position'][str(i)]:.2f}" for i in range(1, 5)) + f" | {d['errors'] or '-'}")
    print("\n## 2. D1 cost vs no-cost cards (20 tasks x 4 rotations)")
    print("router | W_A share cost -> nocost | top worker cost -> nocost | choice changed | rotation flip cost -> nocost")
    for r, rep in out.items():
        if "d1" in rep:
            d = rep["d1"]
            print(f"{r} | {d['cost']['share']['W_A']:.2f} -> {d['nocost']['share']['W_A']:.2f} | "
                  f"{d['cost']['top']} {d['cost']['top_share']:.2f} -> {d['nocost']['top']} {d['nocost']['top_share']:.2f} | "
                  f"{d['changed']:.2f} | {d['cost_rotation_flip']:.2f} -> {d['nocost_rotation_flip']:.2f}")
    print("\n## 3. D3 Workers block fixed vs rotating (options rotate in both)")
    print("router | choice changed | first-option share rotating -> fixed | top worker rotating -> fixed")
    for r, rep in out.items():
        if "d3" in rep:
            d = rep["d3"]
            print(f"{r} | {d['changed']:.2f} | {d['cards_rotating']['first_position_share']:.2f} -> "
                  f"{d['cards_fixed']['first_position_share']:.2f} | {d['cards_rotating']['top']} "
                  f"{d['cards_rotating']['top_share']:.2f} -> {d['cards_fixed']['top']} {d['cards_fixed']['top_share']:.2f}")


if __name__ == "__main__":
    main()
