"""Stage 0: check that this checkout reproduces the behaviour behind the 14 v1 runs.

Offline, no model calls. Compares against the retained traces in log/log_toolsandbox (read only):

1. harness digest: raw bytes (as in batch.json) and with CRLF normalised to LF
2. step-0 router_state for all 129 tasks, rebuilt with the real ToolSandbox environment,
   against jev114-129 (and every other router run)
3. CONTRACT and CARDS against decision.request in every decision of the 9 decision-model runs,
   and the router messages of the 4 JSON-LLM runs
4. executor system prompt and user payload of every dispatch, replayed from the logged tool
   events, against request_messages
5. trace mapping: mean executor steps / tool calls recomputed per method vs the audit JSON

  python scripts/toolsandbox_supplement/check_equivalence.py
"""

from __future__ import annotations

import copy
import hashlib
import json
from collections import Counter
from dataclasses import asdict
from pathlib import Path

import common
from common import OLD_DECISION_MODELS, OLD_JSON_LLMS, OLD_ROUTERS, OLD_TRACES, old_rows
from routerlab.toolsandbox.config import load_config
from routerlab.toolsandbox.contracts import EpisodeState
from routerlab.toolsandbox.current_state import current_payload
from routerlab.toolsandbox.official import OfficialEnvironment, load_named_scenarios
from routerlab.toolsandbox.prompts import (
    ARTIFACT_ONLY_INSTRUCTIONS, CARDS, CONTRACT, CURRENT_STATE_INSTRUCTIONS, executor_prompt,
)
from routerlab.toolsandbox.workflow import _router_payload

RECORDED_DIGESTS = {
    "f52902a4fa7f1d5e2a26d39e86450ad8c88f57603bbe07be8738c70cb3427463",
    "9c53d3fe1d5de4f838914b9200939a4fd75b9af5d1fe714afb8243c76e05a0f3",
}


def digests() -> dict:
    files = sorted((common.ROOT / "src" / "routerlab").rglob("*.py")) + [
        common.ROOT / "manifests" / "toolsandbox_state_dependency24_s42.json"]
    raw, lf = hashlib.sha256(), hashlib.sha256()
    for file in files:
        data = file.read_bytes()
        for h, blob in ((raw, data), (lf, data.replace(b"\r\n", b"\n"))):
            h.update(file.name.encode())
            h.update(hashlib.sha256(blob).digest())
    return {"raw": raw.hexdigest(), "lf_normalised": lf.hexdigest(),
            "raw_matches_recorded": raw.hexdigest() in RECORDED_DIGESTS,
            "lf_matches_recorded": lf.hexdigest() in RECORDED_DIGESTS,
            "recorded": sorted(RECORDED_DIGESTS), "files": len(files)}


def canon(value):
    return json.loads(json.dumps(value, ensure_ascii=False, default=str))


def first_diff(a, b, path="$"):
    if type(a) is not type(b):
        return f"{path}: type {type(a).__name__} != {type(b).__name__}"
    if isinstance(a, dict):
        if list(a) != list(b):
            return f"{path}: keys {list(a)} != {list(b)}"
        for key in a:
            if (d := first_diff(a[key], b[key], f"{path}.{key}")):
                return d
        return None
    if isinstance(a, list):
        if len(a) != len(b):
            return f"{path}: len {len(a)} != {len(b)}"
        for i, (x, y) in enumerate(zip(a, b)):
            if (d := first_diff(x, y, f"{path}[{i}]")):
                return d
        return None
    return None if a == b else f"{path}: {str(a)[:120]!r} != {str(b)[:120]!r}"


def check_router_states(config: dict) -> dict:
    scenarios = load_named_scenarios(config["dataset"]["seed"])
    traces = {method: old_rows(method) for method in OLD_ROUTERS}
    rebuilt, mismatches, cross = {}, [], Counter()
    for task in common.task_ids():
        env = OfficialEnvironment(scenarios, task)
        state = EpisodeState(task_id=task, categories=env.categories, dialogue=env.dialogue())
        payload = canon(_router_payload(state, env, config))
        rebuilt[task] = payload
        logged = traces["jev114"][task]["trajectory"][0]["router_state"]
        if payload != logged or list(payload) != list(logged):
            mismatches.append({"task_id": task, "diff": first_diff(payload, logged)})
        for method in OLD_ROUTERS:
            if traces[method][task]["trajectory"][0]["router_state"] == payload:
                cross[method] += 1
    return {"tasks": len(rebuilt), "jev114_exact_matches": len(rebuilt) - len(mismatches),
            "jev114_mismatches": mismatches, "exact_matches_by_router": dict(cross)}


