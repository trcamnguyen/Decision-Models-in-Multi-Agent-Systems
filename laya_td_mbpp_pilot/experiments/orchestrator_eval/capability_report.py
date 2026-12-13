"""Analysis of the capability conditions C1-C3 against C0, the baselines and the rule routers R1-R3 (test split).

Confirmatory: only the hypothesis of configs/capability_cards.yaml (t1-devknn beats a share-matched random assignment;
one-sided permutation test, Holm over the 8 routers). Everything else is exploratory and carries no correction.

  python capability_report.py               results/test/capability_metrics.csv, capability_analysis.json and the tables of
                                            docs/orchestrator_eval/capability_report.md (text outside the markers is kept)
  python capability_report.py --split dev   dry run of the code on C0 and R1-R3 (dev logs); prints only
"""
from __future__ import annotations

import argparse
import csv
import json
from collections import Counter

import numpy as np
from scipy.stats import binomtest

import capability
import capability_rules
import data
import run
from choice_report import read

POOL = list(data.pool())
VARIANTS = {"C0": "t1-nocost", "C1": "t1-devstats", "C2": "t1-devcat", "C3": "t1-devknn"}
TAGS = {"C1": "cap_devstats", "C2": "cap_devcat", "C3": "cap_devknn"}
RULE = {"C1": "R1", "C2": "R2", "C3": "R3"}
DOC = data.PROJECT / "docs/orchestrator_eval/capability_report.md"
BEGIN, END = "<!-- tables:begin (capability_report.py) -->", "<!-- tables:end -->"


def holm(p: dict[str, float]) -> dict[str, float]:
    out, running = {}, 0.0
    for i, (k, v) in enumerate(sorted(p.items(), key=lambda kv: kv[1])):
        running = max(running, min(1.0, (len(p) - i) * v))
        out[k] = running
    return out


class Stats:
    """All statistics share one set of resamples and one set of permutations over the tasks (seed 2026)."""

    def __init__(self, ids: list[str]):
        self.ids, n = ids, len(ids)
        self.P = np.array([[data.matrix()[t]["pass"][w] for w in POOL] + [0] for t in ids], dtype=float)   # last = invalid
        self.boot = np.random.default_rng(data.SEED).integers(0, n, size=(data.N_BOOT, n))                 # as metrics.py
        rng = np.random.default_rng(data.SEED)
        self.perm = np.array([rng.permutation(n) for _ in range(capability.config()["hypothesis"]["n_permutations"])])
        self.rates_boot = self.P[self.boot].mean(1)

    def ci(self, v: np.ndarray) -> list[float]:
        return [float(x) for x in np.percentile(v[self.boot].mean(1), [2.5, 97.5])]

    def passes(self, choice: np.ndarray) -> np.ndarray:
        return self.P[np.arange(len(self.ids)), choice]

    def share_matched(self, choice: np.ndarray) -> dict:
        """pass@1 minus its mean when the same choices are dealt to the tasks at random."""
        acc, one = self.passes(choice), np.eye(len(POOL) + 1)[choice]
        expected = float(one.mean(0) @ self.P.mean(0))
        lift = float(acc.mean() - expected)
        null = self.P[np.arange(len(self.ids)), choice[self.perm]].mean(1) - expected
        b = acc[self.boot].mean(1) - (one[self.boot].mean(1) * self.rates_boot).sum(1)
        return {"random_expected": expected, "lift": lift, "lift_ci": [float(x) for x in np.percentile(b, [2.5, 97.5])],
                "lift_p": float((1 + (null >= lift - 1e-12).sum()) / (1 + len(null)))}


def load(split: str) -> dict[tuple[str, str], list[dict]]:
    """(config, condition) -> one {choice, pass, first} per task, in split order."""
    ids, out = data.split_ids()[split], {}
    tags = {"C0": "test", **TAGS} if split == "test" else {"C0": "v2_dev"}
    for cond, tag in tags.items():
        for r in capability.config()["routers"]:
            eps = {e["task_id"]: e for e in read(tag, r)}
            if not eps:
                continue
            if set(eps) != set(ids) or len(read(tag, r)) != len(ids):
                raise SystemExit(f"logs/{tag}/{r}.jsonl: expected each {split} task exactly once")
            rows = []
            for t in ids:
                e = eps[t]
                assert e["design"]["card_variant"] == VARIANTS[cond]
                s = e["steps"][0]
                rows.append({"choice": s["choice"], "pass": e["outcome"]["pass"], "first": s["choice"] == s["option_order"][0]})
            out[r, cond] = rows
    for cond, rule in RULE.items():
        out[rule, cond] = [{"choice": w, "pass": data.matrix()[t]["pass"][w], "first": None}
                           for t in ids for w in [capability_rules.choose(rule, t)]]
    return out


