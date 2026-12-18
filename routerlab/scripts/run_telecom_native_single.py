"""Run only the pinned Pilot24 with the upstream half-duplex LLMAgent.

Use tau2's existing .venv Python with TAU2_ROOT set to its checkout.
The default is offline preflight. --run resumes only missing or unscored
infrastructure failures, preserving each failed attempt separately.
"""
from __future__ import annotations

import argparse
from concurrent.futures import ProcessPoolExecutor, wait, FIRST_COMPLETED
from multiprocessing import get_context
from datetime import datetime, timezone
import hashlib
import os
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
os.environ.setdefault("LOGURU_LEVEL", "CRITICAL")
os.environ.setdefault("LITELLM_LOCAL_MODEL_COST_MAP", "True")
from dotenv import load_dotenv
from routerlab.telecom.cli import _json, _write, _protocol, _refresh
from routerlab.telecom.config import load, manifest, credential_errors
from routerlab.telecom.native import NativeRuntime, _tokens, _total_cost
from routerlab.telecom.state import reported_cost

OUT = ROOT / "runs/telecom/native_single/modal-together-pilot24-native-single-s42"
CONTROL = ROOT / "runs/telecom/single/modal-together-pilot24-single-s42"
runtime = None


class StockRuntime(NativeRuntime):
    def __init__(self, config, selected):
        super().__init__(config, selected, OUT)
        # The shared loader pins tasks and caller context. Only the upstream
        # registry entry is instantiated, never the RouterLab agent factory.
        self.config = self.config.model_copy(update={"agent": "llm_agent"})
        self.config.validate()

    def build(self, episode_id):
        from tau2.agent.llm_agent import LLMAgent
        obj = super().build(episode_id)
        if type(obj.agent) is not LLMAgent or obj.validate_communication:
            raise RuntimeError("Expected native LLMAgent and unchanged communication mode")
        return obj


def initialize(settings, selected, init_lock=None):
    global runtime
    if init_lock is None:
        runtime = StockRuntime(settings, selected)
    else:
        # Serialize the temporary memory peak while hashing the language packs.
        with init_lock:
            runtime = StockRuntime(settings, selected)


def run_one(row):
    public, private = runtime.run_episode(row)
    if private["evaluation_available"]:
        messages = private["native_simulation"]["messages"]
        # The preset inserts a greeting without an inference request.
        turns = [m for m in messages if m["role"] == "assistant" and
                 (m.get("usage") or m.get("raw_data"))]
        public.update(
            worker_calls=len(turns),
            worker_tokens=_tokens([m.get("usage") or {} for m in turns]),
            native_agent_cost=_total_cost([reported_cost(m) for m in turns]),
            assistant_tool_calls=sum(len(m.get("tool_calls") or []) for m in turns),
            native_mixed_turns=sum(bool(m.get("tool_calls") and (m.get("content") or "").strip())
                                   for m in turns),
        )
    return {"public": public, "private": private}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run", action="store_true")
    parser.add_argument("--jobs", type=int, choices=range(1, 9), default=4)
    args = parser.parse_args()
    for path in [ROOT / ".env", ROOT.parent / ".env"]:
        load_dotenv(path, override=False)
    settings = load(ROOT / "configs/telecom/modal_single.yaml")
    selected = manifest(settings)
    reference = _json(CONTROL / "protocol.json")
    if (settings != reference["settings"] or selected != reference["manifest"]
            or len(selected["episodes"]) != 24 or selected["seed"] != 42):
        raise RuntimeError("Enhanced control or Pilot24 configuration changed")
    if errors := credential_errors(settings):
        raise RuntimeError(str(errors))
    settings["method"] = "native_single"
    settings["output_dir"] = str(OUT.parent)
    settings["worker"].pop("mixed_response")
    initialize(settings, selected)
    info = runtime.inspect()
    protocol = _protocol(settings, selected, info["runtime"])
    protocol.update(agent="llm_agent", launcher_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest())
    print("Verified native LLMAgent, matched Pilot24, tools:", len(info["assistant_tools"]),
          "caller tools:", info["caller_tool_count"], flush=True)
    if not args.run:
        return
    checkpoint = OUT / "protocol.json"
    if checkpoint.exists():
        if _json(checkpoint) != protocol:
            raise RuntimeError("Refusing to mix different protocols")
    else:
        OUT.mkdir(parents=True, exist_ok=False)
        _write(checkpoint, protocol)
    pending = []
    for row in selected["episodes"]:
        path = OUT / "episodes" / row["episode_id"] / "result.json"
        if path.exists():
            previous = _json(path)["private"]
            if previous["evaluation_available"]:
                continue
            if previous.get("error", {}).get("kind") != "infrastructure_error":
                raise RuntimeError("Unscored non-infrastructure outcome")
            path.rename(path.with_name(f"attempt-{path.stat().st_mtime_ns}.json"))
        pending.append(row)
    print("Start UTC", datetime.now(timezone.utc).isoformat(), "pending", len(pending), flush=True)
    ctx = get_context("spawn")
    with ProcessPoolExecutor(max_workers=args.jobs, initializer=initialize,
                             mp_context=ctx, initargs=(settings, selected, ctx.Lock())) as pool:
        jobs = {}
        while pending or jobs:
            while pending and len(jobs) < args.jobs:
                row = pending.pop(0)
                jobs[pool.submit(run_one, row)] = row["episode_id"]
            job = next(iter(wait(jobs, return_when=FIRST_COMPLETED).done))
            eid = jobs.pop(job)
            result = job.result()
            _write(OUT / "episodes" / eid / "result.json", result)
            p, r = result["public"], result["private"]
            if not r["evaluation_available"]:
                pending.clear()
            print(eid, r["official_reward"], p["termination_reason"], p["worker_calls"],
                  p.get("error", {}), flush=True)
    _refresh(OUT, selected)
    metrics = _json(OUT / "metrics.json")
    print("End UTC", datetime.now(timezone.utc).isoformat(), "passed", metrics["passed"],
          "evaluated", metrics["official_evaluated"])
    return 0 if metrics["official_evaluated"] == 24 else 1


if __name__ == "__main__":
    sys.exit(main())
