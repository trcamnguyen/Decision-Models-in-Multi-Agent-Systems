"""Paired ToolSandbox Maps and blocker-parser experiments on frozen harnesses."""

from __future__ import annotations

import argparse
from collections import Counter
from concurrent.futures import ProcessPoolExecutor, as_completed
from dataclasses import replace
import hashlib
import json
import os
from pathlib import Path
import sys
from time import monotonic

from dotenv import load_dotenv


ROOT = Path(__file__).resolve().parents[1]
MAPS_OLD = "https://maps-data.p.rapidapi.com/searchmaps.php"
MAPS_NEW = "https://maps-data3.p.rapidapi.com/api/maps-data-api/searchmaps.php"
PARSER_CASES = {
    "find_current_city_insufficient_information", "find_current_city_low_battery_mode_insufficient_information",
    "find_current_location_insufficient_information", "find_current_location_low_battery_mode_insufficient_information",
    "find_current_city_low_battery_mode", "find_current_city_low_battery_mode_alt",
    "find_address_with_lat_lon", "send_message_with_contact_content_cellular_off",
}
LOCATION_CASES = {task for task in PARSER_CASES if "insufficient_information" in task}
FROZEN = {
    "single": ROOT / "runs/freeze-ts-operation-single-cap7-20261216",
    "pplx": ROOT / "runs/freeze-ts-operation-repeats-20261216",
}
ORIGINAL = {
    "single": FROZEN["single"] / "runs/toolsandbox/operation_single_cap7/full129-single-cap7-observe-s42",
    "pplx": FROZEN["pplx"] / "runs/toolsandbox/operation_pplx/full129-observe-repeats-s42",
}


def read(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def write(path: Path, value) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding="utf-8")
    temporary.replace(path)


def fix_coordinate_blocker(original, artifact, raw, events, kwargs, *, coordinate_source_seen=False):
    """Recover a blocker misclassified as repairable by tool availability alone."""
    if (artifact.outcome_check != "reported_missing_tool_is_available" or artifact.blocked_tool != "search_lat_lon"
            or "get_current_location" in kwargs["available_tool_names"] or coordinate_source_seen):
        return artifact
    if not any(event["event_id"] in artifact.evidence_refs and event["tool"] == "search_lat_lon"
               and event.get("rejected_proposal") == "unobserved_coordinates" for event in events):
        return artifact
    from routerlab.toolsandbox.parsing import _object

    value = _object(raw)
    if not isinstance(value.get("message_to_user"), str) or not value["message_to_user"].strip():
        return artifact
    repaired = original(json.dumps({**value, "blocked_tool": "get_current_location"}), **kwargs)
    if repaired.task_outcome != "system_blocker" or not repaired.message_to_user:
        return artifact
    return replace(repaired, outcome_check="missing_coordinate_source_verified")


_arm = ""
_state = None
_api = []
_scenarios = {}
_config = {}
_clients = {}
_policy = None


def instrument() -> None:
    from routerlab.toolsandbox import workflow
    from tool_sandbox.tools import rapid_api_search_tools as upstream

    original_request = upstream.rapid_api_get_request
    original_dispatch = workflow._dispatch
    original_parse = workflow.parse_artifact

    def request(url, params, headers):
        if url != MAPS_OLD:
            return original_request(url, params, headers)
        if not upstream.get_wifi_status() or not os.getenv("RAPID_API_KEY"):
            return original_request(url, params, headers)
        endpoint = MAPS_NEW if _arm == "maps_new" else MAPS_OLD
        host = endpoint.split("/")[2]
        event = {"endpoint": endpoint, "query": params.get("query")}
        _api.append(event)
        try:
            response = upstream.requests.get(endpoint, params=params, headers={
                **headers, "X-RapidAPI-Host": host, "X-RapidAPI-Key": os.environ["RAPID_API_KEY"],
            }, timeout=25)
        except upstream.requests.RequestException as exc:
            event["outcome"] = type(exc).__name__
            raise RuntimeError(f"Maps request failed: {type(exc).__name__}") from None
        event["status"] = response.status_code
        if not response.ok:
            event["outcome"] = "http_error"
            if _arm == "maps_new":
                raise RuntimeError(f"Maps Data3 provider error HTTP {response.status_code}")
            return response.json()
        try:
            body = response.json()
        except ValueError:
            event["outcome"] = "invalid_json"
            raise
        data = body.get("data") if isinstance(body, dict) else None
        event["outcome"] = "places" if data else "empty_places" if isinstance(data, list) else "invalid_schema"
        event["places"] = len(data) if isinstance(data, list) else None
        if _arm == "maps_new" and not isinstance(data, list):
            raise RuntimeError("Maps Data3 response has no place list")
        return body

    def dispatch(role, state, *args, **kwargs):
        global _state
        _state = state
        try:
            return original_dispatch(role, state, *args, **kwargs)
        finally:
            _state = None

    def parse(raw, role, **kwargs):
        values = {"role": role, **kwargs}
        result = original_parse(raw, **values)
        if _arm == "parser_new" and _state is not None:
            coordinate_source_seen = any(e["tool"] == "get_current_location" and not e.get("error")
                                         for e in _state.tool_events)
            return fix_coordinate_blocker(original_parse, result, raw, _state.tool_events, values,
                                          coordinate_source_seen=coordinate_source_seen)
        return result

    upstream.rapid_api_get_request = request
    workflow._dispatch = dispatch
    workflow.parse_artifact = parse