def analyse(split: str) -> tuple[list[dict], dict]:
    ids = list(data.split_ids()[split])
    st, table, n = Stats(ids), load(split), len(ids)
    idx = {k: np.array([POOL.index(r["choice"]) if r["choice"] else len(POOL) for r in v]) for k, v in table.items()}
    acc = {k: st.passes(i) for k, i in idx.items()}
    for k, v in table.items():
        assert (acc[k] == np.array([r["pass"] for r in v])).all(), k
    base = {"B1": st.P[:, POOL.index("W_E")], "B2": st.P[:, POOL.index("W_D")]}
    rows = []
    for (c, cond), v in table.items():
        a, i = acc[c, cond], idx[c, cond]
        row = {"config": c, "condition": cond, "card_variant": VARIANTS[cond], "n": n, "pass@1": float(a.mean()), "pass@1_ci": st.ci(a)}
        for b, bv in base.items():
            row |= {f"delta_{b}": float((a - bv).mean()), f"delta_{b}_ci": st.ci(a - bv)}
        row |= st.share_matched(i)
        if c.startswith("A") and cond != "C0":
            z, r = acc[c, "C0"], acc[RULE[cond], cond]
            up, down = int(((a == 1) & (z == 0)).sum()), int(((a == 0) & (z == 1)).sum())
            row |= {"delta_C0": float((a - z).mean()), "delta_C0_ci": st.ci(a - z), "only_new": up, "only_C0": down,
                    "mcnemar_p": float(binomtest(up, up + down, 0.5).pvalue) if up + down else 1.0,
                    "changed_vs_C0": float((i != idx[c, "C0"]).mean()),
                    "rule": RULE[cond], "delta_rule": float((a - r).mean()), "delta_rule_ci": st.ci(a - r),
                    "agree_rule": float((i == idx[RULE[cond], cond]).mean())}
        row |= {f"share_{w}": float((i == k).mean()) for k, w in enumerate(POOL)}
        row |= {"share_invalid": float((i == len(POOL)).mean()),
                "first_option_share": float(np.mean([r["first"] for r in v])) if c.startswith("A") else None}
        rows.append(row)

    h = capability.config()["hypothesis"]
    cond = next(k for k, v in VARIANTS.items() if v == h["variant"])
    p = {r["config"]: r["lift_p"] for r in rows if r["condition"] == cond and r["config"] in h["family"]}
    missing = [c for c in h["family"] if c not in p]
    adj = holm({**p, **{c: 1.0 for c in missing}})                       # a router that was not run still counts in the family
    for r in rows:
        if r["condition"] == cond and r["config"] in p:
            r["lift_p_holm"] = adj[r["config"]]
    near = [float(capability.embeddings()[t] @ capability.embeddings()[capability.dev_neighbors(t, 1)[0]]) for t in ids]
    info = {"split": split, "n": n, "missing_from_family": missing, "holm": adj,
            "pass_at_1_baselines": {k: float(v.mean()) for k, v in base.items()},
            "nearest_dev_cosine": {"median": float(np.median(near)), "share_over_0.9": float(np.mean(np.array(near) > 0.9))},
            "category_sizes": dict(sorted(Counter(capability.category_of(t) for t in ids).items()))}
    return rows, info


# ------------------------------------------------------------------ markdown (decimal comma, as in the main report)
def f3(x, sign=False) -> str:
    return (f"{x:+.3f}" if sign else f"{x:.3f}").replace("-", "−").replace(".", ",")


def est(x, ci, sign=True) -> str:
    return f"{f3(x, sign)} [{f3(ci[0], sign)}; {f3(ci[1], sign)}]"


def pv(p) -> str:
    return "<0,001" if p < 0.001 else f3(p)


def pct(x) -> str:
    return "–" if x is None else f"{100 * x:.0f}%"


