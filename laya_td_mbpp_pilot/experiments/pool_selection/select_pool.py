"""GĐ4 – chọn pool theo pool-selection-criteria.md v0.5 (C1–C5, bước 1–6), CHỈ trên dev.

matrix.csv được lọc split == "dev" NGAY KHI NẠP; không hàm nào ở đây nhìn thấy dòng test.
Mỗi metric một hàm, tên kèm mã M#. Mọi bước ngẫu nhiên dùng seed 2026 → chạy lại ra cùng kết quả.

Dùng: python select_pool.py   (ghi kết quả vào results/)
"""
from itertools import combinations
import csv
import json
from pathlib import Path
import sys

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1] / "src"))
from slm_mas.workers.pool import load_pool_config, worker_spec  # noqa: E402

SEED = 2026
N_BOOT = 10_000
GAP_MIN = 0.05            # C1
P_MIN = 0.50              # C2(ii) – đã chốt (2026-12-09), vẫn báo cáo độ nhạy
GAP_GRID = (0.03, 0.05, 0.07)
P_GRID = (0.30, 0.50, 0.70)
KNN_K = 5
EMBED_MODEL, EMBED_REVISION = "BAAI/bge-small-en-v1.5", "5c38ec7c405ec4b44b94cc5a9bb96e735b38267a"
PAIRS = [("W_A", "W_B", "kích thước"), ("W_B", "W_C", "chiến lược"), ("W_C", "W_D", "chuyên môn"),
         ("W_B", "W_E", "họ model"), ("W_D", "W_F", "họ model")]
OUT = HERE / "results"


# ---------------------------------------------------------------- nạp dữ liệu (chỉ dev)
def load_dev():
    with (HERE / "matrix.csv").open(encoding="utf-8") as f:
        rows = [r for r in csv.DictReader(f) if r["split"] == "dev"]   # lọc dev NGAY khi nạp
    split = json.loads((HERE / "split.json").read_text(encoding="utf-8"))
    if [r["task_id"] for r in rows] != sorted(split["dev"], key=lambda t: int(t.split("/")[-1])) or len(rows) != 100:
        raise SystemExit("dev rows in matrix.csv do not match split.json")
    config = load_pool_config()
    workers = [w["id"] for w in config["workers"]]
    size = {w: worker_spec(config, w)["size_b"] for w in workers}
    plus = {w: np.array([int(r[f"{w}_pass_plus"]) for r in rows], dtype=bool) for w in workers}
    base = {w: np.array([int(r[f"{w}_pass_base"]) for r in rows], dtype=bool) for w in workers}
    cost = {w: np.array([float(r[f"{w}_cost"]) for r in rows]) for w in workers}
    rerun = np.array([int(r["W_B_rerun_pass_plus"]) for r in rows], dtype=bool)
    return [r["task_id"] for r in rows], workers, size, plus, base, cost, rerun


# ---------------------------------------------------------------- metric
def m1_accuracy(solved):
    """M1: acc(w) = |S_w| / n."""
    return float(solved.mean())


def m2_bsw_oracle_gap_random(T, plus, cost):
    """M2: BSW(T), Oracle(T), Gap(T), Random(T); BSW hòa → worker có c_w thấp hơn."""
    accs = {w: m1_accuracy(plus[w]) for w in T}
    bsw_w = min(T, key=lambda w: (-accs[w], cost[w].sum(), w))
    oracle = float(np.any([plus[w] for w in T], axis=0).mean())
    return {"bsw_worker": bsw_w, "bsw": accs[bsw_w], "oracle": oracle, "gap": oracle - accs[bsw_w],
            "random": float(np.mean(list(accs.values())))}


def bootstrap_indices(n):
    """Ma trận chỉ số bootstrap dùng chung cho mọi tổ hợp (seed 2026)."""
    return np.random.default_rng(SEED).integers(0, n, size=(N_BOOT, n))


