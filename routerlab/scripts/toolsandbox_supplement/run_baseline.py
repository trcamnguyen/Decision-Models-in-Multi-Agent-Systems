"""S1/S2 runner: random and fixed policies under the frozen E3 state contract.

  run      one process over the config's manifest (used by every shard)
  sharded  split the manifest over worker processes, then merge and summarize

The config is a copy of v1_report/jev114.json loaded with ``load_config`` (normal validation).
Only the policy object is replaced; ``workflow.method`` stays "e3" with ``evidence_only``,
``current_state_v1`` and routing streaks, so executor prompts and state equal those of the
13 routers. No router model is constructed or called. Output files and their format are the
harness's own (public_trace.jsonl, private_eval.jsonl, summary.json).

  python scripts/toolsandbox_supplement/run_baseline.py sharded \
      --config configs/toolsandbox/v1_supplement/random.json --policy random --policy-seed 42 \
      --run-id full129-policyseed42 --workers 4
"""

from __future__ import annotations

import argparse
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
import json
import os
from pathlib import Path
import subprocess
import sys
import time

import yaml

import common
from baseline_policies import build_policy
from routerlab.cli import _load_environment
from routerlab.database.clients import ChatClient
from routerlab.toolsandbox.cli import _preflight, _read
from routerlab.toolsandbox.config import config_digest, load_config
from routerlab.toolsandbox.maps import maps_provider
from routerlab.toolsandbox.official import load_named_scenarios
from routerlab.toolsandbox.runlog import RunStore
from routerlab.toolsandbox.workflow import run_episode_with_retry
from run_toolsandbox_remaining105 import EVAL, TRACE, encode, read_json, read_rows, source_digest, write_once
from run_toolsandbox_sharded import merge


def policy_metadata(kind: str, seed: int | None) -> dict:
    return {
        "policy": kind,
        "policy_seed": seed,
        "router_model_called": False,
        "note": ("Policy object replaced after load_config; workflow.method stays e3 with "
                 "evidence_only/current_state_v1/routing_streaks. router_model in the config is "
                 "never instantiated."),
    }


def run(args) -> int:
    _load_environment()
    config = load_config(args.config)
    if config["workflow"]["method"] != "e3" or config["workflow"]["state_contract"] != "current_state_v1":
        raise ValueError("Baseline runs must keep the frozen E3/current_state_v1 workflow")
    report = _preflight(config)
    if not report["ok"]:
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return 1
    policy = build_policy(args.policy, args.policy_seed)
    manifest = _read(config["dataset"]["manifest"])
    scenarios = load_named_scenarios(config["dataset"]["seed"])
    store = RunStore(Path(config["output_dir"]) / config["run_name"] / args.run_id, resume=args.resume)
    meta = {**policy_metadata(args.policy, args.policy_seed), "config_hash": config_digest(config)}
    write_once(store.path / "run_metadata.json", encode(meta))
    clients = {alias: ChatClient(settings, config["requests"]) for alias, settings in config["models"].items()}
    episodes = manifest["episodes"][:args.limit] if args.limit else manifest["episodes"]
    map_events = []
    # As in toolsandbox.cli.run_command; v1 configs use the "upstream" backend, for which this is a no-op.
    with maps_provider(config["services"]["maps_backend"], map_events):
        for index, spec in enumerate(episodes, 1):
            if spec["task_id"] in store.completed:
                continue
            print(f"[{index}/{len(episodes)}] {spec['task_id']}", flush=True)
            map_events.clear()
            public, private = run_episode_with_retry(spec, scenarios, config, clients, policy)
            if map_events:
                public["maps_requests"] = map_events.copy()
            public["policy_override"] = {"policy": args.policy, "policy_seed": args.policy_seed}
            store.write(public, private)
    print(json.dumps(store.summarize(), indent=2))
    return 0


def prepare(config_path: Path, run_id: str, workers: int, kind: str, seed: int | None):
    config = load_config(config_path)
    original = yaml.safe_load(config_path.read_text(encoding="utf-8"))
    manifest = read_json(Path(config["dataset"]["manifest"]))
    episodes = manifest["episodes"]
    ids = [episode["task_id"] for episode in episodes]
    if len(ids) != len(set(ids)) or not 1 <= workers <= len(ids):
        raise ValueError("Expected unique task IDs and at least one task per worker")
    target = Path(config["output_dir"]).resolve() / config["run_name"] / run_id
    batch = target / "shards"
    digest = source_digest()
    write_once(batch / "batch.json", encode({
        "harness_digest": digest, "original_config": original, "dataset": config["dataset"],
        "task_ids": ids, "workers": workers, **policy_metadata(kind, seed),
    }))
    jobs = []
    for index in range(workers):
        folder = batch / f"{index + 1:02}"
        shard = episodes[index::workers]
        shard_manifest, shard_config, shard_output = folder / "manifest.json", folder / "config.json", folder / "output"
        write_once(shard_manifest, encode({**manifest, "episodes": shard}))
        write_once(shard_config, encode({
            **original, "dataset": {**original["dataset"], "manifest": str(shard_manifest)},
            "output_dir": str(shard_output),
        }))
        jobs.append((folder, shard_config, shard_output / config["run_name"] / "shard",
                     {episode["task_id"] for episode in shard}))
    return target, ids, jobs, digest


