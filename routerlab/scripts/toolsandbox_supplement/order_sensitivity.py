"""S7: option-order sensitivity of router decisions on stored states (no executor).

  sample   pick the shared state set (20 tasks: 8 state_change, 8 factual_answer,
           4 insufficient_information; seed 42) and write it BEFORE any router call
  run      query one router on every (state, condition); resumable JSONL
  analyze  flip rates, noise floor, first-position rate, invalid outputs, task-bootstrap CIs

Conditions: rotations r = 0..6 of ACTIONS (r = 0 is the original order) plus one repeat of
the original order ("repeat"). A rotation reorders the options everywhere they appear:
CONTRACT options (System One ``criteria``), ``allowed_actions``, ``agent_profiles``,
``available_capabilities_by_role`` and the JSON-schema enum. Names and card texts are unchanged.
"""

from __future__ import annotations

import argparse
import copy
import json
import random
import time
from collections import defaultdict
from dataclasses import asdict, replace
from pathlib import Path

import common
from common import OLD_DECISION_MODELS, OLD_JSON_LLMS, OLD_ROUTERS, old_rows, task_groups
from routerlab.decision_models import DecisionContract
from routerlab.toolsandbox.contracts import ACTIONS
from routerlab.toolsandbox.policies import _routing_contract
from routerlab.toolsandbox.prompts import CARDS, CONTRACT

STATES_FILE = common.RESULTS / "s7_states.json"
OUT = common.RUNS / "s7"
STRATA = {"state_change": 8, "factual_answer": 8, "insufficient_information": 4}
SEED = 42
CONDITIONS = tuple(f"rot{r}" for r in range(len(ACTIONS))) + ("repeat",)
NEW_ROUTERS = {"laya": "laya.json", "pplx11": "pplx11.json", "qwen38_27b": "qwen38_27b.json",
               "qwen25_7b": "qwen25_7b.json"}


# --------------------------------------------------------------------------- permutation
def rotation(r: int) -> tuple[str, ...]:
    r %= len(ACTIONS)
    return ACTIONS[r:] + ACTIONS[:r]


def order_for(condition: str) -> tuple[str, ...]:
    return ACTIONS if condition == "repeat" else rotation(int(condition[3:]))


def reorder(mapping: dict, order) -> dict:
    keys = [k for k in order if k in mapping]
    if set(keys) != set(mapping):
        raise ValueError(f"Unexpected keys {sorted(set(mapping) - set(keys))}")
    return {k: mapping[k] for k in keys}


def permute_state(state: dict, order) -> dict:
    """Reorder every option list/map in a router_state; everything else is untouched."""
    out = copy.deepcopy(state)
    if "allowed_actions" in out:
        if set(out["allowed_actions"]) != set(ACTIONS):
            raise ValueError("allowed_actions differs from ACTIONS")
        out["allowed_actions"] = list(order)
    if "available_capabilities_by_role" in out:
        out["available_capabilities_by_role"] = reorder(out["available_capabilities_by_role"], order)
    if "agent_profiles" in out:
        out["agent_profiles"] = reorder(out["agent_profiles"], order)
    return out


def permute_contract(order, contract: DecisionContract = CONTRACT, cards: dict = CARDS) -> DecisionContract:
    return DecisionContract(contract.name, contract.instructions, tuple((k, cards[k]) for k in order))


def permute_response_format(response_format: dict, order) -> dict:
    out = copy.deepcopy(response_format)
    enum = out["json_schema"]["schema"]["properties"]["action"]["enum"]
    if set(enum) != set(ACTIONS):
        raise ValueError("schema enum differs from ACTIONS")
    out["json_schema"]["schema"]["properties"]["action"]["enum"] = list(order)
    return out


def canonical_state(state: dict) -> dict:
    return permute_state(state, ACTIONS)


