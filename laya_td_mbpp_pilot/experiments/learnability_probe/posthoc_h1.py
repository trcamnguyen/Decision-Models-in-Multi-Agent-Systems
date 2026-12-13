"""Post hoc breakdown of the main H1 probe, written after its results were seen (not in PROTOCOL.md). Reads results/main_cv.npz only.

Writes results/posthoc.json: where the probe leaves W_D and what that rescues or breaks, and AUCs with group-bootstrap CIs (a few minutes).
"""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
from sklearn.metrics import roc_auc_score

RES = Path(__file__).resolve().parent / "results"
POOL, WD, N_BOOT = ["W_A", "W_D", "W_E", "W_F"], 1, 1000


def switches(Y, choice) -> dict:
    i, sw = np.arange(len(Y)), choice != WD
    diff = np.array([Y[i, c] - Y[:, WD] for c in choice])            # +1 rescued, -1 broken, per repeat and task
    row = lambda m: {"tasks": float(m.sum(1).mean()), "rescued": float(((diff > 0) & m).sum(1).mean()),      # noqa: E731
                     "broken": float(((diff < 0) & m).sum(1).mean())}
    return {"per_repeat_mean": {**{w: row(choice == k) for k, w in enumerate(POOL) if k != WD}, "all": row(sw)},
            "oracle_rescued": int((Y.max(1) > Y[:, WD]).sum()), "tasks_ever_switched": int(sw.any(0).sum()), "tasks_always_switched": int(sw.all(0).sum())}


def aucs(Y, P, groups, seed=1) -> dict:
    """Mean over repeats; resampling unit = near-duplicate group. CIs are not corrected for the number of workers or pairs."""
    rng, G = np.random.default_rng(seed), [np.flatnonzero(groups == g) for g in np.unique(groups)]
    S = [np.concatenate([G[k] for k in rng.integers(0, len(G), len(G))]) for _ in range(N_BOOT)]

    def one(y, scores, mask):
        f = lambda i: float(np.mean([roc_auc_score(y[i], s[i]) for s in scores]))      # noqa: E731
        boot = [f(i) for i in (s[mask[s]] for s in S) if len(set(y[i])) == 2]
        return {"auc": f(np.flatnonzero(mask)), "ci": np.quantile(boot, [.025, .975]).tolist(), "n": int(mask.sum())}

    out = {w: one(Y[:, k], P[:, :, k], np.ones(len(Y), bool)) for k, w in enumerate(POOL)}
    for a in range(4):
        for b in range(a + 1, 4):                                     # only tasks that exactly one of the two workers solves
            out[f"{POOL[a]}-{POOL[b]}"] = one(Y[:, a], P[:, :, a] - P[:, :, b], Y[:, a] != Y[:, b])
    return out


if __name__ == "__main__":
    z = np.load(RES / "main_cv.npz")
    o = {"switches": switches(z["Y"], z["logistic_choice"]), "auc": aucs(z["Y"], z["logistic_P"], z["groups"])}
    (RES / "posthoc.json").write_text(json.dumps(o, indent=1) + "\n", encoding="utf-8", newline="\n")
    print(json.dumps(o))
