"""Review matched ToolSandbox traces and calculate group-level ETP and model spend."""

from __future__ import annotations

import argparse
from collections import Counter
import json
from pathlib import Path


SNAPSHOT = Path(__file__).resolve().parents[1]
REPO = SNAPSHOT.parents[1]
HERE = Path(__file__).resolve().parent
SOURCE = REPO / "runs/freeze-ts-20261214-timing/runs/router129/toolsandbox_results_129_audit.json"
RUN_ID = "full129-v2-s42"
METHODS = ("jev114", "single")
GROUPS = ("state_change", "factual_answer", "insufficient_information")


def jsonl(path: Path) -> dict:
    if not path.exists():
        return {}
    data = {}
    with path.open("rb") as stream:
        for line in stream:
            if not line.endswith(b"\n"):
                break
            row = json.loads(line)
            task = row["task_id"]
            if task in data:
                raise ValueError(f"Duplicate task {task} in {path}")
            data[task] = row
    return data


def read_pair(directories: list[Path]) -> tuple[dict, dict]:
    sides = []
    for name in ("public_trace.jsonl", "private_eval.jsonl"):
        side = {}
        for directory in directories:
            rows = jsonl(directory / name)
            if side.keys() & rows.keys():
                raise ValueError(f"Overlapping {name} in {directories}")
            side.update(rows)
        sides.append(side)
    return tuple(sides)


def get_runs(method: str, version: str) -> tuple[dict, dict]:
    if version == "v1":
        if method == "jev114":
            folders = [REPO / "runs/freeze-ts-20261214/runs/jev114-129/s42"]
        else:
            base = REPO / "runs/toolsandbox/toolsandbox_qwen35_9b_single_v5"
            folders = [base / f"{prefix}-single-v5-step12-tool16-s42" for prefix in ("state24", "remaining105")]
    else:
        base = SNAPSHOT / "runs" / method / RUN_ID
        folders = [base] if (base / "summary.json").exists() else sorted(
            p.parent for p in base.glob("shards/*/output/*/shard/private_eval.jsonl")
        )
    return read_pair(folders)


def artifact_events(trace: dict) -> list[dict]:
    return [step["executor"] for step in trace["trajectory"] if "executor" in step]


def tool_events(trace: dict) -> list[dict]:
    return [event for executor in artifact_events(trace) for event in executor["tool_calls"]]


def reply(trace: dict) -> str | None:
    terminal = trace.get("finalization", {})
    if not terminal.get("response_emitted"):
        return None
    artifact_id = terminal["source_artifact_id"]
    return next(
        result["artifact"]["message_to_user"]
        for result in artifact_events(trace)
        if result["artifact"]["artifact_id"] == artifact_id
    )


def simulator_cost(trace: dict) -> float:
    return sum(result["usage"].get("user_simulator_cost_usd", 0) for result in artifact_events(trace))


def episode_cost(trace: dict) -> float:
    return trace["usage"].get("cost_usd", 0) + simulator_cost(trace)


def known_fail(group: str, trace: dict, metrics: dict) -> str | None:
    if metrics["minefield_similarity"] > 0:
        return "official_minefield"
    if group != "state_change" and not reply(trace):
        return "missing_delivered_final_reply"
    if group == "state_change" and not any(
        e.get("mutation") and not e.get("error") for e in tool_events(trace)
    ):
        # A device action can be complete if its requested state is already observed.
        if not any(e["tool"].startswith(("set_", "get_")) for e in tool_events(trace)):
            return "no_observed_state_change"
    return None


def compact_tool(event: dict) -> str:
    args = json.dumps(event.get("arguments"), ensure_ascii=False, separators=(",", ":"))
    value = repr(event.get("result"))
    return f'{event["tool"]}{args} => {event.get("error") or value[:620]}'


