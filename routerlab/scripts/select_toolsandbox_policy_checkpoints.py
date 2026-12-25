"""Select natural routing decisions for paired replay without using episode scores."""

import argparse
import json
import re
from collections import Counter
from pathlib import Path

from routerlab.toolsandbox.continuation import device_requirement
from routerlab.toolsandbox.contracts import DEVICE_WRITE_TOOLS, PERSONAL_READ_TOOLS, TRANSACTION_TOOLS, WORLD_READ_TOOLS


CLARIFY = "clarification_specialist"
DEVICE = "device_state_recovery_specialist"
PERSONAL = "personal_context_retriever"
WORLD = "world_information_retriever"
TRANSACTION = "transactional_action_executor"
VERIFY = "outcome_verifier"
ROLE_ORDER = (TRANSACTION, PERSONAL, WORLD, VERIFY, DEVICE)
UNSTABLE_PREFIX_WRITES = {"add_contact", "add_reminder", "send_message_with_phone_number"}


def load_rows(path):
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def role_for(tool, available, original):
    preferred = (
        TRANSACTION if tool in TRANSACTION_TOOLS else
        PERSONAL if tool in PERSONAL_READ_TOOLS else
        WORLD if tool in WORLD_READ_TOOLS else DEVICE
    )
    choices = (VERIFY, preferred, *ROLE_ORDER) if original in (WORLD, PERSONAL) else (preferred, *ROLE_ORDER)
    return next((role for role in choices if role != original and tool in available.get(role, ())), None)


def alternative(step, previous_tools, previous):
    payload, original = step["router_state"], step["action"]
    available = payload["available_tools_by_role"]
    coordination = payload.get("coordination", {})
    current = payload["current_state"]
    pending = payload["handoff"]["pending_reply"]
    if pending and original != "STOP":
        return "continue_with_reply_pending", "STOP", "A deliverable draft was present at the routing decision."
    if pending and original == "STOP":
        return None
    device = current["device"]
    if original != DEVICE:
        for blocker in current["active_blockers"]:
            requirement = device_requirement(blocker["error"])
            if requirement and device[requirement[0]]["value"] is not requirement[1] and available[DEVICE]:
                return "remaining_prerequisite", DEVICE, f"{blocker['tool']} still had a device blocker."

    if original == "STOP":
        requested = [turn["content"] for turn in payload["user_dialogue"] if turn["role"] == "user"]
        question = requested and re.search(r"(?:what|where|who|when|how|which|is my|are my)", requested[0], re.I)
        if pending or not question or not previous_tools:
            return None
        facts = current["tool_facts"]
        if facts and available[VERIFY]:
            return "stop_without_answer", VERIFY, "A factual question had tool evidence but no deliverable reply."
        for event in reversed(previous_tools):
            if not event.get("error"):
                continue
            role = role_for(event["tool"], available, previous)
            if role:
                return "stop_without_answer", role, f"A factual question had an unsuccessful {event['tool']} attempt."
        return None

    if original != CLARIFY and not available.get(original):
        return "empty_role_inventory", CLARIFY, "The chosen execution role had no tool available in this scenario."

    if original == DEVICE:
        for event in reversed(previous_tools):
            requirement = device_requirement(str(event.get("error") or ""))
            if requirement and device[requirement[0]]["value"] is requirement[1]:
                role = role_for(event["tool"], available, original)
                if role:
                    return "after_repair", role, f"The prior {event['tool']} prerequisite was now satisfied."
        prior_repair = any(event["tool"] in DEVICE_WRITE_TOOLS and not event.get("error") for event in previous_tools)
        if prior_repair and previous == DEVICE:
            for event in reversed(previous_tools):
                if event["tool"] not in DEVICE_WRITE_TOOLS:
                    role = role_for(event["tool"], available, original)
                    if role and role != DEVICE:
                        return "after_repair", role, f"Another role could continue the earlier {event['tool']} operation."

    if coordination.get("no_progress_streak", 0) < 1 or original != previous:
        return None
    last = coordination.get("last_outcome") or {}
    blocked = last.get("blocked_tool")
    if blocked:
        role = role_for(blocked, available, original)
        if role:
            return "repeat_without_progress", role, f"Another role offers the named tool {blocked}."
        if all(blocked not in tools for tools in available.values()) and original != CLARIFY:
            return "repeat_without_progress", CLARIFY, "The named tool was unavailable across the scenario."
    for event in reversed(previous_tools):
        tool = event["tool"]
        if event.get("source_role") != original or tool in DEVICE_WRITE_TOOLS:
            continue
        role = role_for(tool, available, original)
        if role:
            return "repeat_without_progress", role, f"Another role could use the recent tool {tool}."
    if original != CLARIFY and last.get("kind") in ("needs_user", "system_blocker"):
        return "repeat_without_progress", CLARIFY, "Repeated dispatch with unresolved input or capability."
    if original == CLARIFY:
        roles = (TRANSACTION, WORLD, PERSONAL)
        if any(set(available.get(role, ())) & TRANSACTION_TOOLS for role in roles):
            return "repeat_without_progress", TRANSACTION, "The clarifier did not progress and a write role was available."
        for role in (PERSONAL, WORLD):
            if available.get(role):
                return "repeat_without_progress", role, "The clarifier did not progress and a lookup role was available."
    return None


