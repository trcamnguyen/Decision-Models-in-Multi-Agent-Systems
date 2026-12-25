"""Compare two fresh 22-task ToolSandbox rounds under the existing ETP rubric."""

from __future__ import annotations

import argparse
from collections import Counter
import csv
from pathlib import Path

from report_toolsandbox_maps_parser_study import adjudicate, totals
from run_toolsandbox_maps_parser_study import read, write


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run", type=Path)
    parser.add_argument("--labels", type=Path)
    args = parser.parse_args()
    labels = read(args.labels) if args.labels else {}
    plan = read(args.run / "plan.json")
    groups = {"maps": set(plan["maps_tasks"]), "location": set(plan["location_tasks"])}
    groups["all"] = groups["maps"] | groups["location"]
    first, second = plan["phases"]
    review, rows, summary = [], [], {}
    for method in plan["methods"]:
        arms = {arm: {} for arm in plan["phases"]}
        calls = {arm: Counter() for arm in plan["phases"]}
        for arm, arm_rows in arms.items():
            for task in sorted(groups["all"]):
                path = args.run / method / arm / f"{task}.json"
                if not path.is_file():
                    continue
                record = read(path)
                row, pending = adjudicate(record, labels)
                rows.append(row)
                arm_rows[task] = row
                for event in record["maps_requests"]:
                    outcome = f"http_{event['status']}" if event["outcome"] == "http_error" else event["outcome"]
                    calls[arm][outcome] += 1
                    if event["attempt"] > 1:
                        calls[arm]["retry_attempts"] += 1
                if pending:
                    review.append({"key": f"{method}/{arm}/{task}", **row, "trace_path": str(path)})
        paired = set(arms[first]) & set(arms[second])
        report = {"saved": {arm: len(rows) for arm, rows in arms.items()},
                  "unpaired": sorted(groups["all"] - paired), "maps_requests": calls}
        for group, tasks in groups.items():
            selected = sorted(paired & tasks)
            if not selected:
                continue
            a, b = arms[first], arms[second]
            report[group] = {first: totals([a[t] for t in selected]), second: totals([b[t] for t in selected]),
                             "gains": [t for t in selected if a[t]["pass"] is False and b[t]["pass"] is True],
                             "losses": [t for t in selected if a[t]["pass"] is True and b[t]["pass"] is False]}
        summary[method] = report
    if rows:
        with (args.run / "etp_audit.csv").open("w", encoding="utf-8-sig", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=list(rows[0]))
            writer.writeheader()
            writer.writerows(rows)
    write(args.run / "etp_review.json", review)
    write(args.run / "summary.json", summary)
    print(f"{len(rows)} episodes saved, {len(review)} for manual review")
    for method, result in summary.items():
        print(method, result["saved"], {group: (result[group][first]["passes"], result[group][second]["passes"])
                                        for group in groups if group in result})
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