def markdown(rows: list[dict], info: dict) -> str:
    def table(head, body):
        return "\n".join(["| " + " | ".join(head) + " |", "|" + "---|" * len(head), *("| " + " | ".join(b) + " |" for b in body)])
    get = {(r["config"], r["condition"]): r for r in rows}
    routers = [c for c in capability.config()["routers"]]
    L = ["### Bảng 1. Giả thuyết đã chốt (XÁC NHẬN): C3 `t1-devknn` so với phân ngẫu nhiên cùng tỉ lệ chọn", "",
         table(["Router", "pass@1", "Kỳ vọng ngẫu nhiên", "Chênh lệch [CI 95%]", "p (một phía)", "p Holm"],
               [[c, f3(r["pass@1"]), f3(r["random_expected"]), est(r["lift"], r["lift_ci"]), pv(r["lift_p"]), pv(r["lift_p_holm"])]
                for c in routers if (r := get.get((c, "C3")))]), "",
         "Mọi bảng dưới đây là **khám phá**: p chưa hiệu chỉnh, không dùng để kết luận xác nhận.", "",
         "### Bảng 2. pass@1 và chênh lệch so với các mốc", "",
         table(["Cấu hình", "Điều kiện", "pass@1 [CI 95%]", "Δ so với B1 (W_E)", "Δ so với B2 (W_D)", "Δ so với ngẫu nhiên cùng tỉ lệ", "p"],
               [[r["config"], r["condition"], est(r["pass@1"], r["pass@1_ci"], False), est(r["delta_B1"], r["delta_B1_ci"]),
                 est(r["delta_B2"], r["delta_B2_ci"]), est(r["lift"], r["lift_ci"]), pv(r["lift_p"])]
                for r in sorted(rows, key=lambda r: (r["config"], r["condition"]))]), "",
         "### Bảng 3. So với C0 (cùng router) và so với router luật dùng cùng thông tin", "",
         table(["Router", "Điều kiện", "Δ so với C0", "Chỉ bản mới đúng / chỉ C0 đúng", "p McNemar", "Đổi quyết định", "Luật",
                "Δ so với luật", "Trùng lựa chọn với luật"],
               [[r["config"], r["condition"], est(r["delta_C0"], r["delta_C0_ci"]), f"{r['only_new']} / {r['only_C0']}", pv(r["mcnemar_p"]),
                 pct(r["changed_vs_C0"]), r["rule"], est(r["delta_rule"], r["delta_rule_ci"]), pct(r["agree_rule"])]
                for r in sorted(rows, key=lambda r: (r["config"], r["condition"])) if "rule" in r]), "",
         "### Bảng 4. Phân bố lựa chọn", "",
         table(["Cấu hình", "Điều kiện", *POOL, "Không hợp lệ", "Chọn phương án đứng đầu"],
               [[r["config"], r["condition"], *(pct(r[f"share_{w}"]) for w in POOL), pct(r["share_invalid"]), pct(r["first_option_share"])]
                for r in sorted(rows, key=lambda r: (r["config"], r["condition"]))])]
    if info["missing_from_family"]:
        L.insert(0, f"**Router chưa chạy (vẫn tính trong họ Holm với p = 1):** {', '.join(info['missing_from_family'])}\n")
    return "\n".join(L)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--split", choices=data.SPLITS, default="test")
    args = ap.parse_args()
    if args.split == "dev":
        rows, info = analyse("dev")
        print(markdown(rows, info), json.dumps(info, indent=1), sep="\n\n")
        return
    run.require_capcards_frozen()
    rows, info = analyse("test")
    out = data.RESULTS / "test"
    keys = list(dict.fromkeys(k for r in rows for k in r))
    with (out / "capability_metrics.csv").open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, keys, lineterminator="\n")
        w.writeheader()
        w.writerows([{k: json.dumps(v) if isinstance(v, list) else v for k, v in r.items()} for r in rows])
    (out / "capability_analysis.json").write_text(json.dumps(info, indent=1) + "\n", encoding="utf-8")
    text = DOC.read_text(encoding="utf-8") if DOC.exists() else f"{BEGIN}\n{END}\n"
    head, rest = text.split(BEGIN)
    DOC.write_text(f"{head}{BEGIN}\n{markdown(rows, info)}\n{END}{rest.split(END)[1]}", encoding="utf-8", newline="\n")
    print(markdown(rows, info), json.dumps(info, indent=1), sep="\n\n")


if __name__ == "__main__":
    main()
