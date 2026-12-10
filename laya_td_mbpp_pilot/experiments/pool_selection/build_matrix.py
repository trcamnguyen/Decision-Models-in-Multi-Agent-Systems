"""GĐ3 – dựng matrix.csv từ main/raw/*.jsonl (đã chấm) và tóm tắt chất lượng output.

matrix.csv: mỗi hàng một task_id (378 bài), cột split (dev/test/excluded), rồi mỗi worker
{w}_pass_plus, {w}_pass_base, {w}_cost với cost = size_b × (prompt_tokens + completion_tokens) (M8).
Thêm W_B_rerun_pass_plus / W_B_rerun_pass_base (chỉ có trên dev) để tính ε (M4).
stage3_summary.json: tỉ lệ extraction_failed và finish_reason=length trên 378 bài (bước 1, M11);
accuracy CHỈ in cho dev (không lộ số liệu test trước GĐ6).
"""
import csv
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1] / "src"))
from slm_mas.workers.pool import load_pool_config, worker_spec  # noqa: E402


def load(name):
    path = HERE / "main/raw" / f"{name}.jsonl"
    rows = [json.loads(l) for l in path.read_text(encoding="utf-8").splitlines() if l.strip()]
    keyed = {r["task_id"]: r for r in rows}
    if len(keyed) != len(rows):
        raise SystemExit(f"{name}: duplicate task rows")
    if any(r["pass_plus"] is None for r in rows):
        raise SystemExit(f"{name}: unscored rows")
    return keyed


def main():
    config = load_pool_config()
    split = json.loads((HERE / "split.json").read_text(encoding="utf-8"))
    split_of = {**{t: "dev" for t in split["dev"]}, **{t: "test" for t in split["test"]}, **{t: "excluded" for t in split["excluded"]}}
    workers = [w["id"] for w in config["workers"]]
    data = {w: load(w) for w in workers}
    rerun = load("W_B_rerun")
    ids = sorted(split_of, key=lambda t: int(t.split("/")[-1]))
    for w in workers:
        if set(data[w]) != set(ids):
            raise SystemExit(f"{w}: has {len(data[w])} tasks, expected {len(ids)}")
    if set(rerun) != set(split["dev"]):
        raise SystemExit("W_B_rerun must cover exactly the 100 dev tasks")
    header = ["task_id", "split"] + [f"{w}_{k}" for w in workers for k in ("pass_plus", "pass_base", "cost")] \
        + ["W_B_rerun_pass_plus", "W_B_rerun_pass_base"]
    with (HERE / "matrix.csv").open("w", newline="", encoding="utf-8") as f:
        out = csv.writer(f, lineterminator="\n")
        out.writerow(header)
        for t in ids:
            row = [t, split_of[t]]
            for w in workers:
                r, size = data[w][t], worker_spec(config, w)["size_b"]
                row += [int(r["pass_plus"]), int(r["pass_base"]), round(size * (r["prompt_tokens"] + r["completion_tokens"]), 4)]
            rr = rerun.get(t)
            row += [int(rr["pass_plus"]), int(rr["pass_base"])] if rr else ["", ""]
            out.writerow(row)
    summary = {}
    for w in workers + ["W_B_rerun"]:
        rows = list((data[w] if w in data else rerun).values())
        dev = [r for r in rows if split_of[r["task_id"]] == "dev"]
        summary[w] = {
            "n": len(rows),
            "extraction_failed_rate": sum(r["extraction_failed"] for r in rows) / len(rows),
            "length_truncated_rate": sum(r["finish_reason"] == "length" for r in rows) / len(rows),
            "infra_retries_max": max(r["infra_retries"] for r in rows),
            "dev_acc_plus": sum(r["pass_plus"] for r in dev) / len(dev),
            "dev_acc_base": sum(r["pass_base"] for r in dev) / len(dev),
        }
    flags = {w: [k for k, lim in (("extraction_failed_rate", .10), ("length_truncated_rate", .05)) if s[k] > lim]
             for w, s in summary.items()}
    (HERE / "stage3_summary.json").write_text(json.dumps({"workers": summary, "flags": flags}, indent=1) + "\n",
                                              encoding="utf-8", newline="\n")
    for w, s in summary.items():
        print(f"{w:10s} n={s['n']:3d} extr_fail={s['extraction_failed_rate']:.3f} length={s['length_truncated_rate']:.3f} "
              f"retries={s['infra_retries_max']} dev_plus={s['dev_acc_plus']:.2f} dev_base={s['dev_acc_base']:.2f} flags={flags[w] or '-'}")


if __name__ == "__main__":
    main()