def check_contract() -> dict:
    contract = canon(asdict(CONTRACT))
    out = {}
    for method in OLD_DECISION_MODELS:
        counts = Counter()
        examples = []
        for row in old_rows(method).values():
            for event in row["trajectory"]:
                request = event["decision"].get("request")
                if request is None:
                    counts["no_request"] += 1
                    continue
                ok_contract = request["contract"] == contract
                ok_state = request["state"] == {**event["router_state"], "agent_profiles": CARDS}
                ok_order = list(request["state"]["agent_profiles"]) == list(CARDS)
                counts["decisions"] += 1
                counts["contract_equal"] += ok_contract
                counts["state_plus_cards_equal"] += ok_state and ok_order
                if not (ok_contract and ok_state and ok_order) and len(examples) < 3:
                    examples.append({"task_id": row["task_id"], "step": event["step"],
                                     "contract_diff": first_diff(contract, request["contract"]),
                                     "state_diff": first_diff({**event["router_state"], "agent_profiles": CARDS},
                                                              request["state"])})
        out[method] = {**counts, "examples": examples}
    system = CONTRACT.instructions + ' Return only JSON: {"action":"ROLE_ID_OR_STOP"}.'
    for method in OLD_JSON_LLMS:
        counts = Counter()
        for row in old_rows(method).values():
            for event in row["trajectory"]:
                messages = (event["decision"].get("request") or {}).get("messages")
                if not messages:
                    counts["no_request"] += 1
                    continue
                counts["decisions"] += 1
                counts["system_equal"] += messages[0]["content"] == system
                counts["user_equal"] += messages[1]["content"] == json.dumps(
                    {**event["router_state"], "agent_profiles": CARDS}, ensure_ascii=False)
        out[method] = dict(counts)
    return out


def replay_executor(rows: dict[str, dict], config: dict) -> dict:
    budget = config["budget"]
    max_steps, max_tools, per_dispatch = (budget["max_executor_steps"], budget["max_tool_calls"],
                                          budget["max_tool_calls_per_dispatch"])
    allowed = {}
    counts, examples = Counter(), []
    for row in rows.values():
        events, steps, tools = [], 0, 0
        for event in row["trajectory"]:
            executor = event.get("executor")
            if executor is None:
                if event.get("executor_error"):
                    steps += 1
                continue
            role = event["action"]
            base = executor_prompt(role) + CURRENT_STATE_INSTRUCTIONS
            allowed = {base: "tools", base + ARTIFACT_ONLY_INSTRUCTIONS: "artifact_only",
                       base + ARTIFACT_ONLY_INSTRUCTIONS
                       + " The previous response could not be parsed. Start a fresh, concise JSON object.":
                       "artifact_retry"}
            messages = executor["request_messages"]
            counts["dispatches"] += 1
            kind = allowed.get(messages[0]["content"])
            counts[f"system_{kind or 'MISMATCH'}"] += 1
            audit = executor["tool_calls"]
            max_calls = min(max_tools - tools, per_dispatch)
            state = EpisodeState(task_id=row["task_id"], categories=(), dialogue=[])
            state.tool_events = copy.deepcopy(events + audit)
            state.executor_steps, state.tool_calls = steps, tools + len(audit)
            payload = current_payload(state, max_steps, max_tools)
            payload["user_dialogue"] = event["router_state"]["user_dialogue"]
            if "initial_user_request" in event["router_state"]:
                payload["initial_user_request"] = event["router_state"]["initial_user_request"]
            payload["selected_role"] = role
            payload["budget"]["tool_calls_this_dispatch"] = max_calls - len(audit)
            logged = json.loads(messages[1]["content"])
            rebuilt = canon(payload)
            # Key order is fixed by current_payload; initial_user_request is inserted where
            # current_payload puts it, so compare order and content separately.
            if rebuilt == logged:
                counts["user_payload_equal"] += 1
            else:
                counts["user_payload_MISMATCH"] += 1
                if len(examples) < 5:
                    examples.append({"task_id": row["task_id"], "step": event["step"],
                                     "diff": first_diff(rebuilt, logged)})
            events += audit
            steps += 1
            tools += len(audit)
    return {**counts, "examples": examples}


