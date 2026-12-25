"""Publish the refreshed official table with native baselines and an optional Nemotron run."""

import argparse
import hashlib
from pathlib import Path

from report_toolsandbox_official_maps import (
    GROUPS, NAMES, label_record, metric_row, read_csv, ref, summarize, write_csv,
)
from run_toolsandbox_official_nemotron import METHOD, REFERENCE, ROOT, official


NAME = "NVIDIA Nemotron 3.5 Decision 8B"
NATIVE = ROOT / "runs/toolsandbox/native-systems/paired-s42/official-baseline-metrics-audit.json"
DISPLAY = {**NAMES, METHOD: NAME, "magentic": "Magentic-One", "skill-test": "SkillOrchestra"}


def native_rows(method, records):
    return [{"method": method, "task_id": task, "group": item["group"], "etp": item["etp"],
             "reason": item["reason"], "source": item["source_dir"], "similarity": item["score"],
             "milestone_similarity": item["milestone"], "executor_steps": item["executors"],
             "tool_calls": item["tools"], "executor_tokens": item["executor_tokens"],
             "router_tokens": item["router_tokens"], "cost_usd": item["usd"], "solve_seconds": item["seconds"],
             "termination": item["termination"], "final_reply": None} for task, item in records.items()]


def new_rows(run, label_path):
    plan = official.pilot.read(run / "plan.json")
    labels = official.pilot.read(label_path) if label_path.is_file() else {}
    rows, pending = [], []
    paths = [(task, official.maps.result_path(run, METHOD, official.ARM, task)) for task in plan["task_ids"]]
    for task, path in paths:
        if not path.is_file():
            continue
        record = official.pilot.read(path)
        row, review = label_record(record, labels)
        if (row["task_id"] != task or row["method"] != METHOD or row["normalized_blockers"]
                or any(e["endpoint"] != plan["maps_endpoint"] for e in record["maps_requests"])):
            raise ValueError(f"Unexpected Nemotron trace provenance in {path}")
        if review or row["pass"] is None:
            pending.append({"key": f"{METHOD}/{official.ARM}/{task}", **row, "trace_path": str(path)})
        rows.append(metric_row(METHOD, task, row["pass"], row["reason"], plan["checkpoint"],
                               record["trace"], record["evaluation"]))
    official.pilot.write(run / "review-queue.json", pending)
    write_csv(run / "etp-audit.csv", rows)
    print(f"Nemotron {len(rows)}/{len(paths)} episodes, {len(pending)} ETP reviews pending", flush=True)
    return rows if len(rows) == len(paths) and not pending else []


def result_line(method, rows, split):
    r = summarize(rows)
    n = r["episodes"]
    groups = [f"{r['group_passes'].get(group, 0)}/{r['group_sizes'][group]}" for group in GROUPS]
    routers = f"{r['router_tokens']/1e6:.3f}M" if r["router_tokens"] else "—"
    cells = [DISPLAY[method], split, f"{r['etp']}/{n} ({r['etp']/n:.1%})", *groups,
             f"{r['mean_similarity']:.4f}", f"{r['mean_milestone_similarity']:.4f}",
             str(r["similarity_exact_one"]), str(r["milestone_similarity_exact_one"]),
             f"{r['mean_executor_steps']:.2f}", f"{r['mean_tool_calls']:.2f}",
             f"{r['executor_tokens']/1e6:.3f}M / {routers}", f"{r['cost_usd']:.5f}", f"{r['mean_seconds']:.2f}"]
    return "| " + " | ".join(cells) + " |"


def table_heading():
    return ["| Phương pháp | Tập | ETP | Thay đổi trạng thái | Tra cứu | Thiếu thông tin | Similarity | Milestone similarity | Similarity = 1 | Milestone similarity = 1 | Executor TB | Tool call TB | Token executor / router | USD | Giây/task |",
            "|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|"]