def m3_gap_ci(T, plus, idx):
    """M3: CI 95% percentile của Gap; tính lại cả BSW lẫn Oracle trong mỗi lần lấy mẫu."""
    stack = np.stack([plus[w] for w in T])[:, idx]          # |T| × B × n
    acc = stack.mean(axis=2)                                  # |T| × B
    gaps = stack.any(axis=0).mean(axis=1) - acc.max(axis=0)
    lo, hi = np.percentile(gaps, [2.5, 97.5])
    return float(lo), float(hi)


def m4_noise(plus_b, rerun):
    """M4: ε = số bài dev có pass_plus khác nhau giữa 2 lần chạy W_B."""
    return int((plus_b != rerun).sum())


def m5_unique(w, T, plus):
    """M5: số bài chỉ w giải được trong tổ hợp T."""
    others = np.any([plus[v] for v in T if v != w], axis=0)
    return int((plus[w] & ~others).sum())


def m6_dominated(workers, plus, cost):
    """M6: A bị trội nếu ∃B: S_A ⊆ S_B và c_A ≥ c_B. Trả về {A: [B...]}."""
    out = {}
    for a in workers:
        by = [b for b in workers if b != a and not (plus[a] & ~plus[b]).any() and cost[a].sum() >= cost[b].sum()]
        if by:
            out[a] = by
    return out


def cheapest(T, size, cost):
    """Worker rẻ nhất của T: size_b nhỏ nhất (hòa → c_w nhỏ hơn)."""
    return min(T, key=lambda w: (size[w], cost[w].sum(), w))


def m7_coverage(T, bsw_w, plus, size, cost):
    """M7: p(T) = |S_rẻ ∩ S_BSW| / |S_BSW|."""
    cheap = cheapest(T, size, cost)
    s_bsw = plus[bsw_w]
    return cheap, float((plus[cheap] & s_bsw).sum() / s_bsw.sum())


def m8_cost(w, cost):
    """M8: c_w = Σ_t size_b(w) × (prompt_tokens + completion_tokens)."""
    return float(cost[w].sum())


def m9_oracle_cheapest_cost(T, plus, size, cost):
    """M9: mỗi bài chọn worker có c(w,t) thực tế nhỏ nhất trong số worker giải được;
    không ai giải được → worker rẻ nhất của T. Cộng c(w,t) thực tế."""
    cheap = cheapest(T, size, cost)
    total = 0.0
    for t in range(len(cost[cheap])):
        solvers = [w for w in T if plus[w][t]]
        total += min(cost[w][t] for w in solvers) if solvers else cost[cheap][t]
    return float(total)


def m10_saving(m9, bsw_w, cost):
    """M10: save(T) = 1 − M9(T) / Σ_t c(BSW, t)."""
    return 1.0 - m9 / float(cost[bsw_w].sum())


