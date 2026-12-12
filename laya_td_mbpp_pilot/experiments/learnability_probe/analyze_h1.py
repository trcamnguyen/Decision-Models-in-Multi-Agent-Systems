"""H1 analysis after the runs: permutation p-values, positive-control detection rates and the figure. Reads results/ only."""
from __future__ import annotations

import json
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

HERE = Path(__file__).resolve().parent
RES, FIG = HERE / "results", HERE.parents[1] / "docs" / "orchestrator_eval" / "figures"
BLUE, ORANGE, GREY, INK, MUTED, GRID = "#257de0", "#f47230", "#8a8a8a", "#191919", "#666666", "#e6e6e6"


def rows(name):
    return [json.loads(l) for l in (RES / f"{name}.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()]


def wilson(k, n, z=1.959964):
    c, h = (k / n + z * z / 2 / n), z * np.sqrt(k / n * (1 - k / n) / n + z * z / 4 / n / n)
    return [float((c - h) / (1 + z * z / n)), float((c + h) / (1 + z * z / n))]


def analyse() -> dict:
    main, curve = (json.loads((RES / f"{n}.json").read_text(encoding="utf-8")) for n in ("main", "curve"))
    perm, ctrl = rows("perm"), rows("control")
    assert sorted(r["unit"][1] for r in perm) == list(range(1000)) and len({tuple(r["unit"]) for r in ctrl}) == 500 == len(ctrl)
    m = main["probes"]["logistic"]
    obs = {"delta": m["delta"], "lift": m["lift"], "auc_mean": float(np.mean([m["auc"][w] for w in main["pool"]])), "log_loss": -m["log_loss"]}
    out = {"perm": {}, "control": {}}
    for k, v in obs.items():
        x = np.array([r[k] for r in perm]) * (-1 if k == "log_loss" else 1)          # log-loss: lower is better
        s = -1 if k == "log_loss" else 1
        q = np.quantile(x, [.025, .5, .95, .975])
        out["perm"][k] = {"observed": s * v, "mean": float(s * x.mean()), "median": float(s * q[1]), "best5pct": float(s * q[2]),
                          "range95": sorted([float(s * q[0]), float(s * q[3])]), "p_one_sided": float((1 + (x >= v - 1e-12).sum()) / (len(x) + 1))}
    crit = out["perm"]["delta"]["best5pct"]
    for g in sorted({r["unit"][0] for r in ctrl}):
        R = [r for r in ctrl if r["unit"][0] == g]
        a, b = sum(r["delta_ci"][0] > 0 for r in R), sum(r["delta"] > crit + 1e-12 for r in R)
        out["control"][str(g)] = {"n": len(R), "ci_above_0": a, "ci_above_0_wilson": wilson(a, len(R)), "above_perm95": b, "above_perm95_wilson": wilson(b, len(R)),
                                  **{f"mean_{k}": float(np.mean([r[k] for r in R])) for k in ("best_gain", "delta", "oracle_gap", "discriminating", "lift")},
                                  "delta_sd": float(np.std([r["delta"] for r in R], ddof=1)),
                                  "delta_le_observed": sum(r["delta"] <= obs["delta"] + 1e-12 for r in R)}
    out["lift_within_stratum_posthoc"] = within_stratum()
    sh = np.array(list(m["share"].values()))
    out["switch_cost"] = float((sh * (main["rates"][1] - np.array(main["rates"]))).sum())      # price of leaving W_D; delta = lift - switch_cost
    assert abs(m["lift"] - out["switch_cost"] - m["delta_vs_WD"]) < 1e-9
    out["oracle_gap"] = main["oracle"] - m["sb"]
    figure(out, [r["delta"] for r in perm], curve, m)
    return out


def within_stratum(n_perm=10000, seed=2026) -> dict:
    """Post hoc, not in the protocol. Rows move only between tasks solved by the same number of workers, so task difficulty keeps its
    link to the prompt and only "which worker" is broken. The probe's out-of-fold choices are held fixed (no refit), so p is approximate."""
    z = np.load(RES / "main_cv.npz")
    Y, c = z["Y"], z["logistic_choice"]
    i, s, rng = np.arange(len(Y)), Y.sum(1), np.random.default_rng(seed)
    base = (np.eye(4)[c].mean((0, 1)) * Y.mean(0)).sum()
    lift = lambda A: float(np.mean([A[i, k].mean() for k in c]) - base)      # noqa: E731
    strata, null = [np.flatnonzero(s == v) for v in (1, 2, 3)], []
    for _ in range(n_perm):
        j = i.copy()
        for g in strata:
            j[g] = rng.permutation(g)
        null.append(lift(Y[j]))
    null, obs = np.array(null), lift(Y)
    return {"n_discriminating": int(sum(map(len, strata))), "observed": obs, "mean": float(null.mean()), "range95": np.quantile(null, [.025, .975]).tolist(),
            "p_one_sided": float((1 + (null >= obs - 1e-12).sum()) / (n_perm + 1))}


def figure(out, null, curve, m):
    plt.rcParams.update({"font.family": "Segoe UI", "font.size": 10, "text.color": INK, "axes.labelcolor": MUTED, "xtick.color": MUTED,
                         "ytick.color": MUTED, "axes.edgecolor": GRID, "svg.fonttype": "none"})
    comma = matplotlib.ticker.FuncFormatter(lambda v, _: f"{v:.2f}".replace(".", ",").replace("-", "−"))
    fig, ax = plt.subplots(1, 3, figsize=(13, 4.1))
    for a in ax:
        a.spines[["top", "right"]].set_visible(False)
        a.grid(axis="y", color=GRID, lw=.8)
        a.set_axisbelow(True)
    a = ax[0]
    a.hist(null, bins=np.arange(-.02625, .0126, .0025), color=GREY, alpha=.55, edgecolor="white", lw=1)
    a.axvline(m["delta"], color=BLUE, lw=2)
    a.axvline(out["perm"]["delta"]["best5pct"], color=MUTED, lw=1.2, ls="--")
    top = a.get_ylim()[1] * 1.22
    a.set_ylim(0, top)
    a.text(m["delta"] - .001, top * .97, f"Nhãn thật: {m['delta']:.3f}".replace(".", ",").replace("-", "−"), ha="right", va="top")
    a.text(out["perm"]["delta"]["best5pct"] + .001, top * .97, "Phân vị 95%\ncủa hoán vị", ha="left", va="top", color=MUTED)
    a.xaxis.set_major_formatter(comma)
    a.set(xlabel="Δ so với single-best", ylabel="Số lần hoán vị", xticks=[-.02, -.01, 0, .01])
    a.set_title("a. Δ thật so với 1.000 lần hoán vị nhãn", loc="left", fontsize=11, color=INK)

    a, g = ax[1], list(out["control"])
    x = np.array([out["control"][k]["mean_best_gain"] for k in g])
    for key, c, lab in (("ci_above_0", BLUE, "CI của Δ nằm trên 0"), ("above_perm95", ORANGE, "Δ vượt phân vị 95% của hoán vị")):
        y = np.array([out["control"][k][key] / out["control"][k]["n"] for k in g])
        w = np.array([out["control"][k][key + "_wilson"] for k in g])
        a.errorbar(x + (-.0007 if c == BLUE else .0007), y, yerr=[y - w[:, 0], w[:, 1] - y], color=c, lw=2, marker="o", ms=7, mec="white", elinewidth=1.2, label=lab)
    a.set(ylim=(0, 1.04), xlabel="Mức tăng tối đa cài vào nhãn giả", ylabel="Tỉ lệ phát hiện")
    a.xaxis.set_major_formatter(comma)
    a.yaxis.set_major_formatter(matplotlib.ticker.PercentFormatter(1, 0))
    a.legend(frameon=False, loc="lower right", fontsize=9)
    a.set_title("b. Đối chứng dương: khả năng phát hiện", loc="left", fontsize=11, color=INK)

    a, n = ax[2], [int(k) for k in curve["sizes"]]
    v = list(curve["sizes"].values())
    d, ci = np.array([z["delta"] for z in v]), np.array([z["delta_ci"] for z in v])
    a.axhline(0, color=GREY, lw=1.5)
    a.errorbar(n, d, yerr=[d - ci[:, 0], ci[:, 1] - d], color=BLUE, lw=2, marker="o", ms=7, mec="white", elinewidth=1.5)
    a.axhline(out["oracle_gap"], color=GREY, lw=1.5, ls="--")
    a.text(75, out["oracle_gap"] + .003, f"Oracle − single-best: {out['oracle_gap']:.3f}".replace(".", ","), va="bottom", color=MUTED)
    a.yaxis.set_major_formatter(comma)
    a.set(xlabel="Số bài train", ylabel="Δ so với single-best (CI 95%)", xticks=n, yticks=[-.04, 0, .04, .08, .12], ylim=(-.04, .145))
    a.set_title("c. Đường cong học của probe chính", loc="left", fontsize=11, color=INK)
    fig.tight_layout(w_pad=2.5)
    fig.savefig(FIG / "h1_learnability.png", dpi=160)


if __name__ == "__main__":
    o = analyse()
    (RES / "analysis.json").write_text(json.dumps(o, indent=1) + "\n", encoding="utf-8", newline="\n")
    print(json.dumps(o, indent=1))
