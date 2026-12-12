"""Run the H1 stages. Real labels are used only by: main, curve, devtest, perm.

  python run_h1.py selftest                       # synthetic labels only
  python run_h1.py main curve devtest             # minutes
  python run_h1.py perm control --jobs 12         # long; resumable (one line per finished unit)
Writes results/<stage>.json or results/<stage>.jsonl.
"""
from __future__ import annotations

import argparse
import json
import subprocess
import time

import numpy as np
from joblib import Parallel, delayed

import probe as p

RES = p.HERE / "results"
N_PERM = 1000
GAINS = (0.0, 0.03, 0.06, 0.09, 0.12)
N_CONTROL = 100
TRAIN_SIZES = (75, 150, 225, 300)


def inputs():
    return {**p.features(), "text": p.texts()}, p.groups()


def commit() -> str:
    g = lambda *a: subprocess.run(["git", *a], cwd=p.HERE, capture_output=True, text=True).stdout.strip()   # noqa: E731
    return g("rev-parse", "HEAD") + ("-dirty" if g("status", "--porcelain", "--", "*.py", "PROTOCOL.md") else "")


def save(name: str, obj: dict) -> None:
    (RES / f"{name}.json").write_text(json.dumps({"commit": commit(), **obj}, indent=1) + "\n", encoding="utf-8", newline="\n")


def summarise(Y, grp, cv, fixed=1) -> dict:
    """fixed = column of the always-chosen worker used as the second baseline (W_D)."""
    t = p.per_task(Y, cv)
    i = np.arange(len(Y))
    return {**p.point(Y, cv), "acc_ci": p.boot_ci(grp, t["probe"]), "delta_ci": p.boot_ci(grp, t["probe"] - t["sb"]),
            "lift_ci": p.lift_ci(grp, Y, t), "delta_vs_WD": float((t["probe"] - Y[:, fixed]).mean()),
            "delta_vs_WD_ci": p.boot_ci(grp, t["probe"] - Y[:, fixed]),
            "delta_per_repeat": [float((Y[i, c] - Y[i, s]).mean()) for c, s in zip(cv["choice"], cv["sb"])],
            "discordant_per_repeat": [int((Y[i, c] != Y[i, s]).sum()) for c, s in zip(cv["choice"], cv["sb"])],
            "share": dict(zip(p.POOL, t["onehot"].mean(0).tolist())),
            "sb_share": dict(zip(p.POOL, np.eye(4)[cv["sb"].ravel()].mean(0).tolist())),
            "best_grid_counts": np.bincount(cv["best"], minlength=7).tolist(), "auc": p.auc(Y, cv)}


# ------------------------------------------------------------------ stages
def stage_main(jobs):
    feat, grp = inputs()
    Y = p.labels()
    cvs = Parallel(n_jobs=min(jobs, 4))(delayed(p.nested_cv)(k, feat, Y, grp) for k in p.PROBES)
    i = np.arange(len(Y))
    out = {"n": len(Y), "pool": p.POOL, "rates": Y.mean(0).tolist(), "oracle": float(Y.max(1).mean()), "random": float(Y.mean()),
           "grids": {k: list(v[1]) for k, v in p.PROBES.items()}, "base_log_loss": p.log_loss(Y, np.tile(Y.mean(0), (len(Y), 1))),
           "probes": {k: summarise(Y, grp, cv) for k, cv in zip(p.PROBES, cvs)}}
    # routers of the orchestrator evaluation on the same tasks (dev log v2_dev + test log), paired with the main probe
    t, ids = p.per_task(Y, cvs[0]), p.task_ids()
    out["routers"] = {}
    for r in [f"A{k}" for k in range(1, 9)]:
        ch = {}
        for tag in ("v2_dev", "test"):
            for l in (p.data.LOGS / tag / f"{r}.jsonl").read_text(encoding="utf-8").splitlines():
                e = json.loads(l)
                ch[e["task_id"]] = p.POOL.index(e["steps"][0]["choice"])
        c = np.array([ch[x] for x in ids])
        tr = {"probe": Y[i, c], "onehot": np.eye(4)[c]}
        out["routers"][r] = {"acc": float(Y[i, c].mean()), "lift": float(Y[i, c].mean() - (tr["onehot"].mean(0) * Y.mean(0)).sum()),
                             "lift_ci": p.lift_ci(grp, Y, tr), "probe_minus_router": float((t["probe"] - Y[i, c]).mean()),
                             "probe_minus_router_ci": p.boot_ci(grp, t["probe"] - Y[i, c])}
    np.savez_compressed(RES / "main_cv.npz", ids=ids, Y=Y, groups=grp,
                        **{f"{k}_{a}": cv[a] for k, cv in zip(p.PROBES, cvs) for a in ("P", "choice", "sb")})
    save("main", out)
    for k, v in out["probes"].items():
        print(k, {a: v[a] for a in ("acc", "sb", "delta", "delta_ci", "lift", "lift_ci", "best_grid_counts")})


