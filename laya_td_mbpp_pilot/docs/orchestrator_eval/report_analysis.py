"""Stage 6: figures and report-only statistics for orchestrator_eval_report.md.

Lives outside experiments/orchestrator_eval so the frozen code stays identical to the tag orchestrator-eval-frozen.
Reads results/test/per_task_test.csv and matrix.csv only; nothing is rerun. Paired bootstrap over tasks, 10,000, seed 2026
(same resamples as metrics.py).

  ..\..\.venv\Scripts\python.exe report_analysis.py      (from this folder)
Writes figures/*.png and report_analysis.json.
"""
import csv
import itertools
import json
import sys
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import matplotlib.ticker
import numpy as np

HERE = Path(__file__).resolve().parent
EVAL = HERE.parents[1] / "experiments" / "orchestrator_eval"
sys.path.insert(0, str(EVAL))
import data  # noqa: E402
import router_input  # noqa: E402

BLUE, ORANGE, GREY = "#257de0", "#f47230", "#8a8a8a"
INK, MUTED, GRID = "#191919", "#666666", "#e6e6e6"
plt.rcParams.update({"font.family": "Segoe UI", "font.size": 10, "text.color": INK, "axes.labelcolor": MUTED,
                     "xtick.color": MUTED, "ytick.color": MUTED, "axes.edgecolor": GRID, "savefig.dpi": 200})
NAMES = {"B0": "Random", "B1": "Luôn W_E", "B2": "Luôn W_D", "B3": "Luôn W_B*", "B4": "Luôn W_A", "B6": "Oracle rẻ nhất",
         "A1": "Laya", "A2": "Drex", "A3": "PPLX", "A4": "Jev", "A5": "Luna", "A6": "Qwen7B constr.",
         "A7": "Qwen3.8-27B", "A8": "Qwen7B free"}
KIND = {**{c: ("Mốc", GREY) for c in ("B0", "B1", "B2", "B3", "B4", "B6")},
        **{c: ("Decision model", BLUE) for c in ("A1", "A2", "A3", "A4", "A5")},
        **{c: ("LLM sinh văn bản", ORANGE) for c in ("A6", "A7", "A8")}}

ids = list(data.split_ids()["test"])
pos = {t: i for i, t in enumerate(ids)}
n = len(ids)
table = {}
for r in csv.DictReader((EVAL / "results/test/per_task_test.csv").open(encoding="utf-8")):
    table.setdefault(r["config"], [None] * n)[pos[r["task_id"]]] = r


def num(cfg, *keys):
    v = lambda x: float(x) if x not in ("", "nan") else np.nan      # noqa: E731
    return np.array([sum(v(r[k]) for k in keys) for r in table[cfg]])


boot = np.random.default_rng(data.SEED).integers(0, n, size=(data.N_BOOT, n))
ci = lambda v: [float(x) for x in np.percentile(v[boot].mean(1), [2.5, 97.5])]      # noqa: E731
acc = {c: num(c, "pass") for c in NAMES}
cost = {"tokens": {c: num(c, "r_in", "r_out", "w_in", "w_out") for c in NAMES},
        "m8": {c: num(c, "r_m8_in", "r_m8_out", "w_m8_in", "w_m8_out") for c in NAMES},
        "usd": {c: num(c, "r_usd", "w_usd") for c in NAMES}}
cost = {m: {c: v for c, v in d.items() if np.isfinite(v).all()} for m, d in cost.items()}
out = {}

# --- dominance: CI of the paired difference strictly better on one axis and not worse (bound >= 0) on the other
out["dominance"] = {}
for m, d in cost.items():
    dom = []
    for x, y in itertools.permutations([c for c in d if c != "B6"], 2):
        a, c = ci(acc[x] - acc[y]), ci(d[y] - d[x])
        if a[0] >= 0 and c[0] >= 0 and (a[0] > 0 or c[0] > 0):
            dom.append(f"{x}>{y}")
    out["dominance"][m] = dom

