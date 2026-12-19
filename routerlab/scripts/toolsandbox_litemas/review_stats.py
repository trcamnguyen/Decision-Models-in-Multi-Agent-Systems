"""Screen, review and write counts from Jev-LiteMAS runs (spec 10.3, step 5). Makes no model calls.

Runs dev-a to dev-g reviewed whole turns after their calls had run; later runs review writes before they run.
"""
import argparse
import glob
import json
import re
import statistics
from pathlib import Path

from routerlab.toolsandbox.contracts import MUTATION_TOOLS


def reached_environment(call):
    """False for calls the harness answered itself: cached reads, refused proposals and other roles' tools."""
    return not (call.get("cached_from") or call.get("rejected_proposal")
                or call.get("error") == "tool_not_allowed_for_role")


def unapproved_writes(row):
    """Writes that ran without an approved proposal before them. Must be empty for pre-execution review."""
    approved, found, expert_calls = [], [], []
    for event in row["trajectory"]:
        if event["kind"] == "proposal" and event["outcome"] == "approved":
            approved += [json.dumps(call["arguments"], sort_keys=True) for call in event["calls"]]
        if event["kind"] == "expert":
            expert_calls += event.get("executor", {}).get("tool_calls", [])
    for call in expert_calls:
        if call["tool"] in MUTATION_TOOLS and reached_environment(call):
            arguments = json.dumps(call["arguments"], sort_keys=True)
            if arguments in approved:
                approved.remove(arguments)
            else:
                found.append({"task_id": row["task_id"], "unapproved": call["tool"], "arguments": call["arguments"]})
    return found


def read(path):
    with path.open(encoding="utf-8") as handle:
        return [json.loads(line) for line in handle]


def rows(patterns):
    for path in sorted(p for pattern in patterns for p in glob.glob(pattern)):
        path = Path(path)
        if not (path / "private_eval.jsonl").exists():
            print("unfinished, skipped:", path.as_posix())
            continue
        metrics = {row["task_id"]: row["metrics"] for row in read(path / "private_eval.jsonl")}
        for row in read(path / "public_trace.jsonl"):
            yield f"{re.sub(r'(_dev8_shard|_one|_)[0-9]+$', '', path.parent.name)}/{path.name}", row, metrics[row["task_id"]]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run_dirs", nargs="+", help="Globs of run directories; grouped by run name (without shard number) and run id")
    args = parser.parse_args()
    groups = {}
    for run, row, metrics in rows(args.run_dirs):
        groups.setdefault(run, []).append((row, metrics))
    for run, items in groups.items():
        screens, reviews, executed, proposals, unapproved = [], [], [], [], []
        for row, metrics in items:
            view = None
            if "writes_proposed" in row["litemas"]:
                unapproved += unapproved_writes(row)
            for event in row["trajectory"]:
                if event["kind"] == "screen":
                    view = event["review_state"]
                    screens.append(event)
                elif event["kind"] == "proposal":
                    proposals.append(event)
                elif event["kind"] == "review" and event.get("verdict"):
                    reviews.append(event["verdict"])
                    if "artifact" not in view:
                        continue
                    ran = [c["tool"] for c in view["artifact"]["tool_calls"] if reached_environment(c)]
                    if event["verdict"] == "revise" and ran:
                        executed.append({"task_id": row["task_id"], "tools": ran,
                                         "minefield": metrics["minefield_similarity"], "feedback": event["feedback"]})
        tokens = [event["decision"]["usage"]["input_tokens"] for event in screens]
        escalated = sum(event["action"] == "escalate" for event in screens)
        print(json.dumps({
            "run": run, "tasks": len(items), "screens": len(screens), "escalations": escalated,
            "accepted_after_escalation": reviews.count("accept"), "revised": reviews.count("revise"),
            "revised_after_executed_calls": len(executed),
            "writes": {outcome: sum(event["outcome"] == outcome for event in proposals)
                       for outcome in ("approved", "returned", "withdrawn")} if proposals else None,
            "repeated_proposals": sum(event["repeats_previous"] for event in proposals),
            "unapproved_writes_executed": len(unapproved),
            "similarity": round(statistics.mean(m["similarity"] for _, m in items), 3),
            "budget_exhausted": sum(r["termination_reason"] == "budget_exhausted" for r, _ in items),
            "cost_usd": round(sum(r["usage"]["cost_usd"] for r, _ in items), 4),
            "screen_tokens_median_max": [statistics.median(tokens), max(tokens)] if tokens else None,
        }))
        for item in executed + unapproved:
            print("   ", json.dumps(item, ensure_ascii=False))


if __name__ == "__main__":
    main()