def stage_curve(jobs):
    feat, grp = inputs()
    Y = p.labels()
    cvs = Parallel(n_jobs=min(jobs, 4))(delayed(p.nested_cv)("logistic", feat, Y, grp, p.REPEATS, n) for n in TRAIN_SIZES)
    save("curve", {"sizes": {str(n): summarise(Y, grp, cv) for n, cv in zip(TRAIN_SIZES, cvs)}})


def stage_devtest(jobs):
    """Trained on the 100 dev tasks only, scored on the 277 test tasks (the information a dev-tuned router could have)."""
    feat, grp = inputs()
    Y = p.labels()
    nd = len(p.data.split_ids()["dev"])
    tr, te = np.arange(nd), np.arange(nd, len(Y))
    sb = int(Y[tr].mean(0).argmax())
    _, g_te = np.unique(grp[te], return_inverse=True)
    out = {"single_best_dev": p.POOL[sb], "cross_split_groups": len(set(grp[tr]) & set(grp[te]))}
    for k in p.PROBES:
        P, b = p.fit_predict(k, feat, Y, grp, tr, te, p.SEED)
        c = P.argmax(1)
        v = Y[te, c]
        t = {"probe": v, "onehot": np.eye(4)[c]}
        out[k] = {"acc": float(v.mean()), "best_grid": p.PROBES[k][1][b], "share": dict(zip(p.POOL, t["onehot"].mean(0).tolist())),
                  "vs_dev_single_best": float((v - Y[te, sb]).mean()), "vs_dev_single_best_ci": p.boot_ci(g_te, v - Y[te, sb]),
                  "vs_WD": float((v - Y[te, 1]).mean()), "vs_WD_ci": p.boot_ci(g_te, v - Y[te, 1]),
                  "lift": float(v.mean() - (t["onehot"].mean(0) * Y[te].mean(0)).sum()), "lift_ci": p.lift_ci(g_te, Y[te], t)}
    save("devtest", out)


def run_units(name, fn, units, jobs):
    """Append one JSON line per unit; finished units are skipped on restart."""
    path = RES / f"{name}.jsonl"
    done = {tuple(json.loads(l)["unit"]) for l in path.read_text(encoding="utf-8").splitlines() if l.strip()} if path.exists() else set()
    todo, t0 = [u for u in units if tuple(u) not in done], time.time()
    print(f"{name}: {len(done)} done, {len(todo)} to run", flush=True)
    with path.open("a", encoding="utf-8", newline="\n") as f:
        for k, r in enumerate(Parallel(n_jobs=jobs, return_as="generator_unordered")(delayed(fn)(*u) for u in todo), 1):
            f.write(json.dumps(r) + "\n")
            f.flush()
            if k % 50 == 0 or k == len(todo):
                print(f"{name}: {k}/{len(todo)} in {(time.time() - t0) / 60:.1f} min", flush=True)


def perm_unit(kind, i):
    feat, grp = inputs()
    Y = p.labels()[np.random.default_rng([p.SEED, 7, i]).permutation(len(grp))]      # whole outcome rows move between tasks
    cv = p.nested_cv("logistic", feat, Y, grp)
    a = p.auc(Y, cv)
    return {"unit": [kind, i], **p.point(Y, cv), "auc_mean": float(np.mean([a[w] for w in p.POOL]))}


def sigma_for(rates, target):
    """Difficulty spread that reproduces the real share of discriminating tasks when there is no routing signal."""
    d = np.random.default_rng(0).normal(size=20001)
    sig = lambda x: 1 / (1 + np.exp(-x))      # noqa: E731

    def disc(s):
        lo, hi = np.full(4, -60.0), np.full(4, 60.0)
        for _ in range(50):
            a = (lo + hi) / 2
            up = sig(a + s * d[:, None]).mean(0) < rates
            lo, hi = np.where(up, a, lo), np.where(up, hi, a)
        q = sig(a + s * d[:, None])
        return 1 - (q.prod(1) + (1 - q).prod(1)).mean()
    lo, hi = 0.0, 30.0
    for _ in range(40):
        s = (lo + hi) / 2
        lo, hi = (s, hi) if disc(s) > target else (lo, s)
    return s


