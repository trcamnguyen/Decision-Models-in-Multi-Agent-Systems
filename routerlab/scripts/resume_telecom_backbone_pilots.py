"""Finish unstarted Pilot24 tasks, preserve scored results and retain failed attempts.

Caller and agent outputs pass through unchanged. No retry after a native score.
An empty assistant response aborts upstream before evaluation. Preserve it as
unscored even when the separately logged second attempt receives a reward.
"""
import argparse
from concurrent.futures import ProcessPoolExecutor, as_completed
from datetime import datetime, timezone
from multiprocessing import get_context
from pathlib import Path

import run_telecom_backbone_pilots as suite
from run_telecom_backbone_pilots import stock, _json, _write, _refresh


class ObservedRuntime(stock.StockRuntime):
    """Keep the original, partial trajectory for offline error diagnosis."""
    last = None

    def build(self, episode_id):
        self.last = super().build(episode_id)
        return self.last


def init(original, selected, lock):
    with lock:
        stock.runtime = ObservedRuntime(original, selected)


def record_one(original, key, row, min_one=False):
    rt = stock.runtime
    try:
        if min_one:
            # Prevent an immediate EOS, without modifying the native agent,
            # its tool choices or any messages returned to the caller.
            suite.select_worker(original, key)
            rt.config.llm_args_agent["extra_body"]["min_tokens"] = 1
            record = stock.run_one(row)
            msgs = (record["private"].get("native_simulation") or {}).get("messages", [])
            record["public"]["models_verified"] = (
                {m["raw_data"].get("provider") for m in msgs if m["role"] == "user"
                 and m.get("raw_data")} == {"Together"}
                and {m["raw_data"].get("model") for m in msgs if m["role"] == "assistant"
                     and m.get("raw_data")} == {suite.BACKBONES[key][0]})
        else:
            record = suite.execute(original, key, row)
        if not record["private"]["evaluation_available"] and rt.last is not None:
            record["private"]["partial_messages"] = [
                m.model_dump(mode="json") for m in rt.last.trajectory
            ]
        return record
    finally:
        rt.last = None


def pending(key, selected, attempt, base=None):
    todo = []
    for row in selected["episodes"]:
        dest = (base or suite.output(key)) / "episodes" / row["episode_id"]
        path = dest / "result.json"
        if not path.exists():
            if attempt == 1:
                todo.append(row)
            continue
        record = _json(path)
        if record["private"]["evaluation_available"]:
            if not record["public"]["models_verified"]:
                raise ValueError("Model mismatch in " + str(path))
            continue
        if record["private"].get("error", {}).get("kind") != "infrastructure_error":
            continue
        if attempt == 2 + len(list(dest.glob("attempt-*.json"))):
            todo.append(row)
    return todo


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--models", nargs="+", required=True, choices=suite.ENDPOINTS)
    parser.add_argument("--jobs", type=int, choices=range(1, 7), default=5)
    parser.add_argument("--gemma-min-one", action="store_true",
                        help="Separate complete Gemma cohort with vLLM min_tokens=1")
    args = parser.parse_args()
    if args.gemma_min_one and args.models != ["gemma4-e4b"]:
        parser.error("min_tokens is only for the separate Gemma cohort")
    def target(key):
        return (suite.BASE / "modal-together-pilot24-gemma4-e4b-min1-s42"
                if args.gemma_min_one else suite.output(key))
    for path in (suite.ROOT / ".env", suite.ROOT.parent / ".env"):
        stock.load_dotenv(path, override=False)
    original = stock.load(suite.ROOT / "configs/telecom/modal_single.yaml")
    selected = stock.manifest(original)
    ref = _json(stock.CONTROL / "protocol.json")
    if original != ref["settings"] or selected != ref["manifest"] or len(selected["episodes"]) != 24:
        raise ValueError("Pilot control differs")
    if errors := stock.credential_errors(original):
        raise ValueError(str(errors))
    stock.OUT = suite.BASE
    stock.initialize(original, selected)
    for key in args.models:
        protocol = _json(suite.output(key) / "protocol.json")
        current = suite._protocol(suite.select_worker(original, key), selected, stock.runtime.inspect()["runtime"])
        current.update(agent="llm_agent", backbone=key, tool_parser=suite.BACKBONES[key][2],
                       launcher_sha256=suite.hashlib.sha256(Path(suite.__file__).read_bytes()).hexdigest(),
                       stock_sha256=suite.hashlib.sha256(Path(stock.__file__).read_bytes()).hexdigest())
        if protocol != current:
            raise ValueError("Resume protocol mismatch for " + key)
        if args.gemma_min_one:
            current["settings"]["worker"]["extra_body"]["min_tokens"] = 1
            current["variant"] = "gemma4-e4b-min1"
            current["variant_sha256"] = suite.hashlib.sha256(Path(__file__).read_bytes()).hexdigest()
            checkpoint = target(key) / "protocol.json"
            if not checkpoint.exists():
                target(key).mkdir(parents=True, exist_ok=False)
                _write(checkpoint, current)
            elif _json(checkpoint) != current:
                raise ValueError("Variant protocol mismatch")
    ctx = get_context("spawn")
    lock = ctx.Lock()
    success = True
    with ProcessPoolExecutor(max_workers=args.jobs, mp_context=ctx, initializer=init,
                             initargs=(original, selected, lock)) as pool:
        for key in args.models:
            base = target(key)
            for attempt in (1, 2):
                todo = pending(key, selected, attempt, base)
                print(key, datetime.now(timezone.utc).isoformat(), "attempt", attempt,
                      "pending", len(todo), flush=True)
                jobs = {pool.submit(record_one, original, key, row, args.gemma_min_one): row["episode_id"] for row in todo}
                for job in as_completed(jobs):
                    eid = jobs[job]
                    record = job.result()
                    path = base / "episodes" / eid / "result.json"
                    if path.exists():
                        if _json(path)["private"]["evaluation_available"]:
                            raise ValueError("Refusing to replace a score")
                        path.rename(path.with_name(f"attempt-{path.stat().st_mtime_ns}.json"))
                    _write(path, record)
                    p, r = record["public"], record["private"]
                    print(key, eid, r["official_reward"], p["termination_reason"],
                          p["worker_calls"], p.get("error", {}).get("type"), flush=True)
                    if r["evaluation_available"] and not p["models_verified"]:
                        raise ValueError("Unexpected model identity")
            summary = _refresh(base, selected)
            success &= summary["official_evaluated"] == 24
            print(key, "passed", summary["passed"], "scored", summary["official_evaluated"], flush=True)
    return 0 if success else 1


if __name__ == "__main__":
    raise SystemExit(main())