def configure(method: str, output: Path, inventory: Path):
    sys.path.insert(0, str(FROZEN[method] / "src"))
    from routerlab.toolsandbox.config import load_config

    batch = read(ORIGINAL[method] / "shards/batch.json")
    original = batch["original_config"]
    config_path = output / method / "configuration.json"
    normalized = {**original, "dataset": {**original["dataset"], "manifest": str(inventory)},
                  "output_dir": str(output)}
    if config_path.exists():
        if read(config_path) != normalized:
            raise ValueError("Saved configuration differs from the frozen original")
    else:
        write(config_path, normalized)
    return load_config(config_path)


def init_worker(method: str, output: Path, inventory: Path):
    global _scenarios, _config, _clients, _policy
    _config = configure(method, output, inventory)
    from routerlab.database.clients import ChatClient
    from routerlab.toolsandbox.official import load_named_scenarios
    from routerlab.toolsandbox.policies import TypedPolicy

    instrument()
    _scenarios = load_named_scenarios(_config["dataset"]["seed"])
    _clients = {k: ChatClient(v, _config["requests"]) for k, v in _config["models"].items()}
    _policy = TypedPolicy(_config) if method == "pplx" else None


def classify(method: str, output: Path, inventory: Path):
    config = configure(method, output, inventory)
    from routerlab.toolsandbox.official import load_named_scenarios

    manifest = read(inventory)
    scenarios = load_named_scenarios(config["dataset"]["seed"])
    ids = [item["task_id"] for item in manifest["episodes"]]
    maps = [task for task in ids if "search_location_around_lat_lon" in
            scenarios[task].starting_context.get_available_tools(scrambling_allowed=True)]
    if len(maps) != 18 or not PARSER_CASES.issubset(ids) or set(maps) & PARSER_CASES:
        raise ValueError("Unexpected experiment task set")
    return {"maps": maps, "parser": [task for task in ids if task in PARSER_CASES]}, manifest["episodes"]


def run_pair(study, spec, method, output):
    global _arm
    from routerlab.toolsandbox.workflow import run_episode_with_retry

    task = spec["task_id"]
    order = [f"{study}_old", f"{study}_new"]
    if hashlib.sha256(f"{method}/{task}".encode()).digest()[0] % 2:
        order.reverse()
    report = {}
    for arm in order:
        _arm = arm
        _api.clear()
        path = output / method / arm / f"{task}.json"
        if path.exists():
            continue
        start = monotonic()
        public, private = run_episode_with_retry(spec, _scenarios, _config, _clients, _policy)
        result = {"method": method, "arm": arm, "trace": public, "evaluation": private,
                  "maps_requests": _api, "wall_seconds_with_retries": monotonic() - start}
        if public.get("termination_reason") == "executor_error":
            write(path.with_suffix(".error.json"), result)
        else:
            write(path, result)
        report[arm] = (public["termination_reason"], round(private["metrics"]["similarity"], 3),
                       dict(Counter(event["outcome"] for event in _api)))
    return task, report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--method", choices=tuple(FROZEN), required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--workers", type=int, default=2)
    parser.add_argument("--smoke", action="store_true")
    args = parser.parse_args()
    os.environ.setdefault("POLARS_MAX_THREADS", "2")
    for path in (ROOT / ".env", ROOT.parent / ".env"):
        load_dotenv(path)
    output, inventory = args.output.resolve(), ROOT / "manifests/toolsandbox_inventory_s42.json"
    plan, episodes = classify(args.method, output, inventory)
    plan_path = output / args.method / "plan.json"
    metadata = {"frozen_source": str(FROZEN[args.method]),
                "pilot_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(), **plan}
    if plan_path.exists() and read(plan_path) != metadata:
        raise ValueError("Saved task sets or pilot script differ; use a new output directory")
    write(plan_path, metadata)
    if args.smoke:
        plan = {"maps": ["find_phone_number_with_location_name"],
                "parser": ["find_current_location_insufficient_information"]}
    tasks = [(study, item) for study, ids in plan.items() for item in episodes if item["task_id"] in ids]
    tasks.sort(key=lambda pair: hashlib.sha256(pair[1]["task_id"].encode()).digest())
    print(f"{args.method}: {len(tasks)} paired tasks", flush=True)
    with ProcessPoolExecutor(max_workers=args.workers, initializer=init_worker,
                             initargs=(args.method, output, inventory)) as pool:
        jobs = [pool.submit(run_pair, study, item, args.method, output) for study, item in tasks]
        for index, job in enumerate(as_completed(jobs), 1):
            task, report = job.result()
            print(f"{args.method} [{index}/{len(jobs)}] {task} {report}", flush=True)
    missing = [f"{study}_{arm}/{item['task_id']}" for study, item in tasks for arm in ("old", "new")
               if not (output / args.method / f"{study}_{arm}" / f"{item['task_id']}.json").is_file()]
    print(f"{args.method}: {2 * len(tasks) - len(missing)}/{2 * len(tasks)} episodes, pending={missing}", flush=True)
    return int(bool(missing))


if __name__ == "__main__":
    raise SystemExit(main())
