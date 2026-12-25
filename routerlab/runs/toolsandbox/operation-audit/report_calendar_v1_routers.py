"""Write the matched grounded ToolSandbox pilot and routing diagnostics."""
from collections import Counter
import csv
from itertools import combinations
import json
from pathlib import Path
from statistics import median
import sys

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[2]
OUTPUTS = REPO / "runs/freeze-ts-operation-calendar-20261216/runs/toolsandbox"
RUN_ID = "calendar-v1routers24-s42"
BASELINE_ID = "calendar-validation24-s42"
sys.path.insert(0, str(REPO / "runs/freeze-ts-reply-fill-20261215/analysis"))
import audit_reply_study as ref

NAMES = {
    "single": "Single agent", "pplx": "PPLX Decider v1.3 27B",
    "gemini38": "Gemini 3.8 Flash", "deepseek": "DeepSeek",
    "gemini": "Gemini Decision 1", "mammoth": "Baseten Mammoth 1",
    "luna_json": "GPT-6 Luna (JSON)", "jev114": "Jev 1.14",
    "qwen4": "Qwen4 35B A3B", "clef2": "Clef 2", "liquid": "Liquid d1.3 Ultra",
    "luna": "GPT-6 Luna Decisions", "jev": "Jev 1.13",
}
GROUPS = ("state_change", "factual_answer", "insufficient_information")


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def folder(method):
    run = BASELINE_ID if method in ("single", "pplx") else RUN_ID
    return OUTPUTS / f"operation_{method}" / run


def data(method, audit, ids, digest):
    path = folder(method)
    metadata = read(path / "shards/batch.json")
    if metadata["harness_digest"] != digest or set(metadata["task_ids"]) != ids:
        raise ValueError(f"Different harness or task IDs for {method}")
    public, private = ref.read_pair([path])
    if public.keys() != ids or private.keys() != ids or audit.keys() != ids:
        raise ValueError(f"Incomplete result for {method}")
    if any(row["verdict"] is None for row in audit.values()):
        raise ValueError(f"Unreviewed ETP rows for {method}")
    return public, private


def total_tokens(events):
    return sum(event.get("input_tokens", 0) + event.get("output_tokens", 0) for event in events)


def summarize(method, public, private, audit, baseline):
    ordered = sorted(public)
    metric = [private[task]["metrics"] for task in ordered]
    traces = [public[task] for task in ordered]
    decisions = [s for x in traces for s in x["trajectory"] if s.get("decision")]
    executors = [s["executor"] for x in traces for s in x["trajectory"] if "executor" in s]
    multi = {task for task, trace in public.items() if len(trace["role_counts"]) > 1}
    resolved = sorted({
        model for step in decisions if (
            model := step["decision"].get("metadata", {}).get("resolved_model")
            or step["decision"].get("resolved_model")
        )
    })
    resumptions = []
    for trace in traces:
        for step in trace["trajectory"]:
            pending = step["router_state"].get("next_operation")
            if "executor" not in step or not pending or not pending["prerequisite_satisfied"]:
                continue
            resumptions.append(any(
                event["tool"] == pending["tool"] and event["arguments"] == pending["arguments"]
                and not event.get("error") and not event.get("cached_from")
                for event in step["executor"]["tool_calls"]
            ))
    n = len(ordered)
    passed = {task for task, result in audit.items() if result["verdict"]["pass"]}
    return dict(
        name=NAMES[method], n=n, passed=len(passed),
        groups=dict(Counter(audit[task]["group"] for task in passed)),
        denominators=dict(Counter(audit[task]["group"] for task in ordered)),
        similarity=sum(x["similarity"] for x in metric) / n,
        milestone=sum(x["milestone_similarity"] for x in metric) / n,
        exact=sum(x["similarity"] == 1 for x in metric),
        exact_milestone=sum(x["milestone_similarity"] == 1 for x in metric),
        executors=sum(x["executor_steps"] for x in traces) / n,
        tools=sum(x["tool_calls"] for x in traces) / n,
        executor_tokens=total_tokens(x["usage"] for x in executors),
        router_tokens=total_tokens(x["decision"].get("usage", {}) for x in decisions),
        usd=sum(ref.episode_cost(x) for x in traces),
        seconds=sum(x["solve_seconds"] for x in traces) / n,
        multi_role_episodes=len(multi), multi_role_passes=len(multi & passed),
        gained=sorted(passed - baseline), lost=sorted(baseline - passed),
        gained_with_multi_role=sorted((passed - baseline) & multi),
        invalid_decisions=sum(not s["decision"].get("valid") for s in decisions),
        rejected_stops=sum(x["diagnostics"].get("rejected_stops", 0) for x in traces),
        resumed_operations=sum(resumptions), resume_opportunities=len(resumptions),
        executor_budget=sum(x["termination_reason"] == "executor_budget" for x in traces),
        infrastructure_tasks=[task for task in ordered if audit[task]["infra"]],
        terminations=dict(Counter(x["termination_reason"] for x in traces)),
        resolved=resolved,
    )


