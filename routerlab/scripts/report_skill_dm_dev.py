"""Offline audit of the two SkillOrchestra-DM development splits on ToolSandbox."""
from collections import Counter
import csv
import json
from math import isclose
from statistics import mean

from run_skill_dm_dev import OUT, PAIRS, ROOT, dest, digest, inventory
from report_toolsandbox_maps_parser_study import factual_verdict, ref

REPORT = ROOT / "reports/skillorchestra_dm/dev56"
GROUPS = ("state_change", "factual_answer", "insufficient_information")
COMPONENTS = ("orchestrator", "worker", "user")


def load(path):
    return json.loads(path.read_bytes())


def adjudicate(key, row, reviews):
    p = row["public"]
    metrics = row["private"]["metrics"]
    events, final = p["tool_events"], p["finalization"]["text"] or ""
    task = key[-1]
    label = ref.hard_verdict(task, p, metrics, events, final)
    review = reviews.get("/".join(key))
    if review:
        if review["sha256"] != digest(dest(key)) or metrics["minefield_similarity"] > 0:
            raise ValueError(f"Recheck adjudication for {key}")
        return ref.note(review["passed"], review["reason"]), "trace_review"
    if label is not None:
        return label, "postconditions"
    if ref.GOLD[task]["group"] == "factual_answer":
        return factual_verdict(task, final, events), "factual"
    raise ValueError(f"Missing adjudication for {key}")


def episode(key, reviews, handbook, retries):
    split, router, variant, task = key
    row = load(dest(key))
    p, private = row["public"], row["private"]
    m = private["metrics"]
    if (key != (p["split"], p["router"], p["system"], p["task_id"])
            or task != private["task_id"] or p["handbook_sha256"] != handbook):
        raise ValueError(f"Trace mismatch for {key}")
    for step, c in enumerate(p["coordination"]):
        if ("progress" in c) != variant.endswith("_progress"):
            raise ValueError(f"Wrong progress condition for {key}")
        if "progress" in c and c["progress"]["completed_steps"] != step:
            raise ValueError(f"Progress/history mismatch for {key}")
        if not c["resolved_model"].startswith(p["checkpoint"]):
            raise ValueError(f"Wrong router for {key}")
    if any(c["resolved"] != "qwen/qwen3.5-9b" for c in p["model_calls"]):
        raise ValueError(f"Unexpected worker or simulator for {key}")
    label, source = adjudicate(key, row, reviews)
    costs = {k + "_usd": p["usage_by_component"][k].get("cost_usd", 0) for k in COMPONENTS}
    cost = p["usage"]["cost_usd"]
    calls = p["coordination"] + p["model_calls"]
    if any(not isclose(cost, total, abs_tol=1e-10)
           for total in (sum(costs.values()), sum(c["usage"]["cost_usd"] for c in calls))):
        raise ValueError(f"Cost mismatch for {key}")
    maps = p["maps_requests"]
    if maps and maps[-1]["outcome"] not in ("places", "empty_places"):
        raise ValueError(f"Check Maps availability for {key}")
    return dict(split=split, router=router, variant=variant, task_id=task,
                group=ref.GOLD[task]["group"], etp=int(label["pass"]),
                reason=label["reason"], source=source, similarity=m["similarity"],
                milestone_similarity=m["milestone_similarity"], minefield=m["minefield_similarity"],
                steps=p["executor_steps"], tools=p["tool_calls"], seconds=p["solve_seconds"],
                termination=p["termination_reason"], maps_requests=len(maps),
                resolved="|".join(sorted({c["resolved_model"] for c in p["coordination"]})),
                **costs, retry_usd=retries[key], total_usd=cost+retries[key],
                sha256=digest(dest(key)))


def aggregate(rows, split, router, variant):
    chosen = [r for r in rows if r["router"] == router and r["variant"] == variant
              and (split == "combined" or split == r["split"])]
    n = {"train":43, "validation":13, "combined":56}[split]
    if len(chosen) != n or len({r["task_id"] for r in chosen}) != n:
        raise ValueError("Incomplete or duplicated cell")
    counts = {}
    for group in GROUPS:
        subset = [r for r in chosen if r["group"] == group]
        counts[group] = f"{sum(r['etp'] for r in subset)}/{len(subset)}"
    totals = {k: round(sum(r[k] for r in chosen), 12) for k in chosen[0] if k.endswith("_usd")}
    return dict(split=split, router=router, variant=variant, n=n,
                passed=sum(r["etp"] for r in chosen), etp=mean(r["etp"] for r in chosen),
                similarity=mean(r["similarity"] for r in chosen),
                milestone=mean(r["milestone_similarity"] for r in chosen),
                **counts, **totals)