TRANSIENT = ("getaddrinfo", "timed out", "HTTP Error 429", "HTTP Error 502", "HTTP Error 503",
             "HTTP Error 504", "Connection reset", "status=429", "status=502", "status=503", "status=504")


def execute(job: tuple, kind: str, seed: int | None) -> None:
    """Same restart rule as the frozen sharded runner: resume on transient network/provider errors."""
    folder, config, output, ids = job
    log = folder / "worker.log"
    cmd = [sys.executable, str(Path(__file__).resolve()), "run", "--config", str(config),
           "--run-id", "shard", "--policy", kind]
    if seed is not None:
        cmd += ["--policy-seed", str(seed)]
    for attempt in range(3):
        pub, prv = (read_rows(output / name) for name in (TRACE, EVAL))
        if set(pub) != set(prv) or not set(prv) <= ids:
            raise ValueError(f"Inconsistent checkpoint in {output}; retained for inspection")
        if set(prv) == ids and (output / "summary.json").exists():
            return
        with log.open("ab") as handle:
            offset = handle.tell()
            result = subprocess.run(
                cmd + (["--resume"] if output.exists() else []), cwd=common.ROOT,
                stdout=handle, stderr=subprocess.STDOUT, check=False,
                env={**os.environ, "PYTHONUTF8": "1", "POLARS_MAX_THREADS": "2",
                     "OPENBLAS_NUM_THREADS": "1", "OMP_NUM_THREADS": "1",
                     "PYTHONPATH": os.pathsep.join([str(common.ROOT / "src"), os.environ.get("PYTHONPATH", "")])},
            )
        if result.returncode == 0:
            assert set(read_rows(output / TRACE)) == set(read_rows(output / EVAL)) == ids
            return
        with log.open("rb") as handle:
            handle.seek(offset)
            tail = handle.read().decode("utf-8", errors="replace")[-4000:]
        with (folder / "restarts.log").open("a", encoding="utf-8") as handle:
            handle.write(json.dumps({"attempt": attempt + 1, "returncode": result.returncode,
                                     "time": time.strftime("%Y-%m-%dT%H:%M:%S"),
                                     "tail": tail[-800:]}, ensure_ascii=False) + "\n")
        if attempt == 2 or not any(text in tail for text in TRANSIENT):
            raise RuntimeError(f"{folder.name} exited with code {result.returncode}; see {log}")
        time.sleep(30 * (attempt + 1))


def sharded(args) -> int:
    target, ids, jobs, digest = prepare(args.config.resolve(), args.run_id, args.workers,
                                        args.policy, args.policy_seed)
    if args.prepare_only:
        return 0
    errors = []
    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        pending = set()
        for index, job in enumerate(jobs):
            pending.add(pool.submit(lambda j=job, i=index: (time.sleep(i * 6), execute(j, args.policy, args.policy_seed))))
        while pending:
            done, pending = wait(pending, timeout=60, return_when=FIRST_COMPLETED)
            for task in done:
                if error := task.exception():
                    errors.append(error)
                    print(error, flush=True)
            completed = sum(len(read_rows(job[2] / EVAL)) for job in jobs)
            print(f"Completed {completed}/{len(ids)} tasks", flush=True)
    if errors:
        return 1
    if source_digest() != digest:
        raise RuntimeError("Harness source changed during this run")
    merge(target, ids, jobs)
    write_once(target / "run_metadata.json", encode(policy_metadata(args.policy, args.policy_seed)))
    subprocess.run([sys.executable, "-m", "routerlab.cli", "toolsandbox", "summarize", "--run-dir", str(target)],
                   cwd=common.ROOT, check=True,
                   env={**os.environ, "PYTHONPATH": str(common.ROOT / "src")})
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    for name in ("run", "sharded"):
        p = sub.add_parser(name)
        p.add_argument("--config", type=Path, required=True)
        p.add_argument("--policy", choices=("random", "fixed"), required=True)
        p.add_argument("--policy-seed", type=int)
        p.add_argument("--run-id", required=True)
    sub.choices["run"].add_argument("--resume", action="store_true")
    sub.choices["run"].add_argument("--limit", type=int)
    sub.choices["sharded"].add_argument("--workers", type=int, default=4)
    sub.choices["sharded"].add_argument("--prepare-only", action="store_true")
    args = parser.parse_args(argv)
    return run(args) if args.command == "run" else sharded(args)


if __name__ == "__main__":
    sys.exit(main())
