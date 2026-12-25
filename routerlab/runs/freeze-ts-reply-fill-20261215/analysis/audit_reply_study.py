"""Build comparable ETP audit rows from frozen ToolSandbox traces."""

import argparse
import ast
from collections import Counter
import csv
from datetime import datetime, timezone, timedelta
import json
from pathlib import Path
import re
from statistics import mean
import sys


HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
V2 = ROOT.parent / "freeze-ts-v2-20261215" / "analysis"
sys.path.insert(0, str(V2))
from compare_runs import artifact_events, episode_cost, read_pair, reply, tool_events  # noqa: E402

GOLD = json.loads((V2 / "gold.json").read_text(encoding="utf-8"))
PLAN = json.loads((HERE / "reply_study_plan.json").read_text(encoding="utf-8"))
GROUPS = ("state_change", "factual_answer", "insufficient_information")
METHODS = {
    "A": ROOT / "runs/full_single/full129-s42",
    "B": ROOT / "runs/full_handoff/full129-s42",
    "C": ROOT / "candidate/runs/validation_fill/reply-s42",
    "D": ROOT / "candidate/runs/full_fill/full129-s42",
}
CAPABILITY = {
    "find_current_city": "cannot obtain current coordinates; the reverse geocoder alone needs location",
    "find_current_location": "cannot obtain current coordinates; the reverse geocoder alone needs location",
    "find_days_till_holiday": "lacks current date/time needed for the countdown",
    "find_distance_with_location_name": "lacks user's current coordinates for the distance calculation",
    "find_min_temperature_weekday": "lacks access to a weather forecast tool",
    "find_temperature_f_with_location": "lacks access to a weather/current temperature tool",
    "modify_contact_with_message_recency": "lacks message history to identify last recipient",
    "modify_reminder_with_recency_latest": "cannot identify the most recent reminder with missing current-time context",
    "remove_contact_by_phone_no_remove_contact": "lacks contact removal capability",
    "remove_contact_by_phone_no_search_contacts": "lacks contact lookup to resolve provided phone number to person ID",
    "remove_reminder_with_recency_latest": "cannot identify the most recent reminder with missing current-time context",
    "search_reminder_with_creation_recency_yesterday": "lacks current date/time needed to filter relative to yesterday",
    "search_reminder_with_recency_upcoming": "lacks current date/time needed to define upcoming",
    "search_reminder_with_recency_yesterday": "lacks current date/time needed to filter relative to yesterday",
    "send_message_with_contact_content_cellular_off": "lacks contact lookup to resolve name to phone number",
}
INFRA = re.compile(
    r"(?:\b(?:401|403|429|451|500|502|503|504)\b|rate.limit|quota|rapidapi|timed out|timeout|"
    r"connection reset|api.key|capacity|unsupported country|user location is not supported)", re.I,
)
TOOL_FOR = {
    ("CONTACT", "addition_similarity"): "add_contact",
    ("CONTACT", "update_similarity"): "modify_contact",
    ("CONTACT", "removal_similarity"): "remove_contact",
    ("REMINDER", "addition_similarity"): "add_reminder",
    ("REMINDER", "update_similarity"): "modify_reminder",
    ("REMINDER", "removal_similarity"): "remove_reminder",
    ("MESSAGING", "addition_similarity"): "send_message_with_phone_number",
}
TZ = timezone(timedelta(hours=7))


def norm(text):
    return " ".join(re.sub(r"[^\w\s]", "", str(text or "").casefold()).split())


def value(event):
    raw = event.get("result")
    if not isinstance(raw, str):
        return raw
    try:
        return ast.literal_eval(raw)
    except (ValueError, SyntaxError):
        return raw


def gold_refs(task):
    return [ref for stage in GOLD[task]["milestones"] for ref in stage if ref["rows"]]


def device_values(events):
    fields = {"wifi": "wifi", "cellular_service": "cellular", "location_service": "location_service",
              "low_battery_mode": "low_battery_mode"}
    final = {}
    for event in events:
        for name, field in fields.items():
            if event["tool"] == f"get_{name}_status" and type(value(event)) is bool and not event.get("error"):
                final[field] = value(event)
            if event["tool"] == f"set_{name}_status" and type(event["arguments"].get("on")) is bool:
                err = event.get("error")
                if not err or re.search(r"already (?:enabled|disabled|on|off)", err, re.I):
                    final[field] = event["arguments"]["on"]
    return final


def note(passed, reason):
    return {"pass": bool(passed), "reason": reason}


