"""Offline paired Pilot24 audit. Reads simulations, never calls an endpoint."""
import csv
import json
from collections import Counter
from datetime import datetime
from functools import lru_cache
from itertools import combinations
from pathlib import Path
import re


BASE = Path(__file__).resolve().parents[1] / "runs/telecom/native_single"
MODELS = {
    "qwen35-9b": "qwen/qwen3.5-9b",
    "qwen35-2b": "Qwen/Qwen3.5-2B",
    "gemma4-e4b-min1": "google/gemma-4-E4B-it",
    "ministral3-8b": "mistralai/Ministral-3-8B-Instruct-2512",
}


def folder(key):
    label = "native-single" if key == "qwen35-9b" else key
    return BASE / f"modal-together-pilot24-{label}-s42"


def read(path):
    return json.loads(path.read_text(encoding="utf8"))


def check(ok, message):
    if not ok:
        raise ValueError(message)


@lru_cache(maxsize=1)
def caller_inventory():
    root = Path(read(folder("qwen35-9b") / "protocol.json")["native"]["root"])
    source = (root / "src/tau2/domains/telecom/user_tools.py").read_text(encoding="utf8")
    names = set(re.findall(r"@is_tool\([^\n]*\)\s+def (\w+)", source))
    check(len(names) == 30, "caller inventory changed")
    return names


def diagnostics(msgs):
    # Offline diagnostics only. Restrict phone evidence to caller speech.
    reported = []
    unmatched_phone = 0
    device_calls = 0
    dummy_phone = 0
    for m in msgs:
        if m["role"] == "user" and not m.get("tool_calls"):
            reported.append(re.sub(r"\D", "", m.get("content") or ""))
        if m["role"] != "assistant":
            continue
        for c in m.get("tool_calls") or []:
            device_calls += int(c["name"] in caller_inventory())
            if c["name"] == "get_customer_by_phone":
                value = str(c["arguments"].get("phone_number", ""))
                dummy_phone += int(value.casefold() in ("null", "your_phone_number"))
                digits = re.sub(r"\D", "", value)
                if not digits or not any(digits in text for text in reported):
                    unmatched_phone += 1
    return {"caller_tool_attempts_by_worker": device_calls,
            "episodes_with_caller_tool_attempts": int(device_calls > 0),
            "placeholder_phone": dummy_phone,
            "phone_lookup_no_preceding_digit_match": unmatched_phone,
            "episodes_with_unmatched_phone": int(unmatched_phone > 0)}


def episode(key, row):
    eid = row["episode_id"]
    path = folder(key) / "episodes" / eid / "result.json"
    record = read(path)
    p, r = record["public"], record["private"]
    check(p["episode_id"] == r["episode_id"] == eid and r["canonical_task_id"] == row["canonical_task_id"],
          f"{key} {eid} mismatched task")
    check(r["evaluation_available"], f"{key} {eid} missing native reward")
    sim = r["native_simulation"]
    info = sim["reward_info"]
    check(r["official_reward"] == info["reward"] and r["passed"] == (info["reward"] == 1),
          f"{key} {eid} reward mismatch")
    msgs = sim["messages"]
    worker = [m for m in msgs if m["role"] == "assistant" and m.get("raw_data")]
    user = [m for m in msgs if m["role"] == "user"]
    check(len(worker) == p["worker_calls"] and len(user) == p["user_message_count"],
          f"{key} {eid} counts")
    check(worker and all(m["raw_data"]["model"] == MODELS[key] for m in worker),
          f"{key} {eid} worker model")
    check(user and all(m["raw_data"]["provider"] == "Together" and
                       m["raw_data"]["model"] == "deepseek/deepseek-v4.1-flash-1214" for m in user),
          f"{key} {eid} caller")
    calls = [c for m in worker for c in m.get("tool_calls") or []]
    check(len(calls) == p["assistant_tool_calls"], f"{key} {eid} tool calls")
    check(sum(m["usage"]["prompt_tokens"] + m["usage"]["completion_tokens"] for m in worker)
          == sum(p["worker_tokens"].values()), f"{key} {eid} tokens")
    stats = {
        "id": eid, "model": key, "pass": int(r["passed"]), "end": p["termination_reason"],
        **diagnostics(msgs),
        "domain": row["canonical_task_id"].split("]")[0][1:],
        "worker_calls": len(worker), "worker_tokens": sum(p["worker_tokens"].values()),
        "output_tokens": p["worker_tokens"]["output_tokens"],
        "caller_calls": len(user), "caller_tokens": sum(p["user_tokens"].values()),
        "caller_usd": p["native_user_cost"], "assistant_tools": len(calls),
        "caller_tools": p["user_tool_calls"],
        "worker_tool_errors": sum(bool(m.get("error")) for m in msgs
                                  if m["role"] == "tool" and m["requestor"] == "assistant"),
        "caller_tool_errors": sum(bool(m.get("error")) for m in msgs
                                  if m["role"] == "tool" and m["requestor"] == "user"),
        "mixed": sum(bool(m.get("tool_calls") and (m.get("content") or "").strip()) for m in worker),
        "parallel": sum(len(m.get("tool_calls") or []) > 1 for m in worker),
        "transfer": int(any(c["name"] == "transfer_to_human_agents" for c in calls)),
        "length_cut": sum(any(c.get("finish_reason") == "length" for c in
                              m["raw_data"].get("choices", [])) for m in worker),
        "unmet": ",".join(a["env_assertion"]["func_name"] for a in info.get("env_assertions") or []
                          if not a["met"]),
        "start": sim["start_time"], "finish": sim["end_time"],
        "trace": str(path.relative_to(BASE).as_posix()),
    }
    return stats, (sim["task_id"], sim["language_context"], sim["seed"], sim["policy"]), user[0]["content"]


