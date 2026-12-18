"""Native Pilot24 on the three pinned SLM deployments, one backbone at a time."""
import argparse
import ast
from concurrent.futures import FIRST_COMPLETED, ProcessPoolExecutor, wait
from copy import deepcopy
from datetime import datetime, timezone
import hashlib
from multiprocessing import get_context
from pathlib import Path

import run_telecom_native_single as stock
from routerlab.telecom.cli import _json, _protocol, _refresh, _write
from routerlab.telecom.config import load, manifest, credential_errors, llm_args

ROOT = stock.ROOT
BASE = ROOT / "runs/telecom/native_single"
DEPLOY = ROOT / "deploy/modal_telecom_slm.py"
BACKBONES = ast.literal_eval(next(
    stmt.value for stmt in ast.parse(DEPLOY.read_text(encoding="utf-8")).body
    if isinstance(stmt, ast.Assign) and stmt.targets[0].id == "MODELS"))
from routerlab.telecom.endpoints import modal_endpoint
ENDPOINTS = {key: modal_endpoint(key)
             for key in ("qwen35-2b", "gemma4-e4b", "ministral3-8b")}


def output(key):
    return BASE / f"modal-together-pilot24-{key}-s42"


def settings_for(original, key):
    repo, revision, _ = BACKBONES[key]
    settings = deepcopy(original)
    settings["method"] = "native_single"
    settings["output_dir"] = str(BASE)
    worker = settings["worker"]
    worker.pop("mixed_response")
    if key == "ministral3-8b":
        worker.pop("extra_body", None)
    worker.update(checkpoint="openai/" + repo, revision=revision, api_base=ENDPOINTS[key])
    return settings


def select_worker(original, key):
    # Reuse only the pinned frame, user and task loader. Resolve the proxy
    # credential by name on the exact three allowlisted endpoints above.
    settings = settings_for(original, key)
    worker = settings["worker"].copy()
    base = worker.pop("api_base")
    if base != ENDPOINTS[key] or worker["api_key_env"] != "MODAL_PROXY_TOKEN":
        raise ValueError("Unexpected SLM deployment")
    args = llm_args(worker)
    args.update(api_base=base, api_key="os.environ/MODAL_PROXY_TOKEN")
    rt = stock.runtime
    rt.settings = settings
    rt.config = rt.config.model_copy(update={"llm_agent": worker["checkpoint"], "llm_args_agent": args})
    rt.config.validate()
    return settings


def execute(original, key, row):
    select_worker(original, key)
    result = stock.run_one(row)
    sim = result["private"].get("native_simulation") or {}
    msgs = sim.get("messages", [])
    providers = {m["raw_data"].get("provider") for m in msgs if m["role"] == "user" and m.get("raw_data")}
    models = {m["raw_data"].get("model") for m in msgs if m["role"] == "assistant" and m.get("raw_data")}
    result["public"]["models_verified"] = providers == {"Together"} and models == {BACKBONES[key][0]}
    return result


def run_model(pool, key, original, selected, args):
    settings = select_worker(original, key)
    info = stock.runtime.inspect()
    protocol = _protocol(settings, selected, info["runtime"])
    protocol.update(agent="llm_agent", backbone=key, tool_parser=BACKBONES[key][2],
                    launcher_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
                    stock_sha256=hashlib.sha256(Path(stock.__file__).read_bytes()).hexdigest())
    dest = output(key)
    checkpoint = dest / "protocol.json"
    if checkpoint.exists() and _json(checkpoint) != protocol:
        raise RuntimeError("Incompatible protocol at " + str(dest))
    if not args.run:
        print(key, "preflight", len(info["assistant_tools"]), info["caller_tool_count"], flush=True)
        return True
    if not checkpoint.exists():
        dest.mkdir(parents=True, exist_ok=False)
        _write(checkpoint, protocol)
    pending = []
    for row in selected["episodes"]:
        path = dest / "episodes" / row["episode_id"] / "result.json"
        if path.exists():
            r = _json(path)
            if r["private"]["evaluation_available"]:
                if not r["public"]["models_verified"]:
                    raise RuntimeError("Verify model identity before resuming " + str(path))
                continue
            if r["private"].get("error", {}).get("kind") != "infrastructure_error":
                raise RuntimeError("Unexpected unscored episode")
        pending.append(row)
    print(key, datetime.now(timezone.utc).isoformat(), "pending", len(pending), flush=True)
    jobs = {}
    while pending or jobs:
        while pending and len(jobs) < args.jobs:
            row = pending.pop(0)
            jobs[pool.submit(execute, original, key, row)] = row["episode_id"]
        job = next(iter(wait(jobs, return_when=FIRST_COMPLETED).done))
        eid = jobs.pop(job)
        record = job.result()
        path = dest / "episodes" / eid / "result.json"
        if path.exists():
            path.rename(path.with_name(f"attempt-{path.stat().st_mtime_ns}.json"))
        _write(path, record)
        p, r = record["public"], record["private"]
        if not r["evaluation_available"] or not p["models_verified"]:
            pending.clear()
        print(key, eid, r["official_reward"], p["termination_reason"], p["worker_calls"],
              "verified", p["models_verified"], p.get("error", {}), flush=True)
    summary = _refresh(dest, selected)
    print(key, datetime.now(timezone.utc).isoformat(), "pass", summary["passed"],
          "scored", summary["official_evaluated"], flush=True)
    return summary["official_evaluated"] == 24


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--models", nargs="+", choices=ENDPOINTS, default=list(ENDPOINTS))
    parser.add_argument("--jobs", type=int, choices=range(1, 9), default=5)
    parser.add_argument("--run", action="store_true")
    args = parser.parse_args()
    for path in (ROOT / ".env", ROOT.parent / ".env"):
        stock.load_dotenv(path, override=False)
    original = load(ROOT / "configs/telecom/modal_single.yaml")
    selected = manifest(original)
    ref = _json(stock.CONTROL / "protocol.json")
    if (original != ref["settings"] or selected != ref["manifest"]
            or len(selected["episodes"]) != 24 or selected["seed"] != 42):
        raise ValueError("Pilot24 control mismatch")
    if errors := credential_errors(original):
        raise ValueError(str(errors))
    # Keep the upstream 9B launcher and all controls byte-for-byte intact.
    stock.OUT = BASE
    stock.initialize(original, selected)
    ctx = get_context("spawn")
    lock = ctx.Lock()
    complete = []
    with ProcessPoolExecutor(max_workers=args.jobs, mp_context=ctx, initializer=stock.initialize,
                             initargs=(original, selected, lock)) as pool:
        for key in args.models:
            complete.append(run_model(pool, key, original, selected, args))
    return 0 if all(complete) else 1


if __name__ == "__main__":
    raise SystemExit(main())
