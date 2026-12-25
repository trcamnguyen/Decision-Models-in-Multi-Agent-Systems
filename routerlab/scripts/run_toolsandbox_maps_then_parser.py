"""Run 22 frozen ToolSandbox tasks first with Maps Data3, then with the parser fix."""

from __future__ import annotations

import argparse
from concurrent.futures import ProcessPoolExecutor, as_completed
import hashlib
import json
from multiprocessing import Manager
import os
from pathlib import Path
from time import monotonic, sleep

from dotenv import load_dotenv

import run_toolsandbox_maps_parser_study as pilot


PHASES = ("maps_only", "maps_plus_parser")
MAPS_ATTEMPTS = 3
MIN_REQUEST_GAP_SECONDS = 1.5
MAX_INLINE_WAIT_SECONDS = 12
HTTP_TIMEOUT_SECONDS = 18
RETRYABLE_STATUS = {429, 500, 502, 503, 504}
INVENTORY = pilot.ROOT / "manifests/toolsandbox_inventory_s42.json"
SAVED_PLAN = pilot.ROOT / "runs/toolsandbox/maps-parser-study-s42"


def retry_delay(header, attempt: int) -> float:
    try:
        delay = float(header)
    except (TypeError, ValueError):
        delay = 0
    return max(2 ** (attempt - 1), delay)


def install_stable_maps(lock, next_allowed):
    from tool_sandbox.tools import rapid_api_search_tools as upstream

    original_request = upstream.rapid_api_get_request
    host = pilot.MAPS_NEW.split("/")[2]

    def request(url, params, headers):
        if url != pilot.MAPS_OLD:
            return original_request(url, params, headers)
        if not upstream.get_wifi_status():
            raise ConnectionError("Wifi is not enabled")
        api_key = os.getenv("RAPID_API_KEY")
        if not api_key:
            raise PermissionError("RAPID_API_KEY must be provided for Maps Data3")
        for attempt in range(1, MAPS_ATTEMPTS + 1):
            event = {"endpoint": pilot.MAPS_NEW, "query": params.get("query"), "attempt": attempt}
            with lock:
                wait_seconds = max(0, next_allowed.value - monotonic())
                if wait_seconds > MAX_INLINE_WAIT_SECONDS:
                    pilot._api.append({**event, "outcome": "provider_cooldown", "http_attempted": False})
                    raise RuntimeError("Maps Data3 requested a longer cooldown; request deferred")
                sleep(wait_seconds)
                started = monotonic()
                next_allowed.value = started + MIN_REQUEST_GAP_SECONDS
                pilot._api.append(event)
                try:
                    response = upstream.requests.get(pilot.MAPS_NEW, params=params, headers={
                        **headers, "X-RapidAPI-Host": host, "X-RapidAPI-Key": api_key,
                    }, timeout=HTTP_TIMEOUT_SECONDS)
                except (upstream.requests.Timeout, upstream.requests.ConnectionError) as exc:
                    event.update(outcome=type(exc).__name__, seconds=monotonic() - started)
                    next_allowed.value = max(next_allowed.value, monotonic() + retry_delay(None, attempt))
                    if attempt == MAPS_ATTEMPTS:
                        raise RuntimeError(f"Maps Data3 request failed: {type(exc).__name__}") from None
                    continue
                event.update(status=response.status_code, seconds=monotonic() - started)
                if not response.ok:
                    event["outcome"] = "http_error"
                    delay = retry_delay(response.headers.get("Retry-After"), attempt)
                    if response.status_code in RETRYABLE_STATUS:
                        next_allowed.value = max(next_allowed.value, monotonic() + delay)
                        if attempt < MAPS_ATTEMPTS and delay <= MAX_INLINE_WAIT_SECONDS:
                            continue
                    raise RuntimeError(f"Maps Data3 provider error HTTP {response.status_code}")
            try:
                body = response.json()
            except ValueError:
                event["outcome"] = "invalid_json"
                raise RuntimeError("Maps Data3 response is not JSON") from None
            data = body.get("data") if isinstance(body, dict) else None
            if not isinstance(data, list):
                event["outcome"] = "invalid_schema"
                raise RuntimeError("Maps Data3 response has no place list")
            event.update(outcome="places" if data else "empty_places", places=len(data))
            return body

    upstream.rapid_api_get_request = request


def init_worker(method: str, output: Path, lock, next_allowed):
    pilot.init_worker(method, output, INVENTORY)
    install_stable_maps(lock, next_allowed)


def result_path(output: Path, method: str, phase: str, task: str) -> Path:
    return output / method / phase / f"{task}.json"


def run_episode(output, method, phase, spec):
    from routerlab.toolsandbox.workflow import run_episode_with_retry

    pilot._arm = "parser_new" if phase == "maps_plus_parser" else "maps_new"
    pilot._api.clear()
    started = monotonic()
    public, private = run_episode_with_retry(spec, pilot._scenarios, pilot._config, pilot._clients, pilot._policy)
    path = result_path(output, method, phase, spec["task_id"])
    is_error = public.get("termination_reason") == "executor_error"
    pilot.write(path.with_suffix(".error.json") if is_error else path, {
        "method": method, "arm": phase, "trace": public, "evaluation": private,
        "maps_requests": pilot._api, "wall_seconds_with_retries": monotonic() - started,
    })
    return public["termination_reason"], round(private["metrics"]["similarity"], 3)