def initial_gemma(tasks):
    """Retain the original protocol's first attempts and retries as a separate cohort."""
    path = folder("gemma4-e4b")
    first, latest, errors = Counter(), Counter(), Counter()
    attempts = []
    for task in tasks:
        d = path / "episodes" / task["episode_id"]
        history = [*sorted(d.glob("attempt-*.json")), d / "result.json"]
        for index, f in enumerate(history):
            val = read(f)
            p, r = val["public"], val["private"]
            outcome = ("pass" if r["passed"] else "fail") if r["evaluation_available"] else "unscored"
            if not index:
                first[outcome] += 1
            if index == len(history) - 1:
                latest[outcome] += 1
            else:
                check(outcome == "unscored", "replaced native reward")
            if outcome == "unscored":
                errors[r["error"]["location"][-1]] += 1
            attempts.append(dict(id=p["episode_id"], attempt=index+1, outcome=outcome,
                                 caller_usd=p["native_user_cost"], trace=f.relative_to(BASE).as_posix()))
    return dict(first=first, latest=latest, errors=errors, attempts=attempts,
                caller_usd=sum(t["caller_usd"] or 0 for t in attempts))


def main():
    protocols = {k: read(folder(k) / "protocol.json") for k in MODELS}
    ref = protocols["qwen35-9b"]
    tasks = ref["manifest"]["episodes"]
    check(len(tasks) == len(set(t["episode_id"] for t in tasks)) == 24, "coverage")
    for key, proto in protocols.items():
        if key == "gemma4-e4b-min1":
            check(proto["settings"]["worker"]["extra_body"].get("min_tokens") == 1, "Gemma variant")
        for name in ("agent", "manifest", "native", "code_sha256"):
            check(proto[name] == ref[name], f"{key} {name}")
        for name in ("user_simulator", "enforce_communication_protocol", "budget"):
            check(proto["settings"][name] == ref["settings"][name], f"{key} {name}")
        for name in ("temperature", "top_p", "max_tokens", "num_retries", "timeout_seconds"):
            check(proto["settings"]["worker"][name] == ref["settings"]["worker"][name], f"{key} {name}")
    results = {}
    starts = {}
    for task in tasks:
        eid = task["episode_id"]
        results[eid], starts[eid] = {}, {}
        scenario = None
        for key in MODELS:
            stats, identity, first = episode(key, task)
            if scenario is None:
                scenario = identity
            check(scenario == identity and identity[2] == 42, f"{key} {eid} scenario")
            results[eid][key] = stats
            starts[eid][key] = first
    summary = {}
    for key in MODELS:
        rows = [entry[key] for entry in results.values()]
        totals = {field: sum(row[field] for row in rows) for field, val in rows[0].items()
                  if isinstance(val, (float, int))}
        totals["ends"] = dict(Counter(r["end"] for r in rows))
        totals["failed"] = [r["id"] for r in rows if not r["pass"]]
        totals["unscored_attempts"] = [
            {"id": f.parent.name, "error": rec["private"]["error"],
             "caller_usd": rec["public"]["native_user_cost"],
             "caller_calls": rec["public"]["user_message_count"]}
            for f in sorted((folder(key) / "episodes").glob("*/attempt-*.json"))
            for rec in [read(f)]
        ]
        totals["pass_per_domain"] = dict(Counter(r["domain"] for r in rows if r["pass"]))
        totals["span_s"] = (max(datetime.fromisoformat(r["finish"]) for r in rows) -
                            min(datetime.fromisoformat(r["start"]) for r in rows)).total_seconds()
        summary[key] = totals
    pairs = {}
    for a, b in combinations(MODELS, 2):
        pairs[f"{a} vs {b}"] = {
            "a_only": [eid for eid, e in results.items() if e[a]["pass"] and not e[b]["pass"]],
            "b_only": [eid for eid, e in results.items() if e[b]["pass"] and not e[a]["pass"]],
            "different_first_message": sum(x[a] != x[b] for x in starts.values()),
        }
    new = list(MODELS)[1:]
    common = [eid for eid, entries in results.items() if not any(entries[k]["pass"] for k in new)]
    out = {"totals": summary, "pairs": pairs, "all_three_new_failed": common,
           "gemma_original": initial_gemma(tasks),
           "oracle_new_backbones": len(tasks) - len(common), "episodes": results}
    (BASE / "slm_pilot24_paired.json").write_text(json.dumps(out, indent=2) + "\n", encoding="utf8")
    with (BASE / "slm_pilot24_traces.csv").open("w", encoding="utf-8-sig", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=list(rows[0]))
        writer.writeheader()
        for entry in results.values():
            writer.writerows(entry.values())
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
