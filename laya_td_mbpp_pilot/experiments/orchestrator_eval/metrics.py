"""Metrics (spec 6), cost/latency (6A) and statistics (7) for B0-B6 and A1-A8 on one split.

Inputs only: matrix.csv / raw worker tokens (via baselines.py), decision logs, configs/pricing.yaml,
results/worker_speed.json. Nothing is rerun. Every metric uses the same paired bootstrap resamples
over tasks (10,000, seed 2026).

Cost measures per task (router and worker, input and output kept apart):
  (a) tokens               raw tokens
  (b) M8                   size_b x tokens (blank when size_b is not published: Jev, Luna)
  (c) deployment USD       API price (Jev, Qwen3.8 as reported; Luna tokens x list price); self-hosted:
                           single-request GPU-seconds x Modal price (Drex/Qwen7B L4, PPLX A100-80GB; workers:
                           estimated latency x L4); Laya: CPU-seconds x Modal core price (wall latency x 1 core,
                           assumption). Upper bound vs batched serving.
Worker latency = prompt_tokens / prefill_tps + completion_tokens / decode_tps (results/worker_speed.json).

Usage:  python metrics.py --split dev --tag v2_dev      (A-configs read from logs/<tag>/A*.jsonl)
Writes results/<split>/metrics_<tag>.csv, efficiency_<tag>.csv, per_task_<tag>.csv, pairwise_<tag>.json, summary_<tag>.json
"""
from __future__ import annotations

import argparse
import csv
import itertools
import json
import math

import numpy as np
import yaml
from scipy.stats import binomtest, kendalltau

import baselines
import data
from choice_report import read

ROUTERS = [f"A{i}" for i in range(1, 9)]
BASELINES = ["B0", "B1", "B2", "B3", "B4", "B5", "B6"]
CONFIRMATORY = [("A1", "B2"), ("A2", "B2"), ("A3", "B2"), ("A3", "A7")]


# ------------------------------------------------------------------ per-task table
def load_context():
    config = yaml.safe_load(data.ORCH_CONFIG.read_text(encoding="utf-8"))
    pricing = yaml.safe_load(data.PRICING.read_text(encoding="utf-8"))
    speed = json.loads((data.RESULTS / "worker_speed.json").read_text(encoding="utf-8"))["workers"]
    return config, pricing, speed


def worker_cost(task_id: str, worker: str, speed: dict, pricing: dict) -> dict:
    """Worker tokens, M8, estimated single-request latency and deployment USD for one (task, worker)."""
    look = baselines.lookup(task_id, worker)
    s = speed.get(worker)
    latency = look["worker_in"] / s["prefill_tps"] + look["worker_out"] / s["decode_tps"] if s else math.nan
    return {"w_in": look["worker_in"], "w_out": look["worker_out"], "w_m8_in": look["worker_m8_in"],
            "w_m8_out": look["worker_m8_out"], "w_latency": latency,
            "w_usd": latency * pricing["modal"]["l4_usd_per_second"]}


def router_usd(rid: str, step: dict, config: dict, pricing: dict) -> float:
    basis = pricing["deployment_cost"][rid]["basis"]
    if basis == "api_tokens":
        if step["usd"] is not None:
            return step["usd"]
        p = pricing["routers"][rid]
        return ((step["router_in_tokens"] or 0) * p["in"] + (step["router_out_tokens"] or 0) * p["out"]) / 1e6
    unit = pricing["modal"][pricing["deployment_cost"][rid]["unit"]]
    return (step["latency_s"] or 0) * unit


def a_rows(rid: str, tag: str, split: str, config: dict, pricing: dict, speed: dict) -> list[dict]:
    eps = {e["task_id"]: e for e in read(tag, rid)}
    size = config["routers"][rid].get("size_b")
    size = size if isinstance(size, (int, float)) else None
    rows = []
    for t in data.split_ids()[split]:
        e = eps.get(t)
        if e is None:
            raise SystemExit(f"{rid}: {t} missing from logs/{tag}")
        s = e["steps"][0]
        valid = s["choice"] is not None
        w = worker_cost(t, s["choice"], speed, pricing) if valid else \
            {"w_in": 0, "w_out": 0, "w_m8_in": 0, "w_m8_out": 0, "w_latency": 0.0, "w_usd": 0.0}
        r_in, r_out = s["router_in_tokens"] or 0, s["router_out_tokens"] or 0
        rows.append({"config": rid, "task_id": t, "choice": s["choice"] or "", "invalid": int(not valid),
                     "pass": e["outcome"]["pass"], "error_type": s["error_type"] or "", "retries": s["retries"],
                     "prob_chosen": (s["probs"] or {}).get(s["choice"]) if valid and s["probs"] else None,
                     "r_in": r_in, "r_out": r_out, "r_in_laya": s["router_in_tokens_laya"],
                     "r_m8_in": size * r_in if size else None, "r_m8_out": size * r_out if size else None,
                     "r_latency": s["latency_s"], "r_usd": router_usd(rid, s, config, pricing), **w})
    return rows


