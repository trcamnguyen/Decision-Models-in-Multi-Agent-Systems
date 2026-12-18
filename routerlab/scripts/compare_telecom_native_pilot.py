"""Offline, paired comparison of the three Telecom Pilot24 checkpoints."""
from collections import Counter
from datetime import datetime
import json
from pathlib import Path


BASE = Path(__file__).resolve().parents[1] / "runs/telecom"
DIRS = {
    "native": BASE / "native_single/modal-together-pilot24-native-single-s42",
    "enhanced": BASE / "single/modal-together-pilot24-single-s42",
    "jev_v1": BASE / "jev/modal-together-pilot24-jev-s42",
}


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def check(condition, label):
    if not condition:
        raise ValueError(label)


def lookup_followups(dispatches, cap):
    """Identify JEV v1 calls after successful identity reads, not new outcomes."""
    identity = {"get_customer_by_phone", "get_customer_by_id", "get_customer_by_name",
                "get_details_by_id"}
    streak = 1
    for previous, current in zip(dispatches, dispatches[1:]):
        calls = (previous.get("proposal") or {}).get("tool_calls") or []
        if streak >= cap or len(calls) != 1 or calls[0]["name"] not in identity:
            streak = 1
            continue
        event = current["state"]["recent_events"][-1]
        check(event["call_id"] == calls[0]["id"], "unmatched lookup")
        if event["error"] or event["execution_status"] != "executed":
            streak = 1
            continue
        streak += 1
        usage = current["router_decision"]["usage"]
        subsequent = (current.get("proposal") or {}).get("tool_calls") or []
        yield {
            "decisions": 1,
            "different_role": int(previous["selected_role"] != current["selected_role"]),
            "stop": int(current["selected_role"] == "STOP"),
            "next_tool_unavailable_to_previous_role": int(any(
                c["name"] not in previous["allowed_tools"] for c in subsequent)),
            "observed_router_tokens": usage["input_tokens"] + usage["output_tokens"],
            "observed_router_usd": usage["cost_usd"],
        }


def summarize(record, label):
    p, r = record["public"], record["private"]
    s = r["native_simulation"]
    reward = s["reward_info"]
    check(r["evaluation_available"] and r["official_reward"] == reward["reward"]
          and r["passed"] == (reward["reward"] == 1), label + " reward")
    h = s["messages"]
    # Preset greetings and RouterLab's zero-token STOP are not model calls.
    assistants = [m for m in h if m["role"] == "assistant" and m.get("raw_data")]
    users = [m for m in h if m["role"] == "user"]
    check(len(assistants) == p["worker_calls"] and len(users) == p["user_message_count"],
          label + " inference count")
    check(all(m["raw_data"]["provider"] == "Together" and
              m["raw_data"]["model"] == "deepseek/deepseek-v4.1-flash-1214" for m in users),
          label + " caller")
    check(all(m["raw_data"]["model"] == "qwen/qwen3.5-9b" for m in assistants), label + " worker")
    check(sum(m["usage"]["prompt_tokens"] + m["usage"]["completion_tokens"] for m in assistants)
          == sum(p["worker_tokens"].values()), label + " usage")
    calls = [c for m in assistants for c in (m.get("tool_calls") or [])]
    check(len(calls) == p["assistant_tool_calls"], label + " tool count")
    return {
        "passed": r["passed"], "end": p["termination_reason"],
        "unmet": [a["env_assertion"]["func_name"] for a in reward["env_assertions"] if not a["met"]],
        "assistant_calls": len(assistants), "worker_tokens": sum(p["worker_tokens"].values()),
        "worker_output_tokens": p["worker_tokens"]["output_tokens"],
        "router_calls": p["router_calls"], "router_tokens": sum(p["router_tokens"].values()),
        "caller_calls": len(users), "caller_tokens": sum(p["user_tokens"].values()),
        "caller_usd": p["native_user_cost"], "router_usd": p["router_cost"],
        "assistant_tools": len(calls), "caller_tools": p["user_tool_calls"],
        "tool_errors": sum(bool(m.get("error")) for m in h if m["role"] == "tool"),
        "mixed_kept": sum(bool(m.get("tool_calls") and (m.get("content") or "").strip()) for m in assistants),
        "mixed_stripped": sum(bool(d.get("omitted_tool_text")) for d in p["dispatches"]),
        "parallel_tool_turns": sum(len(m.get("tool_calls") or []) > 1 for m in assistants),
        "transfer_calls": sum(c["name"] == "transfer_to_human_agents" for c in calls),
        "start": s["start_time"], "finish": s["end_time"],
    }