def m11_output_quality(workers, dev_ids):
    """M11: tỉ lệ extraction_failed và finish_reason=length trên dev, từ log thô."""
    dev = set(dev_ids)
    out = {}
    for w in workers:
        rows = [json.loads(l) for l in (HERE / "main/raw" / f"{w}.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()]
        rows = [r for r in rows if r["task_id"] in dev]
        out[w] = {"extraction_failed": sum(r["extraction_failed"] for r in rows) / len(rows),
                  "truncated": sum(r["finish_reason"] == "length" for r in rows) / len(rows)}
    return out


def embed_dev_prompts(dev_ids):
    """Embedding trường `prompt` (bge-small-en-v1.5, CPU, đã chuẩn hóa) cho các bài dev."""
    from sentence_transformers import SentenceTransformer
    rows = {r["task_id"]: r["prompt"] for r in map(json.loads,
            (HERE.parents[1] / "data/private/mbpp_plus.jsonl").read_text(encoding="utf-8").splitlines()) if r["task_id"] in set(dev_ids)}
    model = SentenceTransformer(EMBED_MODEL, revision=EMBED_REVISION, device="cpu")
    return model.encode([rows[t] for t in dev_ids], normalize_embeddings=True, batch_size=32)


def m12_knn(T, plus, size, cost, emb):
    """M12: router kNN (k=5, cosine, leave-one-out trên dev): chọn worker có tỉ lệ giải cao nhất
    trong 5 láng giềng (hòa → worker rẻ hơn); trả về accuracy và phân bố lựa chọn."""
    sim = emb @ emb.T
    np.fill_diagonal(sim, -np.inf)
    order = sorted(T, key=lambda w: (size[w], cost[w].sum(), w))   # thứ tự rẻ → đắt để phá hòa
    hits, picks = [], {w: 0 for w in T}
    for t in range(len(sim)):
        nb = np.argsort(-sim[t], kind="stable")[:KNN_K]
        rates = {w: plus[w][nb].mean() for w in order}
        choice = max(order, key=lambda w: rates[w])                  # max giữ phần tử đầu khi hòa
        picks[choice] += 1
        hits.append(plus[choice][t])
    return float(np.mean(hits)), picks


def m13_pairs(plus):
    """M13: |S_u \\ S_v| và |S_v \\ S_u| cho các cặp đối chứng."""
    return [{"u": u, "v": v, "axis": axis, "only_u": int((plus[u] & ~plus[v]).sum()),
             "only_v": int((plus[v] & ~plus[u]).sum())} for u, v, axis in PAIRS]


def m14_modal_cost():
    """M14: chi phí Modal thực tế theo cost_log.json (GPU tách nạp/sinh, CPU)."""
    log = json.loads((HERE / "cost_log.json").read_text(encoding="utf-8"))
    by_kind, gpu = {}, {}
    for e in log["entries"]:
        by_kind[e["kind"]] = by_kind.get(e["kind"], 0.0) + e["usd_estimate"]
        if e["kind"] == "gpu_generate" and e.get("tag") == "main":
            gpu[e["model"]] = {"load_s": e["load_s"], "gen_s": e["gen_s"], "total_s": e["seconds"], "usd": e["usd_estimate"]}
    return {"total_usd": log["total_usd_estimate"], "by_kind_usd": by_kind, "main_gpu_by_backbone": gpu}


# ---------------------------------------------------------------- tiêu chí và chọn
def evaluate_combo(T, plus, size, cost, idx, eps, n):
    m2 = m2_bsw_oracle_gap_random(T, plus, cost)
    lo, hi = m3_gap_ci(T, plus, idx)
    cheap, p = m7_coverage(T, m2["bsw_worker"], plus, size, cost)
    m9 = m9_oracle_cheapest_cost(T, plus, size, cost)
    uniq = {w: m5_unique(w, T, plus) for w in T}
    return {"combo": "+".join(T), "k": len(T), **m2, "ci_low": lo, "ci_high": hi, "unique": uniq,
            "cheapest": cheap, "p": p, "m9_cost": m9, "bsw_cost": m8_cost(m2["bsw_worker"], cost),
            "saving": m10_saving(m9, m2["bsw_worker"], cost),
            "c3": any(size[w] <= 3 for w in T) and any(size[w] >= 7 for w in T), "eps_over_n": eps / n}


def criteria(c, eps, gap_min, p_min):
    c1 = c["gap"] >= gap_min - 1e-12 and c["ci_low"] > c["eps_over_n"]
    c2_detail = {w: ("i" if u > eps else ("ii" if (w == c["cheapest"] and c["p"] >= p_min - 1e-12) else None))
                 for w, u in c["unique"].items()}
    return c1, all(c2_detail.values()), c2_detail


def select(combos, eps, n, gap_min, p_min):
    """Bước 4: thỏa C1, C2, C3 → gap lớn nhất; gap chênh ≤ ε/n → M9 thấp hơn → ít worker hơn."""
    ok = []
    for c in combos:
        c1, c2, _ = criteria(c, eps, gap_min, p_min)
        if c1 and c2 and c["c3"]:
            ok.append(c)
    if not ok:
        return None, []
    best_gap = max(c["gap"] for c in ok)
    tied = [c for c in ok if best_gap - c["gap"] <= eps / n + 1e-12]
    return min(tied, key=lambda c: (c["m9_cost"], c["k"], c["combo"])), ok


def main():
    OUT.mkdir(exist_ok=True)
    dev_ids, workers, size, plus, base, cost, rerun = load_dev()
    n = len(dev_ids)
    eps = m4_noise(plus["W_B"], rerun)
    quality = m11_output_quality(workers, dev_ids)
    desc = {w: {"size_b": size[w], "acc_plus": m1_accuracy(plus[w]), "acc_base": m1_accuracy(base[w]),
                "cost_cw": m8_cost(w, cost), **quality[w]} for w in workers}

    dominated = m6_dominated(workers, plus, cost)                         # bước 2
    remaining = [w for w in workers if w not in dominated]
    idx = bootstrap_indices(n)
    combos = [evaluate_combo(list(T), plus, size, cost, idx, eps, n)      # bước 3
              for k in (3, 4) for T in combinations(remaining, k)]
    for c in combos:
        c1, c2, c2_detail = criteria(c, eps, GAP_MIN, P_MIN)
        c.update({"C1": c1, "C2": c2, "C2_detail": c2_detail, "C3": c["c3"]})
    chosen, eligible = select(combos, eps, n, GAP_MIN, P_MIN)            # bước 4

    emb = embed_dev_prompts(dev_ids)
    c5 = None
    if chosen:                                                            # bước 5
        T = chosen["combo"].split("+")
        acc_knn, picks = m12_knn(T, plus, size, cost, emb)
        c5 = {"combo": chosen["combo"], "acc_knn": acc_knn, "bsw": chosen["bsw"], "random": chosen["random"],
              "oracle": chosen["oracle"], "picks": picks, "k": KNN_K, "embedding": f"{EMBED_MODEL}@{EMBED_REVISION}"}
    step6 = None
    if not any(c["C1"] for c in combos):                                  # bước 6
        step6 = sorted(({"combo": c["combo"], "saving": c["saving"], "gap": c["gap"]} for c in combos if c["C2"] and c["C3"]),
                       key=lambda c: -c["saving"])

    sensitivity = []
    for g in GAP_GRID:
        for p in P_GRID:
            sel, ok = select(combos, eps, n, g, p)
            sensitivity.append({"gap_min": g, "p_min": p, "n_eligible": len(ok), "selected": sel["combo"] if sel else None,
                                "gap": sel["gap"] if sel else None})

    combos.sort(key=lambda c: (-c["gap"], c["m9_cost"], c["k"], c["combo"]))
    fields = ["combo", "k", "bsw_worker", "bsw", "oracle", "gap", "ci_low", "ci_high", "random", "cheapest", "p",
              "m9_cost", "bsw_cost", "saving", "C1", "C2", "C3", "unique", "C2_detail"]
    with (OUT / "combos.csv").open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=fields, extrasaction="ignore", lineterminator="\n")
        w.writeheader()
        for c in combos:
            w.writerow({**c, "unique": json.dumps(c["unique"]), "C2_detail": json.dumps(c["C2_detail"])})
    result = {"n_dev": n, "epsilon": eps, "eps_over_n": eps / n, "thresholds": {"gap_min": GAP_MIN, "p_min": P_MIN},
              "workers": desc, "dominated": dominated, "remaining": remaining, "n_combos": len(combos),
              "n_eligible": len(eligible), "selected": chosen and {k: chosen[k] for k in fields},
              "c5": c5, "step6_cost_fallback": step6, "sensitivity": sensitivity, "pairs": m13_pairs(plus),
              "modal_cost": m14_modal_cost(), "seed": SEED, "n_bootstrap": N_BOOT}
    (OUT / "selection.json").write_text(json.dumps(result, indent=1, default=str) + "\n", encoding="utf-8", newline="\n")
    print(json.dumps({k: result[k] for k in ("epsilon", "dominated", "remaining", "n_combos", "n_eligible", "selected", "c5")},
                     indent=1, default=str))


if __name__ == "__main__":
    main()
