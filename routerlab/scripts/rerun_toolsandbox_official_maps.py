"""Refresh the 18 Maps-eligible ToolSandbox scenarios for the official 13 methods."""

from __future__ import annotations

import argparse
from collections import Counter
from concurrent.futures import ProcessPoolExecutor, as_completed
from concurrent.futures.process import BrokenProcessPool
from functools import lru_cache
import hashlib
import json
from multiprocessing import Manager
import os
from pathlib import Path
import sys

from dotenv import load_dotenv

import run_toolsandbox_maps_parser_study as pilot
import run_toolsandbox_maps_then_parser as maps


ROUTER_FREEZE = pilot.FROZEN["pplx"]
INVENTORY = maps.INVENTORY
ARM = "maps_only"
ORIGINAL = {"single_cap7": pilot.ORIGINAL["single"], **{
    method: ROUTER_FREEZE / "runs/toolsandbox" / f"operation_{method}" / "full129-observe-repeats-s42"
    for method in ("clef2", "deepseek", "gemini", "gemini38", "jev", "jev114", "liquid", "luna",
                   "luna_json", "mammoth", "pplx", "qwen4")
}}


def cache_key(params):
    return hashlib.sha256(json.dumps(params, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def prepare(output: Path):
    subset = set(pilot.read(maps.SAVED_PLAN / "single/plan.json")["maps"])
    inventory = pilot.read(INVENTORY)
    episodes = [spec for spec in inventory["episodes"] if spec["task_id"] in subset]
    if len(episodes) != 18 or len({spec["task_id"] for spec in episodes}) != 18:
        raise ValueError("Expected the 18 Maps-eligible tasks from the audited pilot manifest")
    revisions = {
        "maps_endpoint": pilot.MAPS_NEW, "maps_attempts": maps.MAPS_ATTEMPTS,
        "maps_min_request_gap_seconds": maps.MIN_REQUEST_GAP_SECONDS,
        "maps_timeout_seconds": maps.HTTP_TIMEOUT_SECONDS,
        "maps_cache": "same endpoint and exact params, nonempty 200 responses only",
        "runner_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        "maps_adapter_sha256": hashlib.sha256(Path(maps.__file__).read_bytes()).hexdigest(),
        "inventory_sha256": hashlib.sha256(INVENTORY.read_bytes()).hexdigest(),
    }
    metadata = {**revisions, "task_ids": sorted(subset), "methods": {k: str(v) for k, v in ORIGINAL.items()}}
    plan_path = output / "plan.json"
    if plan_path.exists() and pilot.read(plan_path) != metadata:
        raise ValueError("Saved run metadata differs from this invocation")
    pilot.write(plan_path, metadata)
    for method, original_path in ORIGINAL.items():
        original = pilot.read(original_path / "shards/batch.json")["original_config"]
        config = {**original, "dataset": {**original["dataset"], "manifest": str(INVENTORY)},
                  "output_dir": str(output)}
        destination = output / method / "configuration.json"
        if destination.exists() and pilot.read(destination) != config:
            raise ValueError(f"Saved frozen config differs for {method}")
        pilot.write(destination, config)
    return episodes


def install_maps_cache(output: Path, cache_lock):
    from tool_sandbox.tools import rapid_api_search_tools as upstream

    live_request = upstream.rapid_api_get_request
    cache = output / "maps-cache"

    def use_entry(path, params):
        snapshot = pilot.read(path)
        if snapshot["endpoint"] != pilot.MAPS_NEW or snapshot["params"] != params or not snapshot["body"]["data"]:
            raise ValueError("Maps cache entry does not match its request")
        pilot._api.append({"endpoint": pilot.MAPS_NEW, "query": params.get("query"), "outcome": "places",
                           "places": len(snapshot["body"]["data"]), "cached": True, "http_attempted": False})
        return snapshot["body"]

    def request(url, params, headers):
        if url != pilot.MAPS_OLD or not upstream.get_wifi_status():
            return live_request(url, params, headers)
        path = cache / f"{cache_key(params)}.json"
        if path.is_file():
            return use_entry(path, params)
        with cache_lock:
            if path.is_file():
                return use_entry(path, params)
            body = live_request(url, params, headers)
            if body["data"]:
                pilot.write(path, {"endpoint": pilot.MAPS_NEW, "params": params, "body": body, "source": "live Data3 HTTP 200"})
            return body

    upstream.rapid_api_get_request = request


def init_worker(family: str, output: Path, lock, next_allowed, cache_lock):
    freeze = pilot.FROZEN["single"] if family == "single" else ROUTER_FREEZE
    sys.path.insert(0, str(freeze / "src"))
    from routerlab.toolsandbox import UPSTREAM_REVISION
    from routerlab.toolsandbox.official import installed_revision, load_named_scenarios

    if installed_revision() != UPSTREAM_REVISION:
        raise RuntimeError(f"Expected ToolSandbox revision {UPSTREAM_REVISION}")
    pilot._scenarios = load_named_scenarios(42)
    maps.install_stable_maps(lock, next_allowed)
    install_maps_cache(output, cache_lock)


@lru_cache(maxsize=13)
def method_runtime(output: Path, method: str):
    from routerlab.database.clients import ChatClient
    from routerlab.toolsandbox.config import load_config
    from routerlab.toolsandbox.policies import GenerativePolicy, TypedPolicy

    config = load_config(output / method / "configuration.json")
    clients = {name: ChatClient(value, config["requests"]) for name, value in config["models"].items()}
    if method == "single_cap7":
        policy = None
    elif config["workflow"]["router"] == "decision_model":
        policy = TypedPolicy(config)
    elif config["workflow"]["router"] == "model":
        policy = GenerativePolicy(ChatClient(config["router_model"], config["requests"]), config)
    else:
        raise ValueError(f"Unexpected policy for {method}")
    return config, clients, policy


def run_task(output, method, spec):
    pilot._config, pilot._clients, pilot._policy = method_runtime(output, method)
    return maps.run_episode(output, method, ARM, spec)


def pending(output, methods, episodes):
    return [(method, spec) for spec in episodes for method in methods
            if not maps.result_path(output, method, ARM, spec["task_id"]).is_file()]


def run_wave(output, jobs, family, workers, lock, next_allowed, cache_lock):
    crashed = False
    with ProcessPoolExecutor(max_workers=min(workers, len(jobs)), initializer=init_worker,
                             initargs=(family, output, lock, next_allowed, cache_lock)) as pool:
        futures = {pool.submit(run_task, output, method, spec): (method, spec["task_id"]) for method, spec in jobs}
        for future in as_completed(futures):
            method, task = futures[future]
            try:
                status, score = future.result()
            except Exception as exc:
                crashed |= isinstance(exc, BrokenProcessPool)
                status, score = type(exc).__name__, None
                detail = str(exc)[:450]
                for key in ("OPENROUTER_API_KEY", "RAPID_API_KEY"):
                    if secret := os.getenv(key):
                        detail = detail.replace(secret, "[REDACTED]")
                path = maps.result_path(output, method, ARM, task)
                pilot.write(path.with_suffix(".exception.json"), {"type": status, "message": detail})
            print(f"{method} {task}: {status}, similarity={score}", flush=True)
    return crashed


def run_family(output, methods, episodes, family, workers, lock, next_allowed, cache_lock):
    total = len(methods) * len(episodes)
    for sweep in (1, 2):
        jobs = pending(output, methods, episodes)
        if not jobs:
            return
        print(f"{family} {total - len(jobs)}/{total} saved, sweep {sweep}", flush=True)
        if family == "single":
            run_wave(output, jobs, family, workers, lock, next_allowed, cache_lock)
            continue
        while jobs:
            limit = workers * 8
            wave, jobs = jobs[:limit], jobs[limit:]
            if run_wave(output, wave, family, workers, lock, next_allowed, cache_lock):
                workers = max(1, workers - 2)
                print(f"Restarting router workers at concurrency {workers} after a Windows worker failure", flush=True)
            left = len(pending(output, methods, episodes))
            print(f"{family} {total - left}/{total} saved", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--router-workers", type=int, default=6)
    parser.add_argument("--method", action="append", choices=tuple(ORIGINAL))
    args = parser.parse_args()
    if args.router_workers < 1:
        parser.error("--router-workers must be positive")
    for var in ("OPENBLAS_NUM_THREADS", "OMP_NUM_THREADS", "POLARS_MAX_THREADS"):
        os.environ.setdefault(var, "1")
    for path in (pilot.ROOT / ".env", pilot.ROOT.parent / ".env"):
        load_dotenv(path)
    missing = [name for name in ("OPENROUTER_API_KEY", "RAPID_API_KEY") if not os.getenv(name)]
    if missing:
        parser.error(f"Missing credentials: {', '.join(missing)}")
    output = args.output.resolve()
    episodes = prepare(output)
    methods = tuple(dict.fromkeys(args.method or ORIGINAL))
    with Manager() as manager:
        lock, next_allowed, cache_lock = manager.Lock(), manager.Value("d", 0), manager.Lock()
        # Use the same Maps limiter while keeping the two historical workflow trees isolated.
        from concurrent.futures import ThreadPoolExecutor

        with ThreadPoolExecutor(max_workers=2) as pool:
            families = {"single": tuple(m for m in methods if m == "single_cap7"),
                        "routers": tuple(m for m in methods if m != "single_cap7")}
            work = [pool.submit(run_family, output, members, episodes, family,
                                2 if family == "single" else args.router_workers, lock, next_allowed, cache_lock)
                    for family, members in families.items() if members]
            for job in as_completed(work):
                job.result()
    missing = pending(output, methods, episodes)
    left = Counter(method for method, _ in missing)
    total = len(episodes) * len(methods)
    print(f"{total - len(missing)}/{total} results saved; pending={dict(left)}", flush=True)
    return int(bool(missing))


if __name__ == "__main__":
    raise SystemExit(main())