# --- exploratory: accuracy against drawing workers at random with the router's own choice shares
mat, pool = data.matrix(), list(data.pool())
P = np.array([[mat[t]["pass"][w] for w in pool] for t in ids], dtype=float)
out["share_matched_random"], out["position"] = {}, {}
for c in [f"A{i}" for i in range(1, 9)]:
    ch = np.array([pool.index(r["choice"]) for r in table[c]])
    one = np.eye(len(pool))[ch]
    expected = float((one.mean(0) * P.mean(0)).sum())
    b = np.array([acc[c][i].mean() - (one[i].mean(0) * P[i].mean(0)).sum() for i in boot])
    out["share_matched_random"][c] = {"acc": float(acc[c].mean()), "expected": expected, "diff": float(acc[c].mean() - expected),
                                      "ci": [float(x) for x in np.percentile(b, [2.5, 97.5])]}
    eps = [json.loads(l) for l in (EVAL / f"logs/test/{c}.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()]
    ps = [router_input.rotation(e["perm"]).index(e["steps"][0]["choice"]) + 1 for e in eps]
    out["position"][c] = [ps.count(k) / n for k in (1, 2, 3, 4)]

# --- figure 1: pass@1 against system cost
fig, axes = plt.subplots(1, 2, figsize=(12.5, 6.2), sharey=True)
OFF = {"m8": {"B1": (-9, -4), "B2": (-9, -4), "A6": (-9, 2), "A8": (9, -7), "A7": (-9, 2), "B4": (2, 9)},       # default: right of the marker
       "usd": {"B4": (2, 9), "B1": (-9, -4), "B2": (-9, -4), "A5": (-5, 9), "B0": (-9, 3), "A4": (3, 9), "A7": (-9, -2), "A3": (9, -7),
               "A8": (-9, 3), "A6": (9, 2)}}
TICKS = {"m8": ([200, 500, 1000, 2000, 5000, 10000], ["200", "500", "1.000", "2.000", "5.000", "10.000"]),
         "usd": ([1e-4, 2e-4, 5e-4, 1e-3, 2e-3], ["0,0001", "0,0002", "0,0005", "0,001", "0,002"])}
for ax, m, label in zip(axes, ("m8", "usd"), ("Chi phí hệ mỗi bài, M8 (tỉ tham số × token, thang log)",
                                              "Chi phí hệ mỗi bài, USD theo triển khai thực tế (thang log)")):
    for c, v in cost[m].items():
        x, y, (xl, xh), (yl, yh) = v.mean(), acc[c].mean(), ci(v), ci(acc[c])
        col = KIND[c][1]
        ax.errorbar(x, y, xerr=[[x - xl], [xh - x]], yerr=[[y - yl], [yh - y]], fmt="none", ecolor=col, elinewidth=1, alpha=.4, zorder=2)
        ax.plot(x, y, "o", ms=9, mfc=col, mec="white", mew=1.6, zorder=3)
        dx, dy = OFF[m].get(c, (9, -4))
        ax.annotate(c, (x, y), (dx, dy), textcoords="offset points", fontsize=10, weight="semibold",
                    ha="left" if dx > 0 else "right", zorder=4)
    pts, best, front = sorted((v.mean(), acc[c].mean(), c) for c, v in cost[m].items() if c != "B6"), -1, []
    for x, y, c in pts:
        if y > best + 1e-12:
            front.append((x, y, c)); best = y
    out.setdefault("pareto_front_point_estimate", {})[m] = [f[2] for f in front]
    ax.step([f[0] for f in front], [f[1] for f in front], where="post", color=MUTED, lw=1.2, zorder=1)
    ax.set_xscale("log"); ax.set_xticks(*TICKS[m]); ax.xaxis.set_minor_locator(matplotlib.ticker.NullLocator()); ax.set_xlabel(label); ax.grid(color=GRID, lw=.8); ax.set_axisbelow(True)
    ax.spines[["top", "right"]].set_visible(False); ax.tick_params(length=0)
axes[0].yaxis.set_major_formatter(lambda v, _: f"{v:.2f}".replace(".", ","))
axes[0].set_ylabel("pass@1 trên 277 bài test")
handles = [plt.Line2D([], [], marker="o", ls="", ms=8, mfc=c, mec="white", label=l) for l, c in
           (("Mốc", GREY), ("Decision model", BLUE), ("LLM sinh văn bản", ORANGE))]
handles.append(plt.Line2D([], [], color=MUTED, lw=1.2, label="Biên Pareto theo ước lượng điểm (không tính B6)"))
fig.legend(handles=handles, loc="upper center", ncol=4, frameon=False)
fig.tight_layout(rect=(0, 0, 1, .94))
fig.savefig(HERE / "figures/pareto_test.png", facecolor="white"); plt.close(fig)

# --- figure 2: router + worker tokens
order = ["B0", "B1", "B2", "B3", "B4", "B6"] + [f"A{i}" for i in range(1, 9)]
fig, ax = plt.subplots(figsize=(9, 5.8))
w = np.array([num(c, "w_in", "w_out").mean() for c in order]); r = np.array([num(c, "r_in", "r_out").mean() for c in order])
y = np.arange(len(order))[::-1]
ax.barh(y, w, .6, color=BLUE, ec="white", lw=1.6, label="Token worker")
ax.barh(y, r, .6, left=w, color=ORANGE, ec="white", lw=1.6, label="Token router")
for yi, t in zip(y, w + r):
    ax.text(t + 8, yi, f"{t:.0f}", va="center", fontsize=9)
ax.set_yticks(y, [f"{c} {NAMES[c]}" for c in order], color=INK); ax.set_xlabel("Token vào + ra, trung bình mỗi bài test")
ax.grid(axis="x", color=GRID, lw=.8); ax.set_axisbelow(True); ax.spines[["top", "right", "left"]].set_visible(False)
ax.tick_params(length=0); ax.set_xlim(0, (w + r).max() * 1.1)
fig.legend(*ax.get_legend_handles_labels(), loc="upper center", ncol=2, frameon=False)
fig.tight_layout(rect=(0, 0, 1, .95)); fig.savefig(HERE / "figures/tokens_test.png", facecolor="white")
(HERE / "report_analysis.json").write_text(json.dumps(out, indent=1) + "\n", encoding="utf-8")
print(json.dumps(out))