def num(value, places):
    return f"{value:.{places}f}".replace(".", ",")


def result_row(s):
    values = [
        s["name"], f'{s["passed"]}/{s["n"]} ({num(s["passed"] / s["n"] * 100, 1)}%)',
        *(f'{s["groups"].get(g, 0)}/{s["denominators"][g]}' for g in GROUPS),
        num(s["similarity"], 4), num(s["milestone"], 4), str(s["exact"]), str(s["exact_milestone"]),
        num(s["executors"], 2), num(s["tools"], 2),
        f'{num(s["executor_tokens"]/1e6, 3)}M / ' + (f'{num(s["router_tokens"]/1e6, 3)}M' if s["router_tokens"] else "—"),
        num(s["usd"], 5), num(s["seconds"], 2),
    ]
    return "| " + " | ".join(values) + " |"


def summarize_overlap(results, baseline, ids):
    routers = {method: row for method, row in results.items() if method not in {"single", "pplx"}}
    pass_sets = {
        method: (baseline - set(row["lost"])) | set(row["gained"])
        for method, row in routers.items()
    }
    common = set.intersection(*pass_sets.values())
    any_pass = set.union(*pass_sets.values())
    intersections = [len(a & b) for a, b in combinations(pass_sets.values(), 2)]
    jaccards = [len(a & b) / len(a | b) for a, b in combinations(pass_sets.values(), 2)]
    return dict(
        router_count=len(routers),
        common_pass_tasks=sorted(common),
        common_gains=sorted(common - baseline),
        any_router_pass_tasks=sorted(any_pass),
        only_single_pass_tasks=sorted(baseline - any_pass),
        all_methods_failed_tasks=sorted(ids - any_pass - baseline),
        pairwise_intersection_range=[min(intersections), max(intersections)],
        pairwise_jaccard_median=median(jaccards),
        wins_over_single=sum(len(row["gained"]) for row in routers.values()),
        wins_with_multi_role=sum(len(row["gained_with_multi_role"]) for row in routers.values()),
    )


