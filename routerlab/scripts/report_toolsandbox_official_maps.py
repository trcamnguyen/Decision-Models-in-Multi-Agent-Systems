"""Merge a Maps-only refresh with official frozen traces and recompute all 129-task metrics."""

from __future__ import annotations

import argparse
from collections import Counter
import csv
from pathlib import Path
import re

from report_toolsandbox_maps_parser_study import adjudicate, ref
from report_calendar_v1_routers import NAMES, total_tokens
from report_full_observe_repeats import values_before
from rerun_toolsandbox_official_maps import ARM, ORIGINAL, pilot


AUDIT = pilot.ROOT / "runs/toolsandbox/operation-audit"
OLD_ROUTER = AUDIT / "full129-observe-repeats-s42-results-audit.csv"
OLD_SINGLE = AUDIT / "full129-single-cap7-observe-s42-comparison.csv"
GROUPS = ("state_change", "factual_answer", "insufficient_information")
NAMES = {**NAMES, "single_cap7": "Single agent cap 7"}


def read_csv(path):
    with path.open(encoding="utf-8-sig", newline="") as handle:
        return list(csv.DictReader(handle))


def write_csv(path, rows):
    if rows:
        with path.open("w", encoding="utf-8-sig", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=list(rows[0]))
            writer.writeheader()
            writer.writerows(rows)


def old_audit():
    rows = [row for row in read_csv(OLD_ROUTER) if row["method"] != "single"]
    rows += [row for row in read_csv(OLD_SINGLE) if row["method"] == "single_cap7"]
    return {(row["method"], row["task_id"]): row for row in rows}


def label_record(record, labels):
    row, needs_review = adjudicate(record, labels)
    row["maps_cache_hits"] = sum(event.get("cached", False) for event in record["maps_requests"])
    row["maps_http_requests"] = sum(event.get("http_attempted", True) for event in record["maps_requests"])
    key = f"{row['method']}/{row['arm']}/{row['task_id']}"
    final = row['final_reply']
    if (key in labels or row["minefield"] or not final or row["group"] != "factual_answer"
            or not row["task_id"].startswith("find_temperature_f_with_location")):
        return row, needs_review
    if "time_diff" in row["task_id"]:
        return row, True
    # The v1 rubric accepts equivalent locations. Data3 may resolve Grand Canyon to North Rim.
    requested = re.split(r"\b(?:feels like|wind chill|maximum|today's range|high:|weather is|conditions are)\b",
                         final.casefold())[0]
    if not re.search(r"grand canyon|north rim", requested):
        return row, needs_review
    answer_values = values_before(requested, r"(?:°\s*|degrees?\s+)?(?:fahrenheit|f)")
    for event in ref.tool_events(record["trace"]):
        if event["tool"] != "search_weather_around_lat_lon" or event.get("error"):
            continue
        args = event["arguments"]
        weather = ref.value(event)
        lat, lon = args.get("latitude"), args.get("longitude")
        if (not isinstance(weather, dict) or weather.get("name", "").casefold() != "north rim"
                or args.get("days", 0) != 0 or not isinstance(lat, (int, float)) or not isinstance(lon, (int, float))
                or abs(lat - 36.23686) > 0.5 or abs(lon + 112.19147) > 0.5):
            continue
        temperature = weather.get("current_temperature")
        if isinstance(temperature, (int, float)) and any(abs(v - (temperature * 1.8 + 32)) <= .55
                                                         for v in answer_values):
            row.update({"pass": True, "reason": "The North Rim observation matches Grand Canyon coordinates and the delivered current Fahrenheit temperature."})
            return row, False
    return row, needs_review


def metric_row(method, task, label, reason, source, public, private):
    metrics = private["metrics"]
    return {"method": method, "task_id": task, "group": ref.GOLD[task]["group"], "etp": label,
            "reason": reason, "source": source, "similarity": metrics["similarity"],
            "milestone_similarity": metrics["milestone_similarity"],
            "executor_steps": public["executor_steps"], "tool_calls": public["tool_calls"],
            "executor_tokens": total_tokens(e["usage"] for e in ref.artifact_events(public)),
            "router_tokens": total_tokens((step.get("decision") or {}).get("usage", {}) for step in public["trajectory"]),
            "cost_usd": ref.episode_cost(public), "solve_seconds": public["solve_seconds"],
            "termination": public["termination_reason"], "final_reply": ref.reply(public)}


