"""Stage 1 smoke: the same 3 tasks (one per end-task group) for every new router.

Policies are built exactly as ``toolsandbox.cli.run_command`` builds them (or as run_baseline.py
for random/fixed); configs are loaded unchanged. Output: runs/toolsandbox/v1-supplement/smoke/<name>/.

  python scripts/toolsandbox_supplement/smoke.py select            # freeze smoke_tasks.json once
  python scripts/toolsandbox_supplement/smoke.py run --router laya  # resumable
"""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

import common
from baseline_policies import build_policy
from routerlab.cli import _load_environment
from routerlab.database.clients import ChatClient
from routerlab.toolsandbox.cli import _preflight, _read
from routerlab.toolsandbox.config import load_config
from routerlab.toolsandbox.maps import maps_provider
from routerlab.toolsandbox.official import RAPID_API_TOOLS, load_named_scenarios
from routerlab.toolsandbox.policies import GenerativePolicy, TypedPolicy
from routerlab.toolsandbox.runlog import RunStore
from routerlab.toolsandbox.workflow import run_episode_with_retry

TASKS = common.RESULTS / "smoke_tasks.json"
ROUTERS = {"random": ("random.json", "random", 42), "fixed": ("fixed.json", "fixed", None),
           "laya": ("laya.json", None, None), "qwen38_27b": ("qwen38_27b.json", None, None),
           "qwen25_7b": ("qwen25_7b.json", None, None), "pplx11": ("pplx11.json", None, None)}


def select() -> int:
    if TASKS.exists():
        raise SystemExit(f"{TASKS} already frozen")
    manifest = _read(load_config(common.SUPPLEMENT_CONFIGS / "random.json")["dataset"]["manifest"])
    rapid = {e["task_id"] for e in manifest["episodes"] if RAPID_API_TOOLS.intersection(e.get("required_tools", []))}
    groups = common.task_groups()
    chosen = {}
    for group in ("state_change", "factual_answer", "insufficient_information"):
        pool = sorted(t for t, g in groups.items() if g == group)
        if group == "factual_answer":  # make the smoke exercise the RapidAPI key and the upstream services
            pool = [t for t in pool if t in rapid]
        chosen[group] = min(pool, key=lambda t: hashlib.sha256(f"smoke|42|{t}".encode()).hexdigest())
    common.write_json(TASKS, {"rule": "per group: min sha256('smoke|42|task'); factual task restricted to RapidAPI tasks",
                              "tasks": chosen, "uses_rapidapi": {g: t in rapid for g, t in chosen.items()}})
    print(json.dumps(chosen, indent=1))
    return 0


def run(name: str) -> int:
    _load_environment()
    file, kind, seed = ROUTERS[name]
    config = load_config(common.SUPPLEMENT_CONFIGS / file)
    report = _preflight(config)
    if not report["ok"]:
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return 1
    if kind:
        policy = build_policy(kind, seed)
    elif config["workflow"]["router"] == "decision_model":
        policy = TypedPolicy(config)
    else:
        policy = GenerativePolicy(ChatClient(config["router_model"], config["requests"]), config)
    wanted = list(json.loads(TASKS.read_text(encoding="utf-8"))["tasks"].values())
    manifest = _read(config["dataset"]["manifest"])
    specs = [e for e in manifest["episodes"] if e["task_id"] in wanted]
    scenarios = load_named_scenarios(config["dataset"]["seed"])
    store = RunStore(common.RUNS / "smoke" / name, resume=True)
    clients = {alias: ChatClient(s, config["requests"]) for alias, s in config["models"].items()}
    events = []
    with maps_provider(config["services"]["maps_backend"], events):
        for spec in specs:
            if spec["task_id"] in store.completed:
                continue
            print(f"[{name}] {spec['task_id']}", flush=True)
            events.clear()
            public, private = run_episode_with_retry(spec, scenarios, config, clients, policy)
            if events:
                public["maps_requests"] = events.copy()
            if kind:
                public["policy_override"] = {"policy": kind, "policy_seed": seed}
            store.write(public, private)
    print(json.dumps(store.summarize(), indent=1))
    return 0


def main() -> int:
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("select")
    sub.add_parser("run").add_argument("--router", choices=sorted(ROUTERS), required=True)
    args = parser.parse_args()
    return select() if args.command == "select" else run(args.router)


if __name__ == "__main__":
    raise SystemExit(main())