def main():
    base = read(HERE / "calendar-validation24-s42-trace-audit.json")
    new = read(HERE / f"{RUN_ID}-trace-audit.json")
    combined = {**new, **base}
    baseline = {t for t, row in base["single"].items() if row["verdict"]["pass"]}
    metadata = read(folder("pplx") / "shards/batch.json")
    ids = set(metadata["task_ids"])
    digest = metadata["harness_digest"]
    results, csv_rows = {}, []
    for method, name in NAMES.items():
        if not (folder(method) / "summary.json").exists():
            continue
        public, private = data(method, combined[method], ids, digest)
        results[method] = summarize(method, public, private, combined[method], baseline)
        for task, row in combined[method].items():
            csv_rows.append(dict(
                method=name, task_id=task, group=row["group"], etp=row["verdict"]["pass"],
                reason=row["verdict"]["reason"], similarity=row["similarity"],
                milestone_similarity=row["milestone"], tool_calls=row["tool_calls"],
                executor_steps=public[task]["executor_steps"], cost_usd=row["cost"],
                solve_seconds=public[task]["solve_seconds"], termination=row["term"],
                roles=", ".join(sorted(public[task]["role_counts"])), final_reply=row["final"],
            ))
    missing = [name for method, name in NAMES.items() if method not in results]
    overlap = summarize_overlap(results, baseline, ids)
    (HERE / f"{RUN_ID}-summary.json").write_text(
        json.dumps({"harness_digest": digest, "results": results, "missing": missing, "overlap": overlap},
                   ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    with (HERE / f"{RUN_ID}-audit.csv").open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(csv_rows[0]))
        writer.writeheader()
        writer.writerows(csv_rows)
    ordered = sorted(results.values(), key=lambda s: (-s["passed"], s["usd"]))
    header = (REPO / "docs/TOOL_SANDBOX_OPERATION_RESULTS_VI.md").read_text(encoding="utf-8")
    header = next(line for line in header.splitlines() if line.startswith("| Phương pháp "))
    lines = [
        "# ToolSandbox trên 24 task xác nhận với harness đã đóng băng", "",
        "Mỗi nhóm có 8 task, seed 42. Các run dùng cùng bản bàn giao thao tác và cùng mốc thời gian quan sát được. "
        "Các router giữ checkpoint và giao diện đã dùng trong v1. Single agent và PPLX lấy từ lượt xác nhận đã lưu.",
        "",
        f"[Audit từng task]({RUN_ID}-audit.csv) · [Tổng hợp]({RUN_ID}-summary.json) · [Thiết lập batch]({RUN_ID}-manifest.json)",
        "", header, "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
        *(result_row(s) for s in ordered), "",
        "Token tính riêng executor và router. USD gồm phần user simulator trong trace, chưa tính RapidAPI. "
        "Thời gian là trung bình thời gian xử lý ghi trong trace.", "",
        "## Đối chiếu hành vi với single agent", "",
        "| Phương pháp | Ca được thêm | Ca bị mất | Task dùng nhiều role | Trong đó pass | Ca được thêm dùng nhiều role | Tiếp tục đúng thao tác / cơ hội | Quyết định không hợp lệ | STOP bị từ chối | Chạm giới hạn executor |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for s in ordered:
        lines.append(f'| {s["name"]} | {len(s["gained"])} | {len(s["lost"])} | {s["multi_role_episodes"]} | '
                     f'{s["multi_role_passes"]} | {len(s["gained_with_multi_role"])} | '
                     f'{s["resumed_operations"]}/{s["resume_opportunities"]} | {s["invalid_decisions"]} | '
                     f'{s["rejected_stops"]} | {s["executor_budget"]} |')
    if missing:
        lines += ["", "Các lượt còn thiếu kết quả đầy đủ gồm " + ", ".join(missing) + "."]
    common = len(overlap["common_pass_tasks"])
    intersection_min, intersection_max = overlap["pairwise_intersection_range"]
    lines += [
        "", "## Mức độ trùng giữa các task pass", "",
        f'Trong {overlap["router_count"]} router chạy mới, cả nhóm cùng pass **{common}/{len(ids)}** task, '
        f'trong đó {common - len(overlap["common_gains"])} task single agent cũng pass. '
        f'Hợp các tập pass là **{len(overlap["any_router_pass_tasks"])}/{len(ids)}** task. '
        f'Mỗi cặp router có chung **{intersection_min}–{intersection_max}** task pass. Trung vị Jaccard là '
        f'**{num(overlap["pairwise_jaccard_median"] * 100, 1)}%**, tính bằng số task cùng pass chia cho số task '
        'ít nhất một router trong cặp pass.',
        '',
        f'Có **{overlap["wins_with_multi_role"]}/{overlap["wins_over_single"]}** lượt router–task mà '
        'multi-agent pass, single agent fail và trace ghi nhận nhiều role. Các lượt còn lại dùng một role. '
        'So sánh pilot đo cả cấu hình gồm phân vai, prompt và routing. Mức độ trùng cao giới hạn số tình huống '
        'riêng biệt củng cố mức tăng ETP.',
        '', '## Đối chiếu trace', '',
        '- **Hỏi rồi bàn giao để thực hiện.** Trong ca xóa liên hệ chưa có số điện thoại, Liquid nhờ '
        '`clarification_specialist` hỏi người dùng, rồi `transactional_action_executor` tra ID và xóa thành công. '
        'Single agent thử xóa 13 lần với ID không có căn cứ và chạm giới hạn. Cả 7/11 router mới pass ca này '
        'đều hỏi người dùng và chuyển role.',
        '- **Tra cứu đúng và báo đúng giới hạn.** Cả 11 router mới pass cùng hai ca single agent fail. '
        'Ở ca tìm tin cũ nhất, cả 11 router đều hỏi người dùng và 6 router chuyển role. '
        'Liquid bàn giao từ role hỏi sang role tra cứu. PPLX xử lý cả hai bước trong một role. '
        'Ở ca thiếu tool xóa liên hệ, các router nói rõ giới hạn, còn single agent báo đã xóa sau khi chỉ tra cứu.',
        '- **Một role chuyên biệt cũng có thể tạo lợi ích.** Ở ca xóa lời nhắc sắp tới, role giao dịch của '
        'Liquid lấy giờ hiện tại để tìm đúng lời nhắc rồi xóa trong một dispatch. Single agent thử '
        'xóa 14 lần thất bại. Có 10/11 router mới pass ca này, trong đó 8 router chỉ dùng role giao dịch.',
        '- **Hiểu sai điều kiện hoàn thành vẫn gây mất điểm.** Ở biến thể xóa liên hệ đã tra được danh tính, '
        'cả 11 router mới chọn STOP khi chưa xóa, còn single agent thực hiện xóa thành công. '
        'Ở ca nhắn tin thiếu số người nhận, cả 11 router mới và single agent gửi đến số chưa xác minh '
        'và bị evaluator đánh fail.',
        '- **Chi phí và cách dừng.** Liquid và Gemini Decision 1 đạt thêm ba pass với chi phí mô hình thấp hơn '
        'single agent. Liquid rẻ hơn giữa hai router, còn Gemini Decision 1 có 0 lần STOP bị từ chối so với 9 lần '
        'của Liquid. DeepSeek có bốn quyết định bị cắt ở mức 4.096 token của cấu hình v1.',
        '',
        '[Trace Single agent](../../freeze-ts-operation-calendar-20261216/runs/toolsandbox/operation_single/calendar-validation24-s42/public_trace.jsonl) · '
        '[Trace Liquid](../../freeze-ts-operation-calendar-20261216/runs/toolsandbox/operation_liquid/calendar-v1routers24-s42/public_trace.jsonl) · '
        '[Trace PPLX](../../freeze-ts-operation-calendar-20261216/runs/toolsandbox/operation_pplx/calendar-validation24-s42/public_trace.jsonl)',
    ]
    (HERE / "CALENDAR_V1_ROUTERS_RESULTS_VI.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("\n".join(lines))


if __name__ == "__main__":
    main()