def main():
    protocols = {k: read(d / "protocol.json") for k, d in DIRS.items()}
    ref = protocols["enhanced"]
    check(protocols["native"]["agent"] == "llm_agent", "agent")
    for key, proto in protocols.items():
        for field in ("manifest", "native", "code_sha256"):
            check(proto[field] == ref[field], key + " " + field)
        for field in ("budget", "user_simulator", "enforce_communication_protocol"):
            check(proto["settings"][field] == ref["settings"][field], key + " " + field)
        w = dict(proto["settings"]["worker"])
        if key == "native":
            check("mixed_response" not in w, "native postprocessing")
            w["mixed_response"] = "tool_only"
        check(w == ref["settings"]["worker"], key + " backbone")
    pairs = []
    followups = {cap: Counter() for cap in (2, 3, 4)}
    for row in ref["manifest"]["episodes"]:
        eid = row["episode_id"]
        entry = {"id": eid}
        context, opening = None, {}
        for key, d in DIRS.items():
            result = read(d / "episodes" / eid / "result.json")
            r = result["private"]
            check(r["episode_id"] == result["public"]["episode_id"] == eid and
                  r["canonical_task_id"] == row["canonical_task_id"], eid)
            s = r["native_simulation"]
            identity = (s["task_id"], s["language_context"], s["seed"], s["policy"])
            if context is None:
                context = identity
            check(identity == context and s["seed"] == 42, eid + " scenario")
            opening[key] = next(m["content"] for m in s["messages"] if m["role"] == "user")
            entry[key] = summarize(result, eid + " " + key)
            if key == "jev_v1":
                for cap, counts in followups.items():
                    for observation in lookup_followups(result["public"]["dispatches"], cap):
                        counts.update(observation)
        entry["same_first_user_as_native"] = {k: v == opening["native"] for k, v in opening.items()}
        pairs.append(entry)
    check(len(pairs) == len(set(p["id"] for p in pairs)) == 24, "coverage")
    stats = {}
    for key in DIRS:
        rows = [x[key] for x in pairs]
        stats[key] = {
            field: sum(r[field] for r in rows) for field, v in rows[0].items()
            if isinstance(v, (int, float))
        }
        stats[key]["ends"] = dict(Counter(r["end"] for r in rows))
        stats[key]["span_seconds"] = (
            max(datetime.fromisoformat(r["finish"]) for r in rows) -
            min(datetime.fromisoformat(r["start"]) for r in rows)
        ).total_seconds()
        stats[key]["first_user_differs_from_native"] = sum(
            not p["same_first_user_as_native"][key] for p in pairs)
        stats[key]["native_only"] = [p["id"] for p in pairs if p["native"]["passed"] and not p[key]["passed"]]
        stats[key]["other_only"] = [p["id"] for p in pairs if p[key]["passed"] and not p["native"]["passed"]]
    out = BASE / "native_single/paired_pilot24_s42.json"
    out.write_text(json.dumps({"totals": stats, "pairs": pairs,
                               "jev_v1_observed_followups_by_cap": followups},
                              indent=2) + "\n", encoding="utf-8")
    print(json.dumps(stats, indent=2))


if __name__ == "__main__":
    main()