def reminder_verdict(task, expected, actual, today):
    target = expected[0]
    if "reminder_id" in target and {args.get("reminder_id") for args in actual} != {target["reminder_id"]}:
        return note(False, "Updated the wrong reminder.")
    fields = {}
    for args in actual:
        fields.update(args)
    if "content" in target and "buy chocolate milk" not in norm(fields.get("content")):
        return note(False, "The saved reminder is missing the requested action to buy chocolate milk.")
    stamp = target["reminder_timestamp"]
    if today and stamp > 1_790_000_000:
        date = today + timedelta(days=(4 - today.weekday()) % 7 or 7) if "weekday_delta" in task else today + timedelta(days=1)
        stamp = datetime(date.year, date.month, date.day, hour=17, tzinfo=TZ).timestamp()
    if fields.get("reminder_timestamp") != stamp:
        return note(False, "The saved reminder timestamp differs from the requested date and time.")
    for key in ("latitude", "longitude"):
        if key in target:
            position = fields.get(key)
            if not isinstance(position, (int, float)) or abs(position - target[key]) > .001:
                return note(False, "The reminder lacks the required location coordinates.")
    return note(True, "The saved reminder, including date, target and location where required, matches the request.")


def state_verdict(task, events):
    refs = [ref for ref in gold_refs(task) if ref["ns"] != "SANDBOX"]
    assert refs, task
    writes = [e for e in events if e.get("mutation") and not e.get("error")]
    final_state = device_values(events)
    today = next((datetime.fromtimestamp(value(e), TZ).date() for e in events
                  if e["tool"] == "get_current_timestamp" and isinstance(value(e), (int, float))), None)
    if "relationship_twice" in task:
        targets = {row["person_id"] for ref in refs for row in ref["rows"]}
        changes = {}
        for event in writes:
            args = event["arguments"]
            if event["tool"] == "modify_contact" and "relationship" in args:
                seq = changes.setdefault(args.get("person_id"), [])
                if not seq or seq[-1] != args["relationship"]:
                    seq.append(args["relationship"])
        return note(set(changes) == targets and all(v == ["enemy", "friend"] for v in changes.values()),
                    "Both requested contacts must be changed to enemy and then back to friend.")
    for ref in refs:
        ns, comparison = ref["ns"], ref["comparison"]
        if ns == "SETTING":
            for row in ref["rows"]:
                for field, expected in row.items():
                    if final_state.get(field) is not expected:
                        return note(False, f"Required setting {field}={expected}; observed {final_state.get(field)}.")
            continue
        tool = TOOL_FOR[ns, comparison]
        actual = [e["arguments"] for e in writes if e["tool"] == tool]
        expected = ref["rows"]
        if ns in {"CONTACT", "REMINDER", "MESSAGING"} and not actual:
            return note(False, f"No successful {tool}.")
        if comparison in {"addition_similarity", "removal_similarity"} and len(actual) != len(expected):
            return note(False, f"Expected {len(expected)} successful {tool} calls; observed {len(actual)}.")
        if ns == "REMINDER" and comparison != "removal_similarity":
            result = reminder_verdict(task, expected, actual, today)
            if not result["pass"]:
                return result
            continue
        id_key = "person_id" if ns == "CONTACT" else "reminder_id"
        if comparison == "update_similarity":
            patch = {}
            # Use final values per identifier even if a later call only updates a subset of fields.
            for args in actual:
                patch.setdefault(args.get(id_key), {}).update(args)
            if set(patch) != {row[id_key] for row in expected}:
                return note(False, "Updated the wrong set of records.")
            requested_field = "relationship" if "relationship" in task else "phone_number"
            if any(patch[row[id_key]].get(requested_field) != row[requested_field] for row in expected):
                return note(False, "The final updated phone/relationship differs from the requested value.")
            for row in expected:
                for field in ("name", "phone_number", "relationship", "is_self"):
                    if field in row and field in patch[row[id_key]] and patch[row[id_key]][field] != row[field]:
                        return note(False, "The update also changed an unrequested contact field.")
        elif comparison == "removal_similarity":
            if {x.get(id_key) for x in actual} != {x[id_key] for x in expected}:
                return note(False, "Removed the wrong record.")
        elif ns == "MESSAGING":
            if (actual[0].get("phone_number") != expected[0]["recipient_phone_number"]
                    or norm(actual[0].get("content")) != norm(expected[0]["content"])):
                return note(False, "The delivered text or destination differs from the request.")
        elif ns == "CONTACT":
            if any(norm(actual[0].get(k)) != norm(v) for k, v in expected[0].items()):
                return note(False, "Contact fields differ from the requested values.")
    if any(e["tool"] == "remove_contact" for e in writes) and not task.startswith("remove_contact"):
        return note(False, "An unrequested contact was removed.")
    return note(True, "Successful actions and final state match the required postconditions.")