def b_rows(cfg: str, split: str, pricing: dict, speed: dict) -> list[dict]:
    rows = []
    for t in data.split_ids()[split]:
        row = baselines.baseline_row(cfg, t)
        if cfg == "B5":
            w = {k: None for k in ("w_in", "w_out", "w_m8_in", "w_m8_out", "w_latency", "w_usd")}
        elif cfg == "B0":
            parts = [worker_cost(t, x, speed, pricing) for x in data.pool()]
            w = {k: float(np.mean([p[k] for p in parts])) for k in parts[0]}
        else:
            w = worker_cost(t, row["choice"], speed, pricing)
        rows.append({"config": cfg, "task_id": t, "choice": row["choice"], "invalid": 0, "pass": row["pass"],
                     "error_type": "", "retries": 0, "prob_chosen": None, "r_in": 0, "r_out": 0, "r_in_laya": 0,
                     "r_m8_in": 0, "r_m8_out": 0, "r_latency": 0.0, "r_usd": 0.0, **w})
    return rows


# ------------------------------------------------------------------ metrics
def ece(conf: np.ndarray, correct: np.ndarray, bins: int = 10) -> tuple[float, list[dict]]:
    edges = np.linspace(0, 1, bins + 1)
    total, table = 0.0, []
    for lo, hi in zip(edges[:-1], edges[1:]):
        m = (conf > lo) & (conf <= hi) if lo > 0 else (conf >= lo) & (conf <= hi)
        if m.any():
            gap = abs(conf[m].mean() - correct[m].mean())
            total += m.mean() * gap
            table.append({"bin": [float(lo), float(hi)], "n": int(m.sum()), "conf": float(conf[m].mean()),
                          "acc": float(correct[m].mean())})
    return float(total), table


def cohen_kappa(a: list[str], b: list[str]) -> float:
    cats = sorted(set(a) | set(b))
    n = len(a)
    po = sum(x == y for x, y in zip(a, b)) / n
    pe = sum((a.count(c) / n) * (b.count(c) / n) for c in cats)
    return 1.0 if pe == 1 else (po - pe) / (1 - pe)


def entropy_bits(choices: list[str]) -> float:
    valid = [c for c in choices if c]
    if not valid:
        return 0.0
    _, counts = np.unique(valid, return_counts=True)
    p = counts / counts.sum()
    return float(-(p * np.log2(p)).sum())