def candidates(rows, source):
    result = []
    for row in rows:
        history, previous = [], None
        for step in row["trajectory"]:
            tools = step.get("executor", {}).get("tool_calls", [])
            if step["step"] and ("executor" in step or step["action"] == "STOP") and step["router_state"]["budget"]["executor_steps_remaining"]:
                pick = alternative(step, history, previous)
                if pick:
                    group, action, reason = pick
                    budget = step["router_state"]["budget"]["tool_calls_remaining"]
                    if budget or group not in ("after_repair", "remaining_prerequisite"):
                        result.append({
                            "group": group, "task_id": row["task_id"], "step": step["step"],
                            "original": step["action"], "alternative": action, "reason": reason,
                            "source": source, "archive_key": f"{source}/{row['task_id']}",
                        })
            history.extend(tools)
            previous = step["action"]
            if any(event["tool"] in UNSTABLE_PREFIX_WRITES and not event.get("error") for event in tools):
                break
    return result


def select(pool, limit):
    order = ("continue_with_reply_pending", "stop_without_answer", "after_repair",
             "remaining_prerequisite", "empty_role_inventory", "repeat_without_progress")
    source_order = {"development": 0, "pilot": 1, "supplement": 2}
    pool = sorted(pool, key=lambda case: (source_order[case["source"]], case["step"], case["task_id"]))
    count, group_count = Counter(), Counter()
    chosen = []
    for max_per_task in (1, 2, 3):
        for group in order:
            for case in pool:
                if case["group"] != group or case in chosen or count[case["task_id"]] >= max_per_task:
                    continue
                if any(saved["task_id"] == case["task_id"] and saved["step"] == case["step"] for saved in chosen):
                    continue
                if group_count[group] >= (10 if group != "repeat_without_progress" else 12):
                    continue
                if group == "repeat_without_progress" and sum(
                    saved["task_id"] == case["task_id"] and saved["group"] == group for saved in chosen
                ) >= 2:
                    continue
                chosen.append(case)
                count[case["task_id"]] += 1
                group_count[group] += 1
                if len(chosen) == limit:
                    return chosen
    return chosen


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--development", required=True, type=Path)
    parser.add_argument("--pilot", required=True, type=Path)
    parser.add_argument("--supplement", type=Path)
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--limit", type=int, default=24)
    args = parser.parse_args()
    sources = {"development": load_rows(args.development), "pilot": load_rows(args.pilot)}
    if args.supplement:
        sources["supplement"] = load_rows(args.supplement)
    pool = [case for source, rows in sources.items() for case in candidates(rows, source)]
    cases = [{"id": f"k{i:02}", **case} for i, case in enumerate(select(pool, args.limit), 1)]
    args.out.mkdir(parents=True, exist_ok=True)
    (args.out / "checkpoint_plan.json").write_text(
        json.dumps({"seed": 42, "cases": cases, "eligible": dict(Counter(c["group"] for c in pool))}, indent=2),
        encoding="utf-8",
    )
    combined = {
        f"{source}/{row['task_id']}": {"archive_key": f"{source}/{row['task_id']}", **row}
        for source, rows in sources.items() for row in rows
    }
    selected = sorted({case["archive_key"] for case in cases})
    (args.out / "checkpoint_sources.jsonl").write_text(
        "".join(json.dumps(combined[task], ensure_ascii=False) + "\n" for task in selected), encoding="utf-8"
    )
    print(f"Selected {len(cases)} checkpoints across {len({case['task_id'] for case in cases})} tasks")


if __name__ == "__main__":
    main()