def control_unit(gain, i, rates, sigma):
    feat, grp = inputs()
    Y, info = p.planted(feat, np.random.default_rng([p.SEED, 8, int(round(gain * 1000)), i]), gain, np.array(rates), sigma)
    cv = p.nested_cv("logistic", feat, Y, grp)
    t = p.per_task(Y, cv)
    return {"unit": [gain, i], **p.point(Y, cv), "delta_ci": p.boot_ci(grp, t["probe"] - t["sb"]), **info}


def stage_perm(jobs):
    run_units("perm", perm_unit, [("perm", i) for i in range(N_PERM)], jobs)


def stage_control(jobs):
    Y = p.labels()                                      # only pass rates and the share of discriminating tasks are used
    rates = Y.mean(0)
    sigma = sigma_for(rates, float((Y.max(1) != Y.min(1)).mean()))
    path = RES / "control.jsonl"
    run_units("control", lambda g, i: control_unit(g, i, rates.tolist(), sigma), [(g, i) for i in range(N_CONTROL) for g in GAINS], jobs)
    save("control_setup", {"rates": rates.tolist(), "sigma": sigma, "gains": GAINS, "n": N_CONTROL, "file": path.name})


def stage_selftest(jobs):
    """Synthetic labels only."""
    feat, grp = inputs()
    rates, n = np.array([.61, .70, .65, .63]), len(grp)
    rng = np.random.default_rng(1)
    for f in p.GroupKFold(5, shuffle=True, random_state=1).split(grp, groups=grp):
        assert not set(grp[f[0]]) & set(grp[f[1]])
    Y0 = (rng.random((n, 4)) < rates).astype(float)
    tr, te = np.arange(0, 250), np.arange(250, n)
    for k in p.PROBES:                                  # leakage: held-out labels must not change held-out predictions
        a, _ = p.fit_predict(k, feat, Y0, grp, tr, te, 1)
        Y1 = Y0.copy()
        Y1[te] = 1 - Y1[te]
        b, _ = p.fit_predict(k, feat, Y1, grp, tr, te, 1)
        assert np.array_equal(a, b), k
    for k, (fn, grid) in p.PROBES.items():              # the fallback grid value reproduces the train-fold single-best
        g = grid[0] if k != "knn" else grid[-1]
        assert (fn(feat, Y0, tr, te, (g,))[0].argmax(1) == Y0[tr].mean(0).argmax()).all(), k
    t0 = time.time()
    cv = p.nested_cv("logistic", feat, Y0, grp)
    print(f"one nested CV ({p.REPEATS} repeats): {time.time() - t0:.1f} s; no signal:", p.point(Y0, cv))
    sigma = sigma_for(rates, .374)
    print("sigma", sigma)
    for g in GAINS:
        rs = Parallel(n_jobs=jobs)(delayed(control_unit)(g, 900 + i, rates.tolist(), sigma) for i in range(jobs))
        print(g, {a: round(float(np.mean([r[a] for r in rs])), 3) for a in ("best_gain", "oracle_gap", "discriminating", "acc", "sb", "delta", "lift", "s")},
              "CI>0:", sum(r["delta_ci"][0] > 0 for r in rs), "/", len(rs))
    Yb = np.random.default_rng(2).permutation(Y0)
    t = p.per_task(Yb, cv)
    assert abs(p.point(Y0, cv)["delta"] - np.mean([(Y0[np.arange(n), c] - Y0[np.arange(n), s]).mean() for c, s in zip(cv["choice"], cv["sb"])])) < 1e-12
    print("ci example", p.boot_ci(grp, t["probe"] - t["sb"]), "selftest OK")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("stages", nargs="+", choices=["selftest", "main", "curve", "devtest", "perm", "control"])
    ap.add_argument("--jobs", type=int, default=12)
    a = ap.parse_args()
    RES.mkdir(exist_ok=True)
    for s in a.stages:
        t = time.time()
        globals()[f"stage_{s}"](a.jobs)
        print(f"[{s}] {(time.time() - t) / 60:.1f} min", flush=True)