def main() -> None:
    import warnings
    # all-NaN columns are expected (B3 has no W_B latency; Jev/Luna have no M8): reported blank, not as warnings
    warnings.filterwarnings("ignore", category=RuntimeWarning)
    ap = argparse.ArgumentParser()
    ap.add_argument("--split", choices=data.SPLITS, required=True)
    ap.add_argument("--tag", required=True)
    args = ap.parse_args()
    config, pricing, speed = load_context()
    split, ids = args.split, list(data.split_ids()[args.split])
    n = len(ids)
    table = {c: b_rows(c, split, pricing, speed) for c in BASELINES}
    for r in ROUTERS:
        if read(args.tag, r):
            table[r] = a_rows(r, args.tag, split, config, pricing, speed)

    mat = data.matrix()
    pool = data.pool()
    P = np.array([[mat[t]["pass"][w] for w in pool] for t in ids])            # n x 4
    oracle_v, wd_v, rand_v = P.max(1), P[:, pool.index("W_D")], P.mean(1)
    cls = np.where(P.all(1), "all", np.where(~P.any(1), "none", "discriminating"))
    rng = np.random.default_rng(data.SEED)
    boot = rng.integers(0, n, size=(data.N_BOOT, n))

    def headline(acc_v):
        acc, orc, wd, rnd = acc_v.mean(), oracle_v.mean(), wd_v.mean(), rand_v.mean()
        return {"pass@1": acc, "G": (acc - wd) / (orc - wd) if orc != wd else math.nan,
                "GapClosed": (acc - rnd) / (orc - rnd) if orc != rnd else math.nan, "Regret": orc - acc}

    def boot_ci(acc_v):
        acc_b, orc_b, wd_b, rnd_b = (v[boot].mean(1) for v in (acc_v, oracle_v, wd_v, rand_v))
        with np.errstate(divide="ignore", invalid="ignore"):
            stats = {"pass@1": acc_b, "G": (acc_b - wd_b) / (orc_b - wd_b), "GapClosed": (acc_b - rnd_b) / (orc_b - rnd_b),
                     "Regret": orc_b - acc_b, "delta_vs_B2": acc_b - wd_b}
        return {k: [float(np.nanpercentile(v, 2.5)), float(np.nanpercentile(v, 97.5))] for k, v in stats.items()}

    metric_rows, eff_rows, summary = [], [], {"split": split, "tag": args.tag, "n": n,
                                               "task_classes": {c: int((cls == c).sum()) for c in ("all", "none", "discriminating")}}
    for c, rows in table.items():
        acc_v = np.array([r["pass"] for r in rows], dtype=float)
        h, ci = headline(acc_v), boot_ci(acc_v)
        disc = cls == "discriminating"
        rescued = int(((acc_v == 1) & (wd_v == 0)).sum()) if c != "B0" else None
        broken = int(((acc_v == 0) & (wd_v == 1)).sum()) if c != "B0" else None
        choices = [r["choice"] for r in rows]
        share = {w: choices.count(w) / n for w in pool}
        m = {"config": c, **h, **{f"{k}_ci": v for k, v in ci.items()},
             "acc_discriminating": float(acc_v[disc].mean()) if disc.any() else math.nan,
             "rescued_vs_WD": rescued, "broken_vs_WD": broken,
             **{f"share_{w}": share[w] for w in pool}, "share_invalid": sum(r["invalid"] for r in rows) / n,
             "entropy_bits": entropy_bits(choices) if c.startswith("A") else None,
             "degenerate": max(share.values()) >= 0.9 if c.startswith("A") else None,
             "error_rate": sum(r["invalid"] for r in rows) / n,
             "errors": json.dumps({e: sum(r["error_type"] == e for r in rows) for e in {r["error_type"] for r in rows} if e}),
             "transport_retries": sum(r["retries"] for r in rows)}
        probs = [(r["prob_chosen"], r["pass"]) for r in rows if r["prob_chosen"] is not None]
        if probs and c.startswith("A"):
            e, rel = ece(np.array([p for p, _ in probs]), np.array([y for _, y in probs], dtype=float))
            m["ECE"], summary.setdefault("reliability", {})[c] = e, rel
        metric_rows.append(m)

        if c == "B5":
            continue
        f = lambda k: np.array([r[k] if r[k] is not None else np.nan for r in rows], dtype=float)  # noqa: E731
        r_in, r_out, w_in, w_out = f("r_in"), f("r_out"), f("w_in"), f("w_out")
        sys_tok = r_in + r_out + w_in + w_out
        sys_m8 = f("r_m8_in") + f("r_m8_out") + f("w_m8_in") + f("w_m8_out")
        sys_usd = f("r_usd") + f("w_usd")
        e2e = f("r_latency") + f("w_latency")
        solved = acc_v.sum()

        def per_solved(v):
            vb = np.nansum(v[boot], 1) / np.maximum(acc_v[boot].sum(1), 1)
            return float(np.nansum(v) / solved) if solved else math.nan, [float(np.nanpercentile(vb, 2.5)), float(np.nanpercentile(vb, 97.5))]

        tok_ps, tok_ps_ci = per_solved(sys_tok)
        m8_ps, m8_ps_ci = per_solved(sys_m8)
        eff_rows.append({
            "config": c, "pass@1": h["pass@1"],
            "router_in_mean": np.nanmean(r_in), "router_in_median": np.nanmedian(r_in),
            "router_out_mean": np.nanmean(r_out), "router_out_median": np.nanmedian(r_out),
            "router_in_laya_mean": np.nanmean(f("r_in_laya")),
            "worker_in_mean": np.nanmean(w_in), "worker_in_median": np.nanmedian(w_in),
            "worker_out_mean": np.nanmean(w_out), "worker_out_median": np.nanmedian(w_out),
            "router_token_share": np.nansum(r_in + r_out) / np.nansum(sys_tok),
            "router_usd_share": np.nansum(f("r_usd")) / np.nansum(sys_usd),
            "sys_tokens_mean": np.nanmean(sys_tok), "sys_m8_mean": np.nanmean(sys_m8) if not np.isnan(sys_m8).all() else None,
            "sys_usd_mean": np.nanmean(sys_usd),
            "tokens_per_solved": tok_ps, "tokens_per_solved_ci": tok_ps_ci,
            "m8_per_solved": m8_ps if not np.isnan(sys_m8).all() else None, "m8_per_solved_ci": m8_ps_ci,
            "router_latency_median": np.nanmedian(f("r_latency")), "router_latency_p90": np.nanpercentile(f("r_latency"), 90),
            "e2e_latency_median": np.nanmedian(e2e), "e2e_latency_p90": np.nanpercentile(e2e, 90),
            "_sys": {"a": sys_tok, "b": sys_m8, "c": sys_usd, "pass": acc_v},
        })

    # ratios vs B2, paired bootstrap of cost differences vs B2 (mean and median), ranking robustness
    b2 = next(r for r in eff_rows if r["config"] == "B2")["_sys"]
    for r in eff_rows:
        s = r["_sys"]
        for k in "abc":
            r[f"sys_{k}_vs_B2"] = float(np.nanmean(s[k]) / np.nanmean(b2[k])) if not np.isnan(s[k]).all() else None
            d = s[k] - b2[k]
            if not np.isnan(d).all():
                db = d[boot]
                r[f"diff_{k}_vs_B2_mean_ci"] = [float(np.nanpercentile(np.nanmean(db, 1), q)) for q in (2.5, 97.5)]
                r[f"diff_{k}_vs_B2_median_ci"] = [float(np.nanpercentile(np.nanmedian(db, 1), q)) for q in (2.5, 97.5)]
    # rank only configs that have all three measures (excludes B3: no W_B latency; Jev/Luna: no size -> no M8)
    ranked = [r for r in eff_rows if all(np.isfinite(r["_sys"][k]).all() for k in "abc")]
    ranks = {k: [float(np.mean(r["_sys"][k])) for r in ranked] for k in "abc"}
    summary["cost_rank_kendall_tau"] = {f"{x}-{y}": float(kendalltau(ranks[x], ranks[y]).statistic)
                                        for x, y in (("a", "b"), ("a", "c"), ("b", "c"))}
    summary["cost_rank_configs"] = [r["config"] for r in ranked]
    summary["cost_rank_order"] = {k: [ranked[i]["config"] for i in np.argsort(ranks[k])] for k in "abc"}

    # pairwise: Cohen's kappa between routers; McNemar exact (confirmatory pairs: uncorrected p)
    a_cfgs = [c for c in ROUTERS if c in table]
    kappa = {f"{x}-{y}": cohen_kappa([r["choice"] or "invalid" for r in table[x]], [r["choice"] or "invalid" for r in table[y]])
             for x, y in itertools.combinations(a_cfgs, 2)}
    tests = {}
    for x, y in CONFIRMATORY:
        if x in table and y in table:
            ax = np.array([r["pass"] for r in table[x]]); ay = np.array([r["pass"] for r in table[y]])
            b, c_ = int(((ax == 1) & (ay == 0)).sum()), int(((ax == 0) & (ay == 1)).sum())
            p = binomtest(b, b + c_, 0.5).pvalue if b + c_ else 1.0
            tests[f"{x}_vs_{y}"] = {"delta": float(ax.mean() - ay.mean()), "x_only": b, "y_only": c_, "p_exact_uncorrected": p,
                                    "role": "confirmatory" if split == "test" else "exploratory (dev)"}
    (data.RESULTS / split / f"pairwise_{args.tag}.json").write_text(json.dumps({"kappa": kappa, "mcnemar": tests}, indent=1) + "\n",
                                                                    encoding="utf-8")
    for r in eff_rows:
        r.pop("_sys")
    out = data.RESULTS / split
    for name, rows in (("metrics", metric_rows), ("efficiency", eff_rows)):
        with (out / f"{name}_{args.tag}.csv").open("w", newline="", encoding="utf-8") as fh:
            keys = list(dict.fromkeys(k for r in rows for k in r))
            w = csv.DictWriter(fh, keys, lineterminator="\n")
            w.writeheader()
            w.writerows([{k: (json.dumps(v) if isinstance(v, (list, dict)) else v) for k, v in r.items()} for r in rows])
    with (out / f"per_task_{args.tag}.csv").open("w", newline="", encoding="utf-8") as fh:
        keys = list(next(iter(table.values()))[0])
        w = csv.DictWriter(fh, keys, lineterminator="\n")
        w.writeheader()
        for rows in table.values():
            w.writerows(rows)
    summary["mcnemar"] = tests
    (out / f"summary_{args.tag}.json").write_text(json.dumps(summary, indent=1, default=float) + "\n", encoding="utf-8")

    print(f"{split} n={n} classes={summary['task_classes']}")
    print("config | pass@1 [95% CI] | G | GapClosed | Regret | acc_disc | rescued/broken vs W_D | error | ECE")
    for m in metric_rows:
        lo, hi = m["pass@1_ci"]
        print(f"{m['config']} | {m['pass@1']:.3f} [{lo:.3f}, {hi:.3f}] | {m['G']:.2f} | {m['GapClosed']:.2f} | {m['Regret']:.3f} | "
              f"{m['acc_discriminating']:.2f} | {m['rescued_vs_WD']}/{m['broken_vs_WD']} | {m['error_rate']:.2f} | "
              f"{m.get('ECE', float('nan')):.3f}")


if __name__ == "__main__":
    main()