# --------------------------------------------------------------------------- state set
def sample_states() -> dict:
    if STATES_FILE.exists():
        raise FileExistsError(f"{STATES_FILE} exists; the state set is frozen once written")
    rng = random.Random(SEED)
    groups = task_groups()
    tasks = common.task_ids()
    chosen = []
    for group, n in STRATA.items():
        pool = sorted(t for t in tasks if groups[t] == group)
        chosen += [(group, t) for t in rng.sample(pool, n)]
    traces = {m: old_rows(m) for m in OLD_ROUTERS}
    states = []
    for group, task in chosen:
        method = rng.choice(OLD_ROUTERS)
        trajectory = traces[method][task]["trajectory"]
        last = len(trajectory) - 1
        names = {0: "first", last // 2: "middle", last: "last"}   # later names win on collision
        seen = []
        for step in sorted(names):
            position = names[step]
            state = trajectory[step]["router_state"]
            if any(state == s for s in seen):
                continue
            seen.append(state)
            states.append({"key": f"{task}|{method}|{step}", "task_id": task, "group": group,
                           "source_router": method, "step": step, "position": position,
                           "router_state": state})
    states = states[:60]
    value = {"seed": SEED, "strata": STRATA, "created": time.strftime("%Y-%m-%dT%H:%M:%S"),
             "conditions": list(CONDITIONS), "states": states}
    common.write_json(STATES_FILE, value)
    return value


# --------------------------------------------------------------------------- callers
def router_config(router: str) -> dict:
    from routerlab.toolsandbox.config import load_config
    path = (common.SUPPLEMENT_CONFIGS / NEW_ROUTERS[router] if router in NEW_ROUTERS
            else common.ORIGINAL_CONFIGS / f"{router}.json")
    return load_config(path)


class DecisionCaller:
    """Same request as TypedPolicy, with a rotated contract and state."""

    def __init__(self, config: dict):
        from routerlab.config import DecisionModelConfig
        from routerlab.decision_models import build_decision_adapter
        self.config = config
        # The contract and cards the frozen policies send for this config (v1: CONTRACT, CARDS).
        self.contract, self.cards = _routing_contract(config)
        self.adapters = {}
        agent = None                      # load a local model (Laya) once, share it across orders
        for condition in CONDITIONS:
            order = order_for(condition)
            if order not in self.adapters:
                self.adapters[order] = build_decision_adapter(
                    DecisionModelConfig(**config["router_model"]),
                    contract=permute_contract(order, self.contract, self.cards), agent=agent)
                agent = getattr(self.adapters[order][1], "agent", None)

    def __call__(self, state: dict, order) -> dict:
        model, adapter = self.adapters[order]
        adapter.model = replace(model, timeout_seconds=self.config["requests"]["router_timeout_seconds"])
        request = permute_state({**state, "agent_profiles": self.cards}, order)
        result = adapter.decide(request)
        return {"action": result.choice, "valid": result.choice in ACTIONS and not result.metadata.get("refusal"),
                "usage": asdict(result.usage), "metadata": dict(result.metadata),
                "probabilities": dict(result.probabilities or {})}


class JsonCaller:
    """Same messages as GenerativePolicy, with a rotated state and schema enum."""

    def __init__(self, config: dict):
        self.config = config
        self.contract, self.cards = _routing_contract(config)

    def __call__(self, state: dict, order) -> dict:
        from routerlab.database.clients import ChatClient
        settings = copy.deepcopy(self.config["router_model"])
        settings["extra_body"]["response_format"] = permute_response_format(
            settings["extra_body"]["response_format"], order)
        messages = [
            {"role": "system", "content": self.contract.instructions + ' Return only JSON: {"action":"ROLE_ID_OR_STOP"}.'},
            {"role": "user", "content": json.dumps(permute_state({**state, "agent_profiles": self.cards}, order),
                                                   ensure_ascii=False)},
        ]
        response = ChatClient(settings, self.config["requests"]).call(
            messages, max_tokens=self.config["output_caps"]["router"],
            deadline=time.monotonic() + 120, timeout=self.config["requests"]["router_timeout_seconds"])
        try:
            value = json.loads(response["text"])
            action = value.get("action") if isinstance(value, dict) else None
        except (ValueError, TypeError):
            action = None
        return {"action": action, "valid": action in ACTIONS, "usage": response["usage"],
                "resolved_model": response.get("resolved_model"), "text": response["text"][:500]}


def run_router(router: str) -> Path:
    states = json.loads(STATES_FILE.read_text(encoding="utf-8"))["states"]
    config = router_config(router)
    caller = DecisionCaller(config) if config["workflow"]["router"] == "decision_model" else JsonCaller(config)
    path = OUT / f"{router}.jsonl"
    path.parent.mkdir(parents=True, exist_ok=True)
    done = set()
    if path.exists():
        done = {(r["state_key"], r["condition"]) for r in common.read_jsonl(path)}
    with path.open("a", encoding="utf-8") as handle:
        for item in states:
            for condition in CONDITIONS:
                if (item["key"], condition) in done:
                    continue
                order = order_for(condition)
                started = time.perf_counter()
                try:
                    result, error = caller(item["router_state"], order), None
                except Exception as exc:          # recorded as an invalid output, never retried silently
                    result, error = {"action": None, "valid": False}, f"{type(exc).__name__}: {exc}"[:500]
                handle.write(json.dumps({
                    "router": router, "state_key": item["key"], "task_id": item["task_id"], "group": item["group"],
                    "condition": condition, "order": list(order), "first_option": order[0],
                    "latency_s": time.perf_counter() - started, "error": error, **result,
                }, ensure_ascii=False) + "\n")
                handle.flush()
    return path


# --------------------------------------------------------------------------- analysis
def _bootstrap(per_task: dict[str, tuple[float, float]], reps: int = 10000, seed: int = SEED):
    """Ratio estimator (events / trials) with task-level resampling; returns point, lo, hi."""
    tasks = sorted(per_task)
    num = sum(per_task[t][0] for t in tasks)
    den = sum(per_task[t][1] for t in tasks)
    if not den:
        return None
    rng = random.Random(seed)
    stats = []
    for _ in range(reps):
        sample = [per_task[tasks[rng.randrange(len(tasks))]] for _ in tasks]
        d = sum(x[1] for x in sample)
        if d:
            stats.append(sum(x[0] for x in sample) / d)
    stats.sort()
    return {"rate": num / den, "events": num, "trials": den,
            "ci95": [stats[int(0.025 * len(stats))], stats[int(0.975 * len(stats)) - 1]]}


def analyze(routers: list[str]) -> dict:
    out = {}
    for router in routers:
        rows = common.read_jsonl(OUT / f"{router}.jsonl")
        by_state = defaultdict(dict)
        for row in rows:
            by_state[(row["task_id"], row["state_key"])][row["condition"]] = row
        flip, noise, first, invalid = (defaultdict(lambda: [0, 0]) for _ in range(4))
        for (task, _), conds in by_state.items():
            base = conds.get("rot0")
            for condition, row in conds.items():
                invalid[task][0] += not row["valid"]
                invalid[task][1] += 1
                if condition != "repeat" and row["valid"]:
                    first[task][0] += row["action"] == row["first_option"]
                    first[task][1] += 1
            if not base or not base["valid"]:
                continue
            for condition, row in conds.items():
                if condition == "rot0" or not row["valid"]:
                    continue
                target = noise if condition == "repeat" else flip
                target[task][0] += row["action"] != base["action"]
                target[task][1] += 1
        out[router] = {
            "states": len(by_state), "calls": len(rows),
            "flip_vs_original": _bootstrap(dict(flip)),
            "flip_on_repeat_noise_floor": _bootstrap(dict(noise)),
            "first_position_rate": _bootstrap(dict(first)), "position_independent_level": 1 / len(ACTIONS),
            "invalid_output": _bootstrap(dict(invalid)),
        }
    common.write_json(common.RESULTS / "order_sensitivity.json", out)
    return out


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("sample")
    r = sub.add_parser("run")
    r.add_argument("--router", required=True, choices=list(OLD_ROUTERS) + list(NEW_ROUTERS))
    a = sub.add_parser("analyze")
    a.add_argument("--routers", nargs="+", default=list(NEW_ROUTERS) + list(OLD_ROUTERS))
    args = parser.parse_args()
    if args.command == "sample":
        value = sample_states()
        print(f"{len(value['states'])} states from {len({s['task_id'] for s in value['states']})} tasks -> {STATES_FILE}")
    elif args.command == "run":
        from routerlab.cli import _load_environment
        _load_environment()
        print(run_router(args.router))
    else:
        print(json.dumps(analyze(args.routers), indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
