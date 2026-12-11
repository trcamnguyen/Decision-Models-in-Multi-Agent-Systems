"""Stage 3 diagnosis of the W_A collapse: for the 20 permutation tasks, what each router picks under each
rotation of the option order (rotation 0 from logs/dev), plus mean probability on W_A and transport retries.

Rotation k shows the options (and the Workers block in the state) as data.pool() rotated left by k:
  k=0 W_A W_D W_E W_F | k=1 W_D W_E W_F W_A | k=2 W_E W_F W_A W_D | k=3 W_F W_A W_D W_E
so W_A is displayed at position 1, 4, 3, 2.

Writes results/dev/degeneracy_check.json.   Usage:  python degeneracy_check.py
"""
from __future__ import annotations

import collections
import json
import statistics

import data
from choice_report import read


def main() -> None:
    out = {}
    for r in [f"A{i}" for i in range(1, 9)]:
        dev, perm = read("dev", r), read("perm", r)
        subset = {e["task_id"] for e in perm}
        rows = [e for e in dev if e["task_id"] in subset] + perm
        by_rot = {}
        for k in range(4):
            sel = [e["steps"][0] for e in rows if e["perm"] == k]
            choices = collections.Counter(s["choice"] or "invalid" for s in sel)
            pos = collections.Counter(s["option_order"].index(s["choice"]) + 1 for s in sel if s["choice"])
            by_rot[k] = {"order": sel[0]["option_order"], "W_A_position": sel[0]["option_order"].index("W_A") + 1,
                         "choices": dict(choices), "first_position_share": pos.get(1, 0) / len(sel),
                         "W_A_share": choices.get("W_A", 0) / len(sel)}
        steps = [e["steps"][0] for e in dev]
        p_wa = [s["probs"]["W_A"] for s in steps if s["probs"]]
        out[r] = {"by_rotation": by_rot,
                  "dev_mean_prob_W_A": statistics.fmean(p_wa) if p_wa else None,
                  "dev_retries_total": sum(s["retries"] for s in steps),
                  "dev_latency_median_s": statistics.median(s["latency_s"] for s in steps if s["latency_s"])}
    (data.RESULTS / "dev" / "degeneracy_check.json").write_text(json.dumps(out, indent=1) + "\n", encoding="utf-8")
    print("router | W_A share by rotation (W_A shown at pos 1,4,3,2) | first-position share by rotation | mean p(W_A) dev | retries | median latency")
    for r, o in out.items():
        b = o["by_rotation"]
        pa = o["dev_mean_prob_W_A"]
        print(f"{r} | " + " ".join(f"{b[k]['W_A_share']:.2f}" for k in range(4)) + " | "
              + " ".join(f"{b[k]['first_position_share']:.2f}" for k in range(4))
              + f" | {pa:.3f}" if pa is not None else f"{r} | " + " ".join(f"{b[k]['W_A_share']:.2f}" for k in range(4)) + " | "
              + " ".join(f"{b[k]['first_position_share']:.2f}" for k in range(4)) + " | -", end="")
        print(f" | {o['dev_retries_total']} | {o['dev_latency_median_s']:.2f}")
        for k in range(4):
            print(f"    rot{k} {' '.join(b[k]['order'])}: {b[k]['choices']}")


if __name__ == "__main__":
    main()
