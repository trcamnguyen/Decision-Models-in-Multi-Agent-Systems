"""POST HOC (written after the test results): does each router pick a worker that is best according to its own card?

Counts ties as correct, unlike the agreement with R1-R3 in capability_report.md. Outside the frozen code; reads logs only.
Writes capability_posthoc.json.   ..\\..\\.venv\\Scripts\\python.exe capability_posthoc.py
"""
import json
import sys
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1] / "experiments/orchestrator_eval"))
import capability  # noqa: E402
import data  # noqa: E402
from choice_report import read  # noqa: E402

POOL, ids = data.pool(), data.split_ids()["test"]


def score(cond, t):
    if cond == "C1":
        return {w: capability.dev_stats()[w][0] for w in POOL}
    if cond == "C2":
        return {w: capability.category_table()[capability.category_of(t), w][0] for w in POOL}
    return {w: sum(w in capability.solved_by(d) for d in capability.dev_neighbors(t, 5)) for w in POOL}


out = {}
for cond, tag in (("C1", "cap_devstats"), ("C2", "cap_devcat"), ("C3", "cap_devknn")):
    top = {t: {w for w, s in score(cond, t).items() if s == max(score(cond, t).values())} for t in ids}
    P = np.array([np.mean([data.matrix()[t]["pass"][w] for w in top[t]]) for t in ids])
    out[cond] = {"tasks_with_tie_at_top": float(np.mean([len(top[t]) > 1 for t in ids])),
                 "random_pick_in_top_set": float(np.mean([len(top[t]) / 4 for t in ids])),
                 "pass_at_1_of_top_set": float(P.mean()),
                 "router_in_top_set": {}, "router_in_top_set_under_C0": {}}
    for r in (f"A{i}" for i in range(1, 9)):
        for key, g in (("router_in_top_set", tag), ("router_in_top_set_under_C0", "test")):
            out[cond][key][r] = float(np.mean([e["steps"][0]["choice"] in top[e["task_id"]] for e in read(g, r)]))
(HERE / "capability_posthoc.json").write_text(json.dumps(out, indent=1) + "\n", encoding="utf-8", newline="\n")
print(json.dumps(out))