def order(rows, methods):
    return sorted(methods, key=lambda method: (-sum(row["etp"] for row in rows[method]),
                                                -sum(row["similarity"] for row in rows[method]), DISPLAY[method]))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--nemotron", type=Path)
    parser.add_argument("--labels", type=Path)
    args = parser.parse_args()
    rows = {}
    for row in read_csv(REFERENCE / "audit-129.csv"):
        for field in ("executor_steps", "tool_calls", "executor_tokens", "router_tokens"):
            row[field] = int(row[field])
        for field in ("similarity", "milestone_similarity", "cost_usd", "solve_seconds"):
            row[field] = float(row[field])
        row["etp"] = row["etp"] == "True"
        rows.setdefault(row["method"], []).append(row)
    if len(rows) != 13 or any(len(items) != 129 for items in rows.values()):
        raise ValueError("Incomplete Maps-refreshed comparison")
    native = official.pilot.read(NATIVE)
    if len(native["magentic"]) != 129 or len(native["skill-test"]) != 73:
        raise ValueError("Unexpected native baseline sizes")
    rows.update({method: native_rows(method, native[method]) for method in ("magentic", "skill-test")})
    run_rows = new_rows(args.nemotron, args.labels or args.nemotron / "etp_labels.json") if args.nemotron else []
    if run_rows:
        rows[METHOD] = run_rows
    ids_129 = set(ref.GOLD)
    test_ids = set(native["skill-test"])
    for method, items in rows.items():
        expected = test_ids if method == "skill-test" else ids_129
        if {r["task_id"] for r in items} != expected or len(items) != len(expected):
            raise ValueError(f"Unexpected dataset coverage for {method}")
    matched = {method: [r for r in items if r["task_id"] in test_ids] for method, items in rows.items()}
    full = ["single_cap7", *order(rows, set(rows) - {"single_cap7", "skill-test"})]
    intro = ["# ToolSandbox sau cập nhật Maps Data3 với các baseline điều phối", "",
             "Magentic-One có đủ 129 task. SkillOrchestra được báo cáo trên 73 task test giữ lại sau khi "
             "học và chọn handbook. Bảng 73 task bên dưới dùng cùng `task_id` cho mọi phương pháp.", "",
             "Hai baseline dùng vòng điều phối riêng. Cột token của chúng là worker và orchestrator. "
             "Chi phí gồm model executor/worker, router/orchestrator và user simulator theo trace, "
             "chưa tính RapidAPI hoặc chi phí học và chọn handbook. Thời gian hai baseline đã trừ chờ "
             "gửi request theo giới hạn chạy đồng thời. Các lượt Maps mới có cache nên số giây/task "
             "là số liệu mô tả theo từng giao thức.", ""]
    if run_rows:
        checkpoint = run_rows[0]["source"]
        intro.extend([f"Nemotron dùng checkpoint `{checkpoint}` trên OpenRouter Decisions API. "
                      "Chi phí dùng giá thực tế ghi trong trace. Harness, backbone executor và budget "
                      "lấy từ cấu hình đã đóng băng của các decision router.", ""])
    report = [*intro, "## Kết quả trên tập đầy đủ và dòng tham chiếu SkillOrchestra", "", *table_heading(),
              *(result_line(method, rows[method], "129") for method in full),
              result_line("skill-test", rows["skill-test"], "Test 73"), "",
              "## Đối chiếu ghép cặp trên cùng 73 task test", "", *table_heading(),
              *(result_line(method, matched[method], "Test 73") for method in order(matched, matched)), "",
              "[Bảng trước khi thêm baseline](results-129.md) · [Rubric ETP](../../../docs/TOOL_SANDBOX_END_TASK_PASS_RUBRIC_V1_VI.md) · "
              "[Audit baseline](../native-systems/paired-s42/official-baseline-metrics-audit.json) · [Số liệu JSON](results-with-baselines.json)"]
    (REFERENCE / "results-with-baselines.md").write_text("\n".join(report) + "\n", encoding="utf-8")
    official.pilot.write(REFERENCE / "results-with-baselines.json", {
        "native_audit_sha256": hashlib.sha256(NATIVE.read_bytes()).hexdigest(),
        "reported_split": {method: summarize(items) for method, items in rows.items()},
        "matched_test_73": {method: summarize(items) for method, items in matched.items()},
    })
    write_csv(REFERENCE / "audit-with-baselines.csv", [row for items in rows.values() for row in items])
    print(f"Published {len(rows)} methods with matched 73-task comparison", flush=True)


if __name__ == "__main__":
    main()
