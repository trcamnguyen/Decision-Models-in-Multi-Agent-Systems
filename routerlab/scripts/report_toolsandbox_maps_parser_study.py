"""Apply the existing ETP rubric and summarize paired Maps/parser results."""

from __future__ import annotations

import argparse
import csv
import json
from collections import Counter
from pathlib import Path
import sys

from run_toolsandbox_maps_parser_study import LOCATION_CASES, ROOT, read, write

sys.path.insert(0, str(ROOT / "runs/toolsandbox/operation-audit"))
from report_full_observe_repeats import factual_verdict, ref


def adjudicate(record, labels):
    trace, metrics = record["trace"], record["evaluation"]["metrics"]
    task = trace["task_id"]
    group = ref.GOLD[task]["group"]
    final, events = ref.reply(trace), ref.tool_events(trace)
    label = ref.hard_verdict(task, trace, metrics, events, final)
    key = f"{record['method']}/{record['arm']}/{task}"
    if key in labels:
        label = ref.note(*labels[key])
    elif label is None and group == "factual_answer":
        try:
            label = factual_verdict(task, final, events)
        except StopIteration:
            pass
    review = key not in labels and (label is None or (
        group == "factual_answer" and final and not label["pass"] and metrics["similarity"] > 0
    ))
    checks = [(step.get("executor") or {}).get("artifact", {}).get("outcome_check")
              for step in trace["trajectory"]]
    api = record["maps_requests"]
    row = {
        "method": record["method"], "arm": record["arm"], "task_id": task, "group": group,
        "pass": label["pass"] if label else None, "reason": label["reason"] if label else "Review pending",
        "similarity": metrics["similarity"], "milestone_similarity": metrics["milestone_similarity"],
        "termination": trace["termination_reason"], "response_emitted": trace["finalization"]["response_emitted"],
        "steps": trace["executor_steps"], "tool_calls": trace["tool_calls"], "cost": ref.episode_cost(trace),
        "solve_seconds": trace["solve_seconds"], "minefield": metrics["minefield_similarity"] > 0,
        "maps_http_requests": len(api), "maps_places": sum(r["outcome"] == "places" for r in api),
        "maps_service_errors": sum(r["outcome"] not in ("places", "empty_places") for r in api),
        "maps_empty_successes": sum(r["outcome"] == "empty_places" for r in api),
        "normalized_blockers": checks.count("missing_coordinate_source_verified"),
        "demoted_blockers": checks.count("reported_missing_tool_is_available"),
        "final_reply": final,
    }
    return row, review


def totals(rows):
    return {"tasks": len(rows), "passes": sum(r["pass"] is True for r in rows),
            "pending_labels": sum(r["pass"] is None for r in rows),
            "similarity": sum(r["similarity"] for r in rows) / len(rows),
            **{k: sum(r[k] for r in rows) for k in (
                "response_emitted", "steps", "tool_calls", "cost", "solve_seconds", "minefield",
                "maps_http_requests", "maps_places", "maps_service_errors", "maps_empty_successes",
                "normalized_blockers", "demoted_blockers")},
            "termination": dict(Counter(r["termination"] for r in rows))}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run", type=Path)
    parser.add_argument("--labels", type=Path)
    args = parser.parse_args()
    labels = read(args.labels) if args.labels else {}
    root = args.run
    select = lambda name: sorted(p for p in root.glob(f"*/{name}/*.json") if not p.name.endswith(".error.json"))
    rows, review, summary = [], [], {}
    for study in ("maps", "parser"):
        by_method = {}
        for arm in (f"{study}_old", f"{study}_new"):
            for path in select(arm):
                record = read(path)
                row, needs_review = adjudicate(record, labels)
                rows.append(row)
                method, task = row["method"], row["task_id"]
                by_method.setdefault(method, {}).setdefault(arm, {})[task] = row
                if needs_review:
                    review.append({"key": f"{method}/{arm}/{task}", **row, "trace_path": str(path)})
        summary[study] = {}
        for method, records in by_method.items():
            a, b = (records.get(f"{study}_{arm}", {}) for arm in ("old", "new"))
            ids = sorted(a.keys() & b.keys())
            if not ids:
                continue
            planned = read(root / method / "plan.json")[study]
            result = {
                "pending_task_ids": sorted(set(planned) - set(ids)),
                "old": totals([a[task] for task in ids]), "new": totals([b[task] for task in ids]),
                "gained": [task for task in ids if a[task]["pass"] is False and b[task]["pass"] is True],
                "lost": [task for task in ids if a[task]["pass"] is True and b[task]["pass"] is False],
            }
            if study == "parser":
                for title, tasks in (("location", LOCATION_CASES), ("controls", set(planned) - LOCATION_CASES)):
                    subset = sorted(set(ids) & tasks)
                    if subset:
                        result[title] = {"old": totals([a[t] for t in subset]), "new": totals([b[t] for t in subset])}
            summary[study][method] = result
    if rows:
        with (root / "etp_audit.csv").open("w", encoding="utf-8-sig", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=list(rows[0]))
            writer.writeheader()
            writer.writerows(rows)
    write(root / "etp_review.json", review)
    write(root / "summary.json", summary)
    print(f"{len(rows)} episodes, {len(review)} review candidates", flush=True)
    for study, methods in summary.items():
        for method, result in methods.items():
            print(study, method, {key: result[key] for key in ("old", "new", "gained", "lost")})


if __name__ == "__main__":
    main()