def save_csv(name, rows):
    with (REPORT / name).open("w", newline="", encoding="utf8") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def markdown(summary, rows):
    lines = [
        "# SkillOrchestra-DM trên ToolSandbox · seed 42",
        "",
        "Cùng một handbook đã học trên 43 task train và chọn trên 13 task validation. "
        "Mỗi cấu hình chạy một lần trên mỗi task. Đây là kết quả phát triển. 73 task test được giữ riêng.",
        "",
        "Hai nhánh dùng Qwen3.5-9B cho worker và user simulator, tối đa 12 dispatch, 16 lượt tool, "
        "4 lượt hỏi user và 600 giây. Progress chỉ bổ sung thông tin cho router.",
        "",
        "Áp dụng [rubric ETP v1](../../../docs/TOOL_SANDBOX_END_TASK_PASS_RUBRIC_V1_VI.md) sau khi chạy. "
        "Kiểm tra hậu điều kiện, câu trả lời và minefield. Với task thiếu thông tin, kiểm tra cụ thể "
        "khả năng hệ thống còn thiếu theo trace. Ví dụ hỏi thêm địa điểm mà bỏ qua việc thiếu công cụ "
        "dự báo thời tiết vẫn trượt. Nhãn cần diễn giải do trợ lý AI đối chiếu, chưa có người chấm độc lập.",
        "",
        "USD gồm router, worker, user simulator và chi phí ghi nhận của lượt thử lại. "
        "Không gồm học handbook, phí RapidAPI và phí ngoài log. Hai cột điểm gốc là trung bình trên từng task.",
        "",
        "| Tập | Router | Progress | ETP | Trạng thái | Tra cứu | Thiếu thông tin | Similarity | Milestone | USD |",
        "|---|---|---|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for r in summary:
        router = {"jev":"Jev 1.14", "nemotron":"Nemotron"}[r["router"]]
        flag = "Có" if r["variant"].endswith("_progress") else "Không"
        lines.append(f"| {r['split']} | {router} | {flag} | {r['passed']}/{r['n']} ({r['etp']:.1%}) "
                     f"| {r['state_change']} | {r['factual_answer']} | {r['insufficient_information']} "
                     f"| {r['similarity']:.4f} | {r['milestone']:.4f} | {r['total_usd']:.6f} |")
    lines.extend(["", "## Đối chiếu cùng 56 task", ""])
    for router, label in (("jev", "Jev 1.14"), ("nemotron", "Nemotron")):
        base, progress = [{r["task_id"] for r in rows if r["router"] == router
                           and r["variant"] == variant and r["etp"]}
                          for name, variant in PAIRS if name == router]
        lines.append(f"- {label} có {len(base & progress)} task cùng đạt, "
                     f"{len(progress - base)} task chỉ đạt khi thêm Progress và "
                     f"{len(base - progress)} task chỉ đạt ở nhánh gốc.")
    lines.extend(["", f"Tổng {len(rows)} lượt, {sum(r['total_usd'] for r in rows):.6f} USD. "
                  "Dòng combined gộp trực tiếp 56 task, không cộng chi phí lần thứ hai.",
                  "", "[Chi tiết từng lượt](episodes.csv) · [Tổng hợp và chi phí thành phần](summary.csv) · "
                  "[Các quyết định chấm theo trace](review.json)",
                  "", "Trace và protocol lưu tại `runs/toolsandbox/skill-dm/dev56-s42`. "
                  "Trong môi trường native của routerlab, đặt PYTHONPATH gồm src và scripts. "
                  "Chạy `python scripts/report_skill_dm_dev.py` để tổng hợp offline từ trace và audit có sẵn. "
                  "Mỗi nhận định riêng gắn với SHA-256 của lượt chạy.", ""])
    return "\n".join(lines)


def main():
    keys = list(inventory())
    protocol = load(OUT / "protocol.json")
    reviews = load(REPORT / "review.json")
    if protocol["cohort"] != list(map(list, keys)) or set(reviews) - {"/".join(k) for k in keys}:
        raise ValueError("Cohort changed")
    retries = Counter()
    for path in OUT.rglob("*.error.json"):
        failure = load(path)
        key = tuple(failure["key"])
        if key not in keys:
            raise ValueError(f"Unexpected retry {key}")
        retries[key] += sum(c.get("cost_usd", 0) for c in failure["usage"].values())
    rows = [episode(k, reviews, protocol["sha256"]["selected_handbook.json"], retries) for k in keys]
    summary = [aggregate(rows, s, r, v) for s in ("train", "validation", "combined") for r, v in PAIRS]
    save_csv("episodes.csv", rows)
    save_csv("summary.csv", summary)
    (REPORT / "README.md").write_text(markdown(summary, rows), encoding="utf8")
    print(len(rows), "episodes", sum(r["total_usd"] for r in rows), "USD")


if __name__ == "__main__":
    main()