def check_policy_contracts() -> dict:
    """The contract/cards TypedPolicy and GenerativePolicy build must equal the v1 CONTRACT/CARDS."""
    from routerlab.toolsandbox.policies import _routing_contract
    out = {}
    paths = [common.ORIGINAL_CONFIGS / f"{m}.json" for m in OLD_ROUTERS] + sorted(common.SUPPLEMENT_CONFIGS.glob("*.json"))
    for path in paths:
        contract, cards = _routing_contract(load_config(path))
        out[f"{path.parent.name}/{path.name}"] = contract == CONTRACT and cards == CARDS and list(cards) == list(CARDS)
    return out


def check_tool_call_ids() -> dict:
    """v1 named the tool-code variable after the provider call id; ids starting with a digit made
    invalid Python and the call failed with SyntaxError. The updated official.py uses a positional
    name, so those calls would now execute. Count them in the retained traces."""
    import re
    out = {}
    for method in OLD_TRACES:
        counts, tasks = Counter(), []
        for row in old_rows(method).values():
            for event in row["trajectory"]:
                executor = event.get("executor") or {}
                for call in executor.get("tool_calls", []):
                    counts["tool_events"] += 1
                    if "SyntaxError" in str(call.get("error") or ""):
                        counts["syntax_error_from_call_id"] += 1
                        tasks.append(row["task_id"])
        out[method] = {**counts, "tasks": sorted(set(tasks))}
    return out


def check_mapping() -> dict:
    audit = json.loads(common.AUDIT.read_text(encoding="utf-8"))["metrics"]
    out = {}
    for method in OLD_TRACES:
        rows = old_rows(method)
        mean_exec = sum(r["executor_steps"] for r in rows.values()) / len(rows)
        mean_tool = sum(r["tool_calls"] for r in rows.values()) / len(rows)
        out[method] = {"rows": len(rows), "task_set_ok": set(rows) == set(common.task_ids()),
                       "mean_executor_matches_audit": abs(mean_exec - audit[method]["mean_executor"]) < 1e-9,
                       "mean_tool_matches_audit": abs(mean_tool - audit[method]["mean_tool"]) < 1e-9}
    return out


def check_batch_configs() -> dict:
    """Original configs recorded in batch.json vs the frozen v1_report files (paths ignored)."""
    names = {"jev114": "jev114-129/s42/shards/batch.json"}
    out = {}
    for method, rel in names.items():
        recorded = json.loads((common.log_root() / rel).read_text(encoding="utf-8"))["original_config"]
        frozen = json.loads((common.ORIGINAL_CONFIGS / f"{method}.json").read_text(encoding="utf-8"))
        strip = lambda c: {k: v for k, v in c.items() if k not in ("run_name", "output_dir", "dataset")}  # noqa: E731
        out[method] = {"equal_except_paths": strip(recorded) == strip(frozen),
                       "diff": first_diff(strip(frozen), strip(recorded)),
                       "dataset_seed_equal": recorded["dataset"]["seed"] == frozen["dataset"]["seed"]}
    return out


def main() -> int:
    config = load_config(common.SUPPLEMENT_CONFIGS / "laya.json")   # any supplement config: same workflow
    report = {
        "digests": digests(),
        "batch_config": check_batch_configs(),
        "trace_mapping": check_mapping(),
        "policy_contracts_equal_v1": check_policy_contracts(),
        "tool_call_id_syntax_errors_v1": check_tool_call_ids(),
        "contract_and_cards": check_contract(),
        "router_state_step0": check_router_states(config),
        "executor_replay": {m: replay_executor(old_rows(m), config) for m in ("jev114",) + tuple(
            x for x in OLD_ROUTERS if x != "jev114")},
    }
    common.write_json(common.RESULTS / "stage0_equivalence.json", report)
    print(json.dumps({k: (v if k != "router_state_step0" else {**v, "jev114_mismatches": v["jev114_mismatches"][:3]})
                      for k, v in report.items()}, indent=1, ensure_ascii=False)[:12000])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