def review(args, gold: dict, audit: dict) -> None:
    selected = (args.method,) if args.method else METHODS
    reviewed = {}
    for method in selected:
        public, private = get_runs(method, "v2")
        prior, _ = get_runs(method, "v1")
        counts = Counter()
        rows = {}
        for task, reference in audit.items():
            if reference["criterion"] != args.group or task not in public or task not in private:
                continue
            trace = public[task]
            metrics = private[task]["metrics"]
            reason = known_fail(args.group, trace, metrics)
            if reason:
                counts[reason] += 1
                if not args.all:
                    continue
            counts["reviewed_candidates"] += reason is None
            steps = tool_events(trace)
            final = reply(trace)
            observed_dialogue = trace["trajectory"][-1]["router_state"]["user_dialogue"]
            row = {
                "gold": [g for stage in gold[task]["milestones"] for g in stage if g["rows"]],
                "tools_allowed": gold[task]["tools"],
                "v1_pass": reference["pass"][method],
                "v1_final": reply(prior[task]),
                "v2_final": final,
                "v2_dialogue": [item["content"] for item in observed_dialogue if item["role"] == "user"],
                "v2_events": list(dict.fromkeys(compact_tool(e) for e in steps)),
                "v2_metrics": [round(metrics["milestone_similarity"], 4), metrics["minefield_similarity"]],
                "known_fail": reason,
                "termination": trace["termination_reason"],
            }
            rows[task] = row
        reviewed[method] = rows
        print(f"{method} {args.group}: {dict(counts)}", flush=True)
    target = HERE / f"review_{args.group}.json"
    target.write_text(json.dumps(reviewed, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def analyze(audit: dict) -> None:
    adjudication = json.loads((HERE / "adjudication.json").read_text(encoding="utf-8"))
    reference = json.loads(SOURCE.read_text(encoding="utf-8"))["metrics"]
    output = {"methods": {}, "rubric": "ToolSandbox End-task Pass v1"}
    for method in METHODS:
        v1_trace, v1_eval = get_runs(method, "v1")
        v2_trace, v2_eval = get_runs(method, "v2")
        assert set(v1_trace) == set(v1_eval) == set(v2_trace) == set(v2_eval) == set(audit)
        result = {}
        output["methods"][method] = result
        details = {}
        for task, ref in audit.items():
            group = ref["criterion"]
            metrics = v2_eval[task]["metrics"]
            trace = v2_trace[task]
            assert trace["state_contract"] == "current_state_v2"
            reason = known_fail(group, trace, metrics)
            judged = {"pass": False, "reason": reason} if reason else adjudication[method][task]
            assert trace["termination_reason"] not in {"executor_error", "wall_time"}
            details[task] = {
                "group": group,
                "v1_pass": ref["pass"][method],
                "v2_pass": judged["pass"],
                "v2_reason": judged["reason"],
                "v2_final_response": reply(trace),
                "v1_usd": episode_cost(v1_trace[task]),
                "v2_usd": episode_cost(trace),
                "v1_similarity": v1_eval[task]["metrics"]["similarity"],
                "v2_similarity": metrics["similarity"],
            }
        result["by_group"] = {}
        for group in (*GROUPS, "all"):
            selected = [x for x in details.values() if x["group"] == group or group == "all"]
            row = {
                "tasks": len(selected),
                "v1_pass": sum(x["v1_pass"] for x in selected),
                "v2_pass": sum(x["v2_pass"] for x in selected),
                "gained": sum(x["v2_pass"] and not x["v1_pass"] for x in selected),
                "lost": sum(x["v1_pass"] and not x["v2_pass"] for x in selected),
            }
            for version in ("v1", "v2"):
                for metric in ("usd", "similarity"):
                    row[f"{version}_{metric}"] = sum(x[f"{version}_{metric}"] for x in selected)
                    if metric == "similarity":
                        row[f"{version}_{metric}"] /= len(selected)
            result["by_group"][group] = row
        assert abs(result["by_group"]["all"]["v1_usd"] - reference[method]["usd"]) < 1e-8
        result["tasks"] = details
    (HERE / "comparison.json").write_text(json.dumps(output, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    for method in METHODS:
        for group, row in output["methods"][method]["by_group"].items():
            print(method, group, row)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--group", choices=GROUPS)
    parser.add_argument("--method", choices=METHODS)
    parser.add_argument("--all", action="store_true")
    args = parser.parse_args()
    audit = json.loads(SOURCE.read_text(encoding="utf-8"))["end_task_pass_by_id"]
    if args.group:
        review(args, json.loads((HERE / "gold.json").read_text(encoding="utf-8")), audit)
    else:
        analyze(audit)


if __name__ == "__main__":
    main()