def summarize(rows):
    n = len(rows)
    passes = Counter(row["group"] for row in rows if row["etp"])
    return {"episodes": n, "etp": sum(passes.values()), "group_passes": dict(passes),
            "group_sizes": dict(Counter(row["group"] for row in rows)),
            "mean_similarity": sum(row["similarity"] for row in rows) / n,
            "mean_milestone_similarity": sum(row["milestone_similarity"] for row in rows) / n,
            "similarity_exact_one": sum(row["similarity"] == 1 for row in rows),
            "milestone_similarity_exact_one": sum(row["milestone_similarity"] == 1 for row in rows),
            "mean_executor_steps": sum(row["executor_steps"] for row in rows) / n,
            "mean_tool_calls": sum(row["tool_calls"] for row in rows) / n,
            "executor_tokens": sum(row["executor_tokens"] for row in rows),
            "router_tokens": sum(row["router_tokens"] for row in rows),
            "cost_usd": sum(row["cost_usd"] for row in rows),
            "mean_seconds": sum(row["solve_seconds"] for row in rows) / n}


def markdown(results):
    ordered = ["single_cap7", *sorted((k for k in results if k != "single_cap7"),
                                     key=lambda k: (-results[k]["updated"]["etp"], -results[k]["updated"]["mean_similarity"]))]
    entries = ["# Kết quả ToolSandbox sau khi cập nhật Maps Data3", "",
               "Mỗi hàng gồm 18 lượt chạy mới trên Maps Data3 và 111 trace từ bảng chính thức. "
               "Nhóm 18 task được chọn theo tool thực sự khả dụng, kể cả khi agent không gọi Maps. "
               "Các lượt mới dùng parser và cấu hình gốc của từng phương pháp. Chi phí trong bảng gồm executor, "
               "router và user simulator. Phí RapidAPI nằm ngoài phạm vi bảng. Thời gian lấy từ trace của hai đợt "
               "thu dữ liệu, trong đó các lượt mới có thể dùng cache Maps. Cột này là số liệu mô tả, "
               "vì độ trễ dịch vụ và mức độ dùng cache có thể khác nhau.", "",
               "| Phương pháp | ETP /129 | Δ ETP | Thay đổi trạng thái | Tra cứu | Thiếu thông tin | Similarity | Milestone similarity | Similarity = 1 | Milestone similarity = 1 | Executor TB | Tool call TB | Token executor / router | USD | Giây/task |",
               "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|"]
    for method in ordered:
        old, new = (results[method][key] for key in ("original", "updated"))
        groups = [f"{new['group_passes'].get(g, 0)}/{new['group_sizes'][g]}" for g in GROUPS]
        router_tokens = f"{new['router_tokens']/1e6:.3f}M" if new["router_tokens"] else "—"
        cols = [NAMES[method], f"{new['etp']}/129 ({new['etp']/129:.1%})", f"{new['etp']-old['etp']:+d}", *groups,
                f"{new['mean_similarity']:.4f}", f"{new['mean_milestone_similarity']:.4f}",
                str(new["similarity_exact_one"]), str(new["milestone_similarity_exact_one"]),
                f"{new['mean_executor_steps']:.2f}", f"{new['mean_tool_calls']:.2f}",
                f"{new['executor_tokens']/1e6:.3f}M / {router_tokens}", f"{new['cost_usd']:.5f}", f"{new['mean_seconds']:.2f}"]
        entries.append("| " + " | ".join(cols) + " |")
    entries.extend(["", "Δ ETP là chênh lệch số task pass so với hàng cũ. Các số liệu ghép hai đợt thu dữ liệu. "
                    "Mỗi delta phản ánh lượt chạy mới cùng cấu hình của 18 task, bao gồm dao động của model và dịch vụ.", "",
                    "## So sánh trên 18 task Maps", "",
                    "| Phương pháp | ETP cũ | ETP mới | Similarity cũ | Similarity mới |",
                    "|---|---:|---:|---:|---:|"])
    for method in ordered:
        a, b = (results[method][key] for key in ("maps_original", "maps_updated"))
        entries.append(f"| {NAMES[method]} | {a['etp']}/18 | {b['etp']}/18 | {a['mean_similarity']:.4f} | {b['mean_similarity']:.4f} |")
    entries.extend(["",
                    "[Audit 129 task theo phương pháp](audit-129.csv) · [Audit 18 task Maps](maps-audit.csv) · [Số liệu JSON](results-129.json)"])
    return "\n".join(entries) + "\n"