def prepare(output: Path):
    plans = {method: pilot.read(SAVED_PLAN / method / "plan.json") for method in pilot.FROZEN}
    plan = plans["single"]
    if any(other["maps"] != plan["maps"] or other["parser"] != plan["parser"] for other in plans.values()):
        raise ValueError("Pilot task sets differ by method")
    maps = set(plan["maps"])
    tasks = maps | pilot.LOCATION_CASES
    if len(maps) != 18 or len(tasks) != 22 or not pilot.LOCATION_CASES.issubset(plan["parser"]):
        raise ValueError("Expected 18 Maps tasks and four distinct location blockers")
    inventory = pilot.read(INVENTORY)
    episodes = [spec for spec in inventory["episodes"] if spec["task_id"] in tasks]
    if len(episodes) != 22:
        raise ValueError("Not all 22 tasks are in the original manifest")
    episodes.sort(key=lambda spec: hashlib.sha256(spec["task_id"].encode()).hexdigest())
    metadata = {
        "phases": list(PHASES), "maps_tasks": sorted(maps), "location_tasks": sorted(pilot.LOCATION_CASES),
        "methods": {method: str(base) for method, base in pilot.FROZEN.items()},
        "maps_endpoint": pilot.MAPS_NEW, "attempts": MAPS_ATTEMPTS,
        "min_request_gap_seconds": MIN_REQUEST_GAP_SECONDS, "http_timeout_seconds": HTTP_TIMEOUT_SECONDS,
        "runner_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        "pilot_sha256": hashlib.sha256(Path(pilot.__file__).read_bytes()).hexdigest(),
        "inventory_sha256": hashlib.sha256(INVENTORY.read_bytes()).hexdigest(),
    }
    path = output / "plan.json"
    if path.exists() and pilot.read(path) != metadata:
        raise ValueError("Run metadata changed; choose a new output folder")
    pilot.write(path, metadata)
    # Write config snapshots in the parent, once per method, before spawning workers.
    for method in pilot.FROZEN:
        original = pilot.read(pilot.ORIGINAL[method] / "shards/batch.json")["original_config"]
        config = {**original, "dataset": {**original["dataset"], "manifest": str(INVENTORY)},
                  "output_dir": str(output)}
        path = output / method / "configuration.json"
        if path.exists() and pilot.read(path) != config:
            raise ValueError(f"Frozen configuration changed for {method}")
        pilot.write(path, config)
    return episodes


def run_phase(pools, output: Path, phase: str, episodes: list[dict]) -> bool:
    total = len(episodes) * len(pools)

    def unfinished():
        return [(method, spec) for spec in episodes for method in pools
                if not result_path(output, method, phase, spec["task_id"]).is_file()]

    for attempt in (1, 2):
        todo = unfinished()
        print(f"{phase}: {total - len(todo)}/{total} saved, sweep {attempt}", flush=True)
        if not todo:
            break
        jobs = {pools[method].submit(run_episode, output, method, phase, spec): (method, spec["task_id"])
                for method, spec in todo}
        for index, future in enumerate(as_completed(jobs), 1):
            method, task = jobs[future]
            try:
                status, similarity = future.result()
            except Exception as exc:
                status, similarity = type(exc).__name__, None
                detail = str(exc)[:400]
                for name in ("OPENROUTER_API_KEY", "RAPID_API_KEY"):
                    if key := os.getenv(name):
                        detail = detail.replace(key, "[REDACTED]")
                pilot.write(result_path(output, method, phase, task).with_suffix(".exception.json"), {
                    "type": status, "message": detail,
                })
            print(f"[{index}/{len(jobs)}] {phase} {method} {task}: {status}, similarity={similarity}", flush=True)
    pending = unfinished()
    print(f"{phase}: {total - len(pending)}/{total} complete", flush=True)
    return not pending


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--workers-per-method", type=int, default=3)
    args = parser.parse_args()
    if args.workers_per_method < 1:
        parser.error("--workers-per-method must be positive")
    for var in ("OPENBLAS_NUM_THREADS", "OMP_NUM_THREADS", "POLARS_MAX_THREADS"):
        os.environ.setdefault(var, "1")
    for path in (pilot.ROOT / ".env", pilot.ROOT.parent / ".env"):
        load_dotenv(path)
    missing = [name for name in ("OPENROUTER_API_KEY", "RAPID_API_KEY") if not os.getenv(name)]
    if missing:
        parser.error(f"Missing credentials: {', '.join(missing)}")
    output = args.output.resolve()
    episodes = prepare(output)
    with Manager() as manager:
        lock, not_before = manager.Lock(), manager.Value("d", 0)
        pools = {method: ProcessPoolExecutor(max_workers=args.workers_per_method, initializer=init_worker,
                                             initargs=(method, output, lock, not_before))
                 for method in pilot.FROZEN}
        try:
            for phase in PHASES:
                if not run_phase(pools, output, phase, episodes):
                    return 1
        finally:
            for pool in pools.values():
                pool.shutdown()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
