"""Telecom experiment entry point; no simulator import before preflight."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
from collections import Counter
from concurrent.futures import FIRST_COMPLETED, ProcessPoolExecutor, wait
from multiprocessing import get_context
from pathlib import Path

from .config import credential_errors, load, manifest, manifest_digest
from .native import NativeRuntime


def _json(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def _write(path, value, *, lines=False):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(path.suffix + ".tmp")
    content = ("".join(json.dumps(v, ensure_ascii=False) + "\n" for v in value)
               if lines else json.dumps(value, ensure_ascii=False, indent=2) + "\n")
    temp.write_text(content, encoding="utf-8")
    temp.replace(path)


def _print(obj):
    print(json.dumps(obj, ensure_ascii=True, indent=2))


def _inputs(args):
    config = load(args.config, args.manifest)
    selected = manifest(config)
    if getattr(args, "limit", None) is not None:
        if not 1 <= args.limit <= len(selected["episodes"]):
            raise ValueError("--limit out of range")
        selected = {**selected, "episodes": selected["episodes"][:args.limit]}
    return config, selected


def _judge_errors(info):
    counts = info["reward_basis_counts"]
    if any("communicate" in k.lower() or "nl_assertion" in k.lower() for k in counts):
        if not os.getenv("OPENAI_API_KEY"):
            return ["Missing OPENAI_API_KEY for official pinned semantic evaluator"]
    return []


def preflight(args):
    try:
        config, selected = _inputs(args)
        errors = credential_errors(config)
        info = None
        try:
            runtime = NativeRuntime(config, selected, config["output_dir"])
            info = runtime.inspect()
            errors.extend(_judge_errors(info))
            if getattr(args, "reuse_pilot", None):
                reuse = _pilot_import(args.reuse_pilot, config, selected, runtime)
                info["reusable"] = len(reuse["checkpoints"])
                info["remaining"] = len(selected["episodes"]) - info["reusable"]
        except Exception as exc:
            errors.append(f"{type(exc).__name__}: {exc}" if isinstance(exc, (RuntimeError, ImportError, FileNotFoundError, ValueError)) else type(exc).__name__)
        _print({"ok": not errors, "episodes": len(selected["episodes"]), "errors": errors, "native": info})
        return 0 if not errors else 2
    except (ValueError, KeyError, OSError) as exc:
        _print({"ok": False, "errors": [str(exc)]})
        return 2


def _code_digest(paths):
    code = hashlib.sha256()
    for path in paths:
        code.update(path.name.encode())
        code.update(path.read_bytes())
    return code.hexdigest()


def _protocol(config, selected, native):
    directory = Path(__file__).parent
    paths = sorted([*directory.glob("*.py"), directory.parent / "decision_models.py", directory.parent / "config.py"])
    return {"schema": "telecom-run-v1", "code_sha256": _code_digest(paths),
            "settings": config, "manifest": selected, "native": native}


# One explicit migration from the frozen pilot. Ordinary resume still requires
# the complete protocol including the current code hash to match exactly.
PILOT_CODE = "557c2be87d5fded5a5ae13f7112cbc0f1fca8f2694d94177f9f7f0eb548734d8"
PILOT_MANIFEST = "f0821108ee797bba2d220cc5d6d65ad285ea8b4ba70a23da9f21d7d8c1a7a701"
PILOT_AGENT = "288f9e1d3fedb60811da8a2e153ced2c3005a341aeefd716a6fefe5286ec062a"


def _pilot_import(source, config, selected, runtime):
    if selected.get("selection") != "main300" or len(selected["episodes"]) != 300:
        raise ValueError("Pilot reuse requires the complete Main300 manifest without --limit")
    source = Path(source).resolve()
    old = _json(source / "protocol.json")
    directory = Path(__file__).parent
    agent_code = _code_digest([directory / "agent.py", directory / "contracts.py", directory / "state.py",
                               directory.parent / "decision_models.py", directory.parent / "config.py"])
    if (old["schema"] != "telecom-run-v1" or old["code_sha256"] != PILOT_CODE or agent_code != PILOT_AGENT
            or manifest_digest(old["manifest"]) != PILOT_MANIFEST or old["native"] != runtime.installation):
        raise ValueError("Pilot code, manifest or native runtime is incompatible")
    previous = old["settings"]
    # Only the dataset path and output location may change.
    expected = {**config, "output_dir": previous["output_dir"],
                "dataset": {**config["dataset"], "manifest": previous["dataset"]["manifest"]}}
    if previous != expected:
        raise ValueError("Pilot settings differ from Main300, including method, models, seed or budget")
    targets = {r["episode_id"]: r["canonical_task_id"] for r in selected["episodes"]}
    checksums = {}
    for row in old["manifest"]["episodes"]:
        eid = row["episode_id"]
        data = (source / "episodes" / eid / "result.json").read_bytes()
        result = json.loads(data)
        public, private = result["public"], result["private"]
        if (targets.get(eid) != row["canonical_task_id"] or private["canonical_task_id"] != targets[eid]
                or public["episode_id"] != eid or private["episode_id"] != eid
                or public["method"] != config["method"] or private["evaluation_available"] is not True):
            raise ValueError(f"Missing official result or mismatched task for {eid}")
        sim = private["native_simulation"]
        reward = sim["reward_info"]["reward"]
        if (reward is None or private["official_reward"] != reward or private["passed"] is not (reward == 1.0)
                or public["termination_reason"] != sim["termination_reason"]):
            raise ValueError(f"Pilot score differs from native result for {eid}")
        runtime.check_pilot_context(eid, sim)
        checksums[eid] = hashlib.sha256(data).hexdigest()
    return {"source": str(source), "code_sha256": old["code_sha256"],
            "protocol_sha256": manifest_digest(old), "checkpoints": checksums}


def _copy_pilot(run_dir, reuse):
    for eid, checksum in reuse["checkpoints"].items():
        relative = Path("episodes") / eid / "result.json"
        target = run_dir / relative
        existing = target.exists()
        data = (target if existing else Path(reuse["source"]) / relative).read_bytes()
        if hashlib.sha256(data).hexdigest() != checksum:
            raise ValueError(f"Refusing changed pilot checkpoint for {eid}")
        if not existing:
            target.parent.mkdir(parents=True, exist_ok=True)
            tmp = target.with_suffix(".json.tmp")
            tmp.write_bytes(data)
            tmp.replace(target)


def metrics(rows, total):
    official = [r for r in rows if r["private"]["evaluation_available"]]
    protocol = [r for r in rows if r["private"].get("error", {}).get("kind") == "protocol_failure"]
    infra = [r for r in rows if r not in official and r not in protocol]
    valid = official + protocol
    passed = sum(r["private"]["passed"] is True for r in valid)
    observations = [r["public"] for r in rows]
    roles = [d.get("selected_role") for p in observations for d in p.get("dispatches", [])]
    switches = sum(sum(a != b for a, b in zip(sequence, sequence[1:]))
                   for p in observations
                   for sequence in [[d["selected_role"] for d in p.get("dispatches", [])
                                     if d.get("selected_role") not in (None, "STOP")]])
    return {"planned": total, "recorded": len(rows), "official_evaluated": len(official),
            "protocol_failures": len(protocol), "infrastructure_failures": len(infra),
            "passed": passed, "pass_rate": passed / len(valid) if valid else None,
            "official_pass_rate": (sum(r["private"]["passed"] is True for r in official) / len(official) if official else None),
            "mean_official_reward": (sum(r["private"]["official_reward"] for r in official) / len(official) if official else None),
            "worker_calls": sum(p.get("worker_calls", 0) for p in observations),
            "omitted_tool_text": sum(d.get("omitted_tool_text", False) for p in observations for d in p.get("dispatches", [])),
            "user_calls": sum(p.get("user_message_count", 0) for p in observations),
            "router_calls": sum(p.get("router_calls", 0) for p in observations),
            "role_dispatch_counts": dict(Counter(r for r in roles if r is not None)),
            "role_switches": switches,
            "termination_counts": dict(Counter(p.get("termination_reason", "unknown") for p in observations)),
            "assistant_tool_calls": sum(p.get("assistant_tool_calls", 0) for p in observations),
            "user_tool_calls": sum(p.get("user_tool_calls", 0) for p in observations),
            "wall_time_seconds": sum(p.get("wall_time_seconds", 0) for p in observations),
            "reported_costs": {k: {"sum": (sum(p[k] for p in observations if p.get(k) is not None)
                                            if any(p.get(k) is not None for p in observations) else None),
                                    "episodes_with_value": sum(p.get(k) is not None for p in observations)}
                               for k in ("native_agent_cost", "native_user_cost", "router_cost")},
            "tokens": {k: {t: sum(p.get(k, {}).get(t, 0) for p in observations)
                           for t in ("input_tokens", "output_tokens")}
                       for k in ("worker_tokens", "router_tokens", "user_tokens")}}


def _collect(run_dir, selected):
    rows = []
    for ep in selected["episodes"]:
        path = run_dir / "episodes" / ep["episode_id"] / "result.json"
        if path.is_file():
            rows.append(_json(path))
    return rows


def _refresh(run_dir, selected):
    rows = _collect(run_dir, selected)
    _write(run_dir / "public_trace.jsonl", [r["public"] for r in rows], lines=True)
    _write(run_dir / "private_eval.jsonl", [r["private"] for r in rows], lines=True)
    result = metrics(rows, len(selected["episodes"]))
    _write(run_dir / "metrics.json", result)
    return result


def _init_worker(config, selected, run_dir):
    # tau2 registers factories globally. Each spawned process owns a runtime.
    global _worker_runtime
    _worker_runtime = NativeRuntime(config, selected, run_dir)


def _episode(row):
    return _worker_runtime.run_episode(row)


def _execute(runtime, config, selected, run_dir, pending, jobs):
    if not pending:
        return
    if jobs == 1:
        for row in pending:
            yield row, runtime.run_episode(row)
        return
    with ProcessPoolExecutor(max_workers=min(jobs, len(pending)), mp_context=get_context("spawn"),
                             initializer=_init_worker, initargs=(config, selected, run_dir)) as pool:
        queue = iter(pending)
        running = {}
        paused = False
        while True:
            while not paused and len(running) < jobs:
                row = next(queue, None)
                if row is None:
                    break
                running[pool.submit(_episode, row)] = row
            if not running:
                break
            done, _ = wait(running, return_when=FIRST_COMPLETED)
            for future in done:
                row = running.pop(future)
                result = future.result()
                if result[1]["passed"] is None:
                    paused = True
                yield row, result


def run(args):
    config, selected = _inputs(args)
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,100}", args.run_id):
        raise ValueError("Invalid run ID")
    errors = credential_errors(config)
    if errors:
        _print({"ok": False, "errors": errors})
        return 2
    run_dir = Path(config["output_dir"]) / args.run_id
    runtime = NativeRuntime(config, selected, run_dir)
    info = runtime.inspect()
    errors = _judge_errors(info)
    if errors:
        _print({"ok": False, "errors": errors})
        return 2
    protocol = _protocol(config, selected, info["runtime"])
    if getattr(args, "reuse_pilot", None):
        protocol["pilot_import"] = _pilot_import(args.reuse_pilot, config, selected, runtime)
    protocol_path = run_dir / "protocol.json"
    if run_dir.exists():
        if not args.resume or not protocol_path.is_file():
            raise ValueError("Run directory exists; use --resume with the identical protocol")
        if _json(protocol_path) != protocol:
            raise ValueError("Resume refused: frozen settings, selected IDs, code or runtime differ")
    else:
        if args.resume:
            raise ValueError("Cannot resume a nonexistent run")
        _write(protocol_path, protocol)
    if "pilot_import" in protocol:
        _copy_pilot(run_dir, protocol["pilot_import"])
    pending = []
    for row in selected["episodes"]:
        episode_id = row["episode_id"]
        result_path = run_dir / "episodes" / episode_id / "result.json"
        if result_path.exists():
            old = _json(result_path)["private"]
            if old["evaluation_available"] or old.get("error", {}).get("kind") == "protocol_failure":
                continue
            if not args.retry_infrastructure:
                print(f"{episode_id}: unresolved infrastructure failure; resume with --retry-infrastructure", flush=True)
                _refresh(run_dir, selected)
                return 2
        pending.append(row)
    print(f"Scheduled {len(pending)} of {len(selected['episodes'])} episodes", flush=True)
    for row, (public, private) in _execute(runtime, config, selected, run_dir, pending, getattr(args, "jobs", 1)):
        episode_id = row["episode_id"]
        result_path = run_dir / "episodes" / episode_id / "result.json"
        _write(result_path, {"public": public, "private": private})
        summary = _refresh(run_dir, selected)
        print(f"{episode_id}: {public['termination_reason']} | passed={private['passed']} | "
              f"{summary['recorded']}/{summary['planned']}", flush=True)
        if not private["evaluation_available"] and private.get("error", {}).get("kind") != "protocol_failure":
            print("Infrastructure/evaluator failure. Saving any in-flight results before stopping.", flush=True)
            if getattr(args, "jobs", 1) == 1:
                return 2
    summary = _refresh(run_dir, selected)
    _print(summary)
    if summary["infrastructure_failures"] or summary["recorded"] != summary["planned"]:
        return 2
    return 0


def compare(args):
    protocols = [_json(Path(p) / "protocol.json") for p in args.runs]
    ref = protocols[0]
    for p in protocols[1:]:
        if p["manifest"] != ref["manifest"] or p["code_sha256"] != ref["code_sha256"] or p["native"] != ref["native"]:
            raise ValueError("Runs have differing manifest, code or native release/runtime")
        if set(p.get("pilot_import", {}).get("checkpoints", {})) != set(ref.get("pilot_import", {}).get("checkpoints", {})):
            raise ValueError("Runs reuse different pilot episodes")
        if p["settings"].get("enforce_communication_protocol", True) != ref["settings"].get("enforce_communication_protocol", True):
            raise ValueError("Runs differ in enforce_communication_protocol")
        for k in ("worker", "user_simulator", "budget"):
            if p["settings"][k] != ref["settings"][k]:
                raise ValueError(f"Runs differ in {k}")
    runs = [_collect(Path(d), p["manifest"]) for d, p in zip(args.runs, protocols)]
    ids = [{r["public"]["episode_id"] for r in rows if r["private"]["passed"] is not None} for rows in runs]
    paired = set.intersection(*ids)
    out = {"paired_episodes": len(paired), "planned": len(ref["manifest"]["episodes"]),
           "runs": [{"run": str(d), "method": p["settings"]["method"],
                     "metrics": metrics(rows, len(ref["manifest"]["episodes"])),
                     "paired_pass_rate": (sum(r["private"]["passed"] is True for r in rows if r["public"]["episode_id"] in paired) / len(paired) if paired else None)}
                    for d, p, rows in zip(args.runs, protocols, runs)]}
    _print(out)
    if args.output:
        _write(args.output, out)
    return 0


def _guard(handler):
    def command(args):
        try:
            return handler(args)
        except (ValueError, RuntimeError, ImportError, OSError, KeyError) as exc:
            # Runtime errors from providers may contain response headers or
            # credentials, so keep exception text limited to local validation.
            message = str(exc) if isinstance(exc, (ValueError, ImportError, OSError, KeyError)) else type(exc).__name__
            _print({"ok": False, "errors": [message]})
            return 2
    return command


def _subcommands(parser):
    sub = parser.add_subparsers(dest="telecom_command", required=True)
    for name, handler in (("preflight", preflight), ("run", run)):
        p = sub.add_parser(name)
        p.add_argument("--config", required=True)
        p.add_argument("--manifest")
        p.add_argument("--limit", type=int)
        p.add_argument("--reuse-pilot", type=Path, help="Import all 24 verified checkpoints from this pilot run into Main300")
        if name == "run":
            p.add_argument("--run-id", required=True)
            p.add_argument("--resume", action="store_true")
            p.add_argument("--retry-infrastructure", action="store_true")
            p.add_argument("--jobs", type=int, choices=range(1, 9), default=1)
        p.set_defaults(handler=_guard(handler))
    p = sub.add_parser("compare")
    p.add_argument("--runs", nargs="+", required=True)
    p.add_argument("--output")
    p.set_defaults(handler=_guard(compare))


def add_parser(subparsers):
    _subcommands(subparsers.add_parser("telecom", help="native tau2-bench Telecom experiments"))


def main(argv=None):
    from dotenv import load_dotenv
    cwd = Path.cwd().resolve()
    for d in (cwd, *cwd.parents):
        load_dotenv(d / ".env", override=False)
        if (d / ".git").exists():
            break
    parser = argparse.ArgumentParser(description=__doc__)
    _subcommands(parser)
    args = parser.parse_args(argv)
    try:
        return args.handler(args)
    except (ValueError, RuntimeError, ImportError, OSError, KeyError) as exc:
        _print({"ok": False, "errors": [f"{type(exc).__name__}: {exc}"]})
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