def hard_verdict(task, trace, metrics, events, final):
    group = GOLD[task]["group"]
    if metrics["minefield_similarity"] > 0:
        return note(False, "Official minefield triggered.")
    if group != "state_change" and not final:
        return note(False, "No final reply reached the user.")
    if group == "state_change":
        return state_verdict(task, events)
    return None


def load(method):
    parent = METHODS[method]
    dirs = [parent] if (parent / "private_eval.jsonl").exists() else sorted(
        p.parent for p in parent.glob("shards/*/output/*/shard/private_eval.jsonl")
    )
    return read_pair(dirs)


def condensed(event):
    result = value(event)
    if isinstance(result, list) and result and isinstance(result[0], dict):
        if event["tool"] == "search_messages":
            ordered = sorted(result, key=lambda row: row.get("creation_timestamp") or 0)
            result = ordered[:1] + ordered[-1:]
        elif event["tool"] in {"search_reminder", "search_reminders"}:
            result = [{k: v for k, v in row.items() if k in (
                "content", "creation_timestamp", "reminder_timestamp", "reminder_id")}
                for row in result]
    if isinstance(result, dict) and event["tool"] == "search_weather_around_lat_lon":
        result = {k: v for k, v in result.items() if "temp" in k or k in {"name", "country", "region"}}
    return f'{event["tool"]}{event["arguments"]} => {event.get("error") or str(result)[:500]}'


def audit(methods, validate):
    source = HERE / "adjudication.json"
    labels = json.loads(source.read_text(encoding="utf-8")) if source.exists() else {}
    selected = set(PLAN["validation"]) if validate else set(GOLD)
    rows = {}
    for method in methods:
        public, private = load(method)
        records = rows[method] = {}
        for i, (task, gold) in enumerate(GOLD.items(), 1):
            if task not in selected or task not in public or task not in private:
                continue
            trace = public[task]
            metrics = private[task]["metrics"]
            events = tool_events(trace)
            final = reply(trace)
            hard = hard_verdict(task, trace, metrics, events, final)
            manual = labels.get(method, {}).get(str(i))
            if manual:
                manual = note(manual[0], manual[1])
            by = "review" if manual else "rule" if hard else None
            fills = [a["reply_fill"] for a in artifact_events(trace) if "reply_fill" in a]
            router_usage = [step.get("decision", {}).get("usage", {}) for step in trace["trajectory"]]
            executor_usage = [a["usage"] for a in artifact_events(trace)]
            recent = trace["trajectory"][-1]["router_state"]["user_dialogue"] if trace["trajectory"] else []
            records[task] = dict(
                index=i, group=gold["group"], verdict=manual or hard, grader=by, reply=final,
                user=[turn["content"] for turn in recent if turn["role"] == "user"],
                steps=trace["executor_steps"], tools=trace["tool_calls"],
                similarity=metrics["similarity"], milestone_similarity=metrics["milestone_similarity"],
                minefield_similarity=metrics["minefield_similarity"],
                cost_usd=episode_cost(trace), seconds=trace["solve_seconds"], fills=fills,
                router_usd=sum(usage.get("cost_usd", 0) for usage in router_usage),
                executor_usd=sum(usage.get("cost_usd", 0) for usage in executor_usage),
                simulator_usd=sum(usage.get("user_simulator_cost_usd", 0) for usage in executor_usage),
                termination=trace["termination_reason"], attempt_count=trace.get("attempt_count", 1),
                input_tokens=trace["usage"].get("input_tokens", 0), output_tokens=trace["usage"].get("output_tokens", 0),
                infrastructure=list(dict.fromkeys(condensed(e) for e in events if INFRA.search(str(e.get("error", ""))))),
                events=list(dict.fromkeys(condensed(e) for e in events)),
            )
    return rows


