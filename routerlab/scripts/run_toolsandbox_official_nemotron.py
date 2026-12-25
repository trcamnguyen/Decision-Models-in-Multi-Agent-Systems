"""Evaluate Nemotron on the frozen official ToolSandbox harness and Maps backend."""

import argparse
import hashlib
from multiprocessing import Manager
import os
from pathlib import Path
import shutil

from dotenv import load_dotenv

import rerun_toolsandbox_official_maps as official


ROOT = official.pilot.ROOT
REFERENCE = ROOT / "runs/toolsandbox/official-maps-data3-s42-final"
METHOD = "nemotron"
MODEL = "nvidia/nemotron-3.5-decision-8b"
ENDPOINT = "https://openrouter.ai/api/v1/decisions"


def prepare(output, checkpoint):
    episodes = official.pilot.read(official.INVENTORY)["episodes"]
    task_ids = {episode["task_id"] for episode in episodes}
    reference = official.pilot.read(REFERENCE / "plan.json")
    if len(episodes) != 129 or len(task_ids) != 129 or not set(reference["task_ids"]) <= task_ids:
        raise ValueError("Expected the official 129-task inventory")
    reference_config = REFERENCE / "pplx/configuration.json"
    config = official.pilot.read(reference_config)
    config.update(run_name="operation_nemotron", output_dir=str(output), router_model={
        **config["router_model"], "checkpoint": checkpoint, "base_url": ENDPOINT, "context_limit": 131072,
    })
    plan = {
        "method": METHOD, "checkpoint": checkpoint, "decisions_endpoint": ENDPOINT,
        "maps_endpoint": reference["maps_endpoint"], "maps_task_ids": reference["task_ids"],
        "task_ids": sorted(task_ids), "reference_config": str(reference_config),
        "reference_config_sha256": hashlib.sha256(reference_config.read_bytes()).hexdigest(),
        "inventory_sha256": hashlib.sha256(official.INVENTORY.read_bytes()).hexdigest(),
        "frozen_harness": str(official.ROUTER_FREEZE), "maps_seed_cache": str(REFERENCE / "maps-cache"),
        "router_mechanism": "frozen System One HTTP choice adapter",
    }
    if plan["inventory_sha256"] != reference["inventory_sha256"]:
        raise ValueError("The official inventory changed")
    for path, content in ((output / "plan.json", plan), (output / METHOD / "configuration.json", config)):
        if path.exists() and official.pilot.read(path) != content:
            raise ValueError(f"Saved run provenance changed: {path}")
        official.pilot.write(path, content)
    cache = output / "maps-cache"
    cache.mkdir(parents=True, exist_ok=True)
    for path in sorted((REFERENCE / "maps-cache").glob("*.json")):
        if not (cache / path.name).exists():
            shutil.copyfile(path, cache / path.name)
    return episodes


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--checkpoint", choices=(MODEL, MODEL + ":free"), required=True)
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--pilot", action="store_true", help="Run three fixed episodes using the same output directory")
    args = parser.parse_args()
    if args.workers < 1:
        parser.error("--workers must be positive")
    for name in ("OPENBLAS_NUM_THREADS", "OMP_NUM_THREADS", "POLARS_MAX_THREADS"):
        os.environ.setdefault(name, "1")
    for env_file in (ROOT / ".env", ROOT.parent / ".env"):
        load_dotenv(env_file)
    if not all(os.getenv(k) for k in ("OPENROUTER_API_KEY", "RAPID_API_KEY")):
        parser.error("OPENROUTER_API_KEY and RAPID_API_KEY are required")
    output = args.output.resolve()
    episodes = prepare(output, args.checkpoint)
    if args.pilot:
        pilot_ids = {"get_wifi", "find_distance_with_location_name_alt", "find_temperature_f_with_location_wifi_off"}
        episodes = [spec for spec in episodes if spec["task_id"] in pilot_ids]
        if len(episodes) != len(pilot_ids):
            raise ValueError("Pilot task missing from official inventory")
    with Manager() as manager:
        official.run_family(output, (METHOD,), episodes, "routers", args.workers,
                            manager.Lock(), manager.Value("d", 0), manager.Lock())
    missing = official.pending(output, (METHOD,), episodes)
    print(f"{len(episodes) - len(missing)}/{len(episodes)} Nemotron episodes saved", flush=True)
    return int(bool(missing))


if __name__ == "__main__":
    raise SystemExit(main())