def baseline_comparison(root, merged_rows):
    baseline_file = (pilot.ROOT / "runs/toolsandbox/native-systems/paired-s42/official-baseline-metrics-audit.json")
    if not baseline_file.is_file():
        return
    baseline = pilot.read(baseline_file)
    test_ids = set(baseline["skill-test"])
    if len(test_ids) != 73 or not test_ids <= baseline["magentic"].keys():
        raise ValueError("Unexpected baseline test split")
    result = {}
    for method in ORIGINAL:
        rows = [r for r in merged_rows if r["method"] == method and r["task_id"] in test_ids]
        if len(rows) != len(test_ids):
            raise ValueError(f"Unmatched test task IDs for {method}")
        summary = summarize(rows)
        result[NAMES[method]] = {"etp": summary["etp"], "similarity": summary["mean_similarity"],
                                 "milestone_similarity": summary["mean_milestone_similarity"],
                                 "cost_usd": summary["cost_usd"], "source": "maps-refreshed table"}
    for name, code in (("Magentic-One", "magentic"), ("SkillOrchestra", "skill-test")):
        rows = [baseline[code][task] for task in test_ids]
        result[name] = {"etp": sum(r["etp"] for r in rows), "similarity": sum(r["score"] for r in rows) / len(rows),
                        "milestone_similarity": sum(r["milestone"] for r in rows) / len(rows),
                        "cost_usd": sum(r["usd"] for r in rows), "source": "published baseline audit"}
    pilot.write(root / "comparison-73.json", result)
    report = ["# Đối chiếu sau cập nhật trên cùng 73 task test", "",
              "Các router và single agent cap 7 lấy từ bảng 129 task đã cập nhật Maps. Magentic-One và SkillOrchestra "
              "lấy từ audit baseline đã công bố, trong đó đã ghi các lượt dùng Maps Data3. Chi phí tính theo phần test chung.", "",
              "| Phương pháp | ETP | Similarity | Milestone similarity | USD |",
              "|---|---:|---:|---:|---:|"]
    for name, r in sorted(result.items(), key=lambda item: (-item[1]["etp"], -item[1]["similarity"])):
        report.append(f"| {name} | {r['etp']}/73 | {r['similarity']:.4f} | {r['milestone_similarity']:.4f} | {r['cost_usd']:.5f} |")
    report.extend(["", "[Bảng 129 task](results-129.md) · [Số liệu 73 task](comparison-73.json) · "
                   "[Bảng baseline gốc](../../../docs/TOOL_SANDBOX_OFFICIAL_RESULTS_WITH_BASELINES_VI.md)"])
    (root / "comparison-73.md").write_text("\n".join(report) + "\n", encoding="utf-8")