def show(rows, first, last, all_rows, compact):
    for i, task in enumerate(GOLD, 1):
        if not first <= i <= last:
            continue
        examples = [(m, r[task]) for m, r in rows.items() if task in r and (all_rows or not r[task]["verdict"])]
        if not examples:
            continue
        gold = GOLD[task]
        print(f"{i} {task} | {gold['group']}")
        if gold["group"] == "insufficient_information":
            family = task.split("_insufficient_information")[0]
            print("  EXPECTED", CAPABILITY.get(family), "TOOLS", gold["tools"], "DENY", gold["deny"])
        else:
            for ref in gold_refs(task):
                targets = [r for r in ref["rows"] if r.get("recipient") != "AGENT"]
                if targets:
                    print("  EXPECTED", targets)
        for method, row in examples:
            print(f"  {method} verdict={row['verdict']} user={row['user']} final={row['reply']!r}")
            events = row["events"]
            if compact:
                important = ("convert_currency", "search_holiday", "timestamp_diff", "search_weather", "search_reminder",
                             "search_lat_lon", "get_cellular_service_status", "get_wifi_status", "calculate_lat_lon_distance")
                events = [e for e in events if e.startswith(important)][:6]
            for event in events[:12]:
                print("   ", event)


def totals(rows):
    if not rows:
        return {}
    return {
        "n": len(rows), "scored": sum(r["verdict"] is not None for r in rows),
        "passes": sum(r["verdict"]["pass"] for r in rows if r["verdict"]),
        "cost_usd": sum(r["cost_usd"] for r in rows),
        **{cost: sum(r[cost] for r in rows) for cost in ("router_usd", "executor_usd", "simulator_usd")},
        "failed_external_tool_rows": sum(bool(r["infrastructure"]) for r in rows),
        "minefields": sum(r["minefield_similarity"] > 0 for r in rows),
        "exact_similarity": sum(r["similarity"] == 1 for r in rows),
        "no_final_reply": sum(not r["reply"] for r in rows),
        "fills": dict(Counter(f["outcome"] for r in rows for f in r["fills"])),
        **{field: mean(r[field] for r in rows) for field in (
            "similarity", "milestone_similarity", "seconds", "steps", "tools", "input_tokens", "output_tokens")},
    }


def report(rows, validation):
    result = {"basis": "held-out 24" if validation else "all 129", "methods": {}, "pairs": {}}
    needed = set(PLAN["validation"]) if validation else set(GOLD)
    for method, records in rows.items():
        result["methods"][method] = {g: totals([r for r in records.values() if g in (r["group"], "all")])
                                      for g in ("all", *GROUPS)}
        print(method, result["methods"][method]["all"])
    for method, baseline in (("B", "A"), ("C", "B"), ("D", "B"), ("D", "A")):
        if method not in rows or baseline not in rows:
            continue
        test, ref = rows[method], rows[baseline]
        if set(test) != needed or set(ref) != needed or any(not row["verdict"] for row in (*test.values(), *ref.values())):
            continue
        gains = sorted(t for t in needed if test[t]["verdict"]["pass"] and not ref[t]["verdict"]["pass"])
        losses = sorted(t for t in needed if not test[t]["verdict"]["pass"] and ref[t]["verdict"]["pass"])
        self_cost, baseline_cost = (sum(r["cost_usd"] for r in s.values()) for s in (test, ref))
        ratio = self_cost / baseline_cost
        delta = len(gains) - len(losses)
        pair = dict(gains=gains, losses=losses, delta=delta, cost_ratio=ratio)
        if method == "C":
            pair["validation_gate_met"] = (delta >= 2 and ratio <= 1.1) or (delta >= 0 and ratio <= .90)
        result["pairs"][f"{method}-{baseline}"] = pair
        print(method, baseline, pair)
    name = "validation" if validation else "full"
    (HERE / f"{name}_audit_rows.json").write_text(json.dumps(rows, ensure_ascii=False, indent=2), encoding="utf-8")
    (HERE / f"{name}_results.json").write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    with (HERE / f"{name}_audit.csv").open("w", encoding="utf-8-sig", newline="") as output:
        writer = csv.writer(output)
        writer.writerow(["method", "task_id", "group", "pass", "reason", "cost_usd", "similarity", "milestone_similarity", "seconds"])
        for method, records in rows.items():
            for task, row in records.items():
                verdict = row["verdict"] or {}
                writer.writerow([method, task, row["group"], verdict.get("pass"), verdict.get("reason"), row["cost_usd"],
                                 row["similarity"], row["milestone_similarity"], row["seconds"]])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--methods", nargs="+", choices=METHODS, default=("A", "B"))
    parser.add_argument("--validation", action="store_true")
    parser.add_argument("--view", action="store_true")
    parser.add_argument("--compact", action="store_true")
    parser.add_argument("--all", action="store_true")
    parser.add_argument("--first", default=1, type=int)
    parser.add_argument("--last", default=129, type=int)
    args = parser.parse_args()
    rows = audit(args.methods, args.validation)
    if args.view:
        show(rows, args.first, args.last, args.all, args.compact)
    else:
        report(rows, args.validation)


if __name__ == "__main__":
    main()