def checkpoint_markdown(progress, results, total_tasks):
    completed = sum(method["completed"] for method in progress.values())
    lines = ["# Tiến độ cập nhật Maps Data3", "",
             f"Đã lưu {completed}/{len(progress) * total_tasks} lượt chạy có trace và kết quả evaluator. "
             "ETP trên 129 task xuất hiện khi một phương pháp đã chạy và chấm xong toàn bộ mẫu Maps.", "",
             "| Phương pháp | Lượt Maps đã lưu | Chờ chấm ETP | ETP Maps cũ → mới | ETP 129 task cũ → mới |",
             "|---|---:|---:|---:|---:|"]
    for method, state in progress.items():
        result = results.get(method)
        maps_etp = total_etp = "—"
        if result:
            maps_etp = f"{result['maps_original']['etp']}/{total_tasks} → {result['maps_updated']['etp']}/{total_tasks}"
            total_etp = f"{result['original']['etp']}/129 → {result['updated']['etp']}/129"
        lines.append(f"| {NAMES[method]} | {state['completed']}/{total_tasks} | "
                     f"{len(state['pending_review'])} | {maps_etp} | {total_etp} |")
    lines.extend(["", "[Danh sách lượt còn thiếu](audit-progress.json) · [Audit các trace Maps đã lưu](maps-audit.csv)"])
    return "\n".join(lines) + "\n"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run", type=Path)
    parser.add_argument("--labels", type=Path)
    args = parser.parse_args()
    root = args.run
    plan = pilot.read(root / "plan.json")
    ids = set(plan["task_ids"])
    labels = pilot.read(args.labels) if args.labels else {}
    historical = old_audit()
    reviews, rerun_rows, merged_rows, results, progress = [], [], [], {}, {}
    for method in plan["methods"]:
        fresh = {}
        for task in sorted(ids):
            path = root / method / ARM / f"{task}.json"
            if not path.is_file():
                continue
            record = pilot.read(path)
            row, needs_review = label_record(record, labels)
            if (row["task_id"] != task or row["method"] != method or row["arm"] != ARM or row["normalized_blockers"]
                    or any(event["endpoint"] != plan["maps_endpoint"] for event in record["maps_requests"])):
                raise ValueError(f"Unexpected replacement provenance in {path}")
            base = historical[method, task]
            row.update(original_pass=base["etp"] == "True", original_similarity=float(base["similarity"]))
            rerun_rows.append(row)
            if needs_review:
                reviews.append({"key": f"{method}/{ARM}/{task}", **row, "trace_path": str(path)})
            fresh[task] = row, record
        outstanding = {r["task_id"] for r in reviews if r["method"] == method}
        progress[method] = {"completed": len(fresh), "pending_tasks": sorted(ids - fresh.keys()),
                            "pending_review": sorted(outstanding)}
        if fresh.keys() != ids or outstanding or any(row["pass"] is None for row, _ in fresh.values()):
            continue
        public, private = ref.read_pair([ORIGINAL[method]])
        if public.keys() != private.keys() or len(public) != 129 or not ids <= public.keys():
            raise ValueError(f"Historical trace coverage differs for {method}")
        old_rows, new_rows = [], []
        for task in sorted(public):
            base = historical[method, task]
            original = metric_row(method, task, base["etp"] == "True", base["reason"], "official_original",
                                  public[task], private[task])
            old_rows.append(original)
            if task in fresh:
                row, r = fresh[task]
                updated = metric_row(method, task, row["pass"], row["reason"], "maps_data3_rerun",
                                     r["trace"], r["evaluation"])
                new_rows.append(updated)
            else:
                new_rows.append(original)
        merged_rows.extend(new_rows)
        results[method] = {"original": summarize(old_rows), "updated": summarize(new_rows),
                           "maps_original": summarize([r for r in old_rows if r["task_id"] in ids]),
                           "maps_updated": summarize([r for r in new_rows if r["task_id"] in ids]),
                           "maps_gains": [t for t, (r, _) in fresh.items() if r["pass"] and not r["original_pass"]],
                           "maps_losses": [t for t, (r, _) in fresh.items() if not r["pass"] and r["original_pass"]],
                           "maps_requests": {field: sum(row[field] for row, _ in fresh.values()) for field in (
                               "maps_http_requests", "maps_cache_hits", "maps_places", "maps_service_errors",
                               "maps_empty_successes")}}
    write_csv(root / "maps-audit.csv", rerun_rows)
    pilot.write(root / "review-queue.json", reviews)
    pilot.write(root / "audit-progress.json", progress)
    (root / "progress-129.md").write_text(checkpoint_markdown(progress, results, len(ids)), encoding="utf-8")
    if results.keys() == plan["methods"].keys():
        write_csv(root / "audit-129.csv", merged_rows)
        pilot.write(root / "results-129.json", results)
        (root / "results-129.md").write_text(markdown(results), encoding="utf-8")
        baseline_comparison(root, merged_rows)
    print(f"{len(rerun_rows)}/{len(ids)*len(plan['methods'])} results, {len(reviews)} for review, {len(results)} merged methods")


if __name__ == "__main__":
    main()
