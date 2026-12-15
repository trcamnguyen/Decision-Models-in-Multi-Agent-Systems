from __future__ import annotations

import argparse
import hashlib
import importlib.metadata
import json
import os
import platform
from collections import Counter
from pathlib import Path

import yaml

from .dataset import census, select_pilot, validate_manifest
from .environment import AlfredEpisode, make_alfred
from .workflow import JevPolicy, run_episode


def load(path: str) -> dict:
    file = Path(path).resolve()
    config = yaml.safe_load(file.read_text(encoding="utf-8"))
    if config.get("policy") not in ("jev", "single"):
        raise ValueError("policy must be jev/single")
    config["dataset"]["manifest"] = str((file.parent / config["dataset"]["manifest"]).resolve())
    config["output_dir"] = str((file.parent / config["output_dir"]).resolve())
    return config


def data_root(config: dict) -> Path:
    root = os.getenv(config["dataset"].get("root_env", "ALFWORLD_DATA"))
    if not root:
        raise ValueError("ALFWORLD_DATA is unset")
    return Path(root).resolve()


def preflight(config: dict) -> tuple[list[str], dict | None]:
    errors = []
    manifest = None
    if os.name == "nt":
        errors.append("TextWorld does not support native Windows; use Linux/Colab or a running Linux Docker container")
    if tuple(map(int, platform.python_version_tuple()[:2])) >= (3, 13):
        errors.append("ALFWorld pilot requires Python 3.12 or earlier (TextWorld 3.13 compatibility issue)")
    budget = config["budget"]
    if (budget["max_environment_steps"] != 50 or budget["option_length"] != 5
            or budget["max_dispatches"] != 16 or budget["wall_time_seconds"] != 900):
        errors.append("Pilot E/K/R/time budget drift")
    try:
        root = data_root(config)
        manifest = json.loads(Path(config["dataset"]["manifest"]).read_text(encoding="utf-8"))
        validate_manifest(manifest, root)
        if len(manifest["episodes"]) != 40:
            errors.append("Expected exactly 40 validated games")
    except Exception as exc:
        errors.append(f"Data/manifest: {exc}")
    try:
        import alfworld  # noqa: F401
        import textworld  # noqa: F401
    except ImportError:
        errors.append("alfworld/textworld not installed")
    worker = config["worker"]
    endpoint_env = worker.get("endpoint_env")
    if not (os.getenv(endpoint_env) if endpoint_env else worker.get("base_url")):
        errors.append(f"Missing model endpoint {endpoint_env or 'base_url'}")
    api_key_env = worker.get("api_key_env")
    if not api_key_env or not os.getenv(api_key_env):
        errors.append(f"Missing model setting {api_key_env or 'api_key_env'}")
    if worker["checkpoint"] != "qwen/qwen3.5-9b":
        errors.append("Pilot backbone drift: expected qwen/qwen3.5-9b")
    if worker.get("thinking") is not False or worker.get("extra_body") != {"reasoning": {"enabled": False}}:
        errors.append("OpenRouter non-thinking switch missing or changed")
    if worker.get("temperature") != 0:
        errors.append("Pilot decoding drift: temperature must be zero")
    if config["policy"] == "jev":
        from ..config import DecisionModelConfig
        from ..decision_models import resolve_decision_model
        try:
            model = resolve_decision_model(DecisionModelConfig(**config["router_model"]))
            if model.adapter not in ("systemone_http", "openai_decisions"):
                errors.append("JEV requires a remote typed decision endpoint")
            if model.api_key_env and not os.getenv(model.api_key_env):
                errors.append(f"Missing router setting {model.api_key_env}")
        except Exception as exc:
            errors.append(f"Router: {exc}")
    return errors, manifest


def _write(path: Path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding="utf-8")


def _append(path: Path, value):
    with path.open("a", encoding="utf-8") as out:
        out.write(json.dumps(value, ensure_ascii=False) + "\n")


def _fingerprint(config, manifest):
    return hashlib.sha256(json.dumps({"config": config, "manifest": manifest},
                        sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def _run(config: dict, run_id: str, resume: bool, limit: int | None):
    errors, manifest = preflight(config)
    if errors:
        print(json.dumps({"ok": False, "errors": errors}, indent=2))
        return 2
    if not run_id or Path(run_id).name != run_id or run_id in (".", ".."):
        raise ValueError("run-id must be one safe directory component")
    from .workflow import role_prompt
    from .workflow import CONTRACT
    from .client import ChatClient
    source = {f.name: hashlib.sha256(f.read_bytes()).hexdigest() for f in Path(__file__).parent.glob("*.py")}
    def secret_free_hash(value):
        return hashlib.sha256(value.encode()).hexdigest()
    protocol = {"fingerprint": _fingerprint(config, manifest), "source": source,
                "role_prompts": {r: role_prompt(r) for r in ("single", "explorer", "operator", "subgoal_planner", "grounding_diagnostician")},
                "decision_contract": {"name": CONTRACT.name, "options": CONTRACT.options},
                "python": platform.python_version(),
                "packages": {p: importlib.metadata.version(p) for p in ("alfworld", "textworld")},
                "worker_endpoint_sha256": secret_free_hash(
                    os.getenv(config["worker"].get("endpoint_env", ""), config["worker"].get("base_url", ""))),
                "router_endpoint_sha256": secret_free_hash(config.get("router_model", {}).get("base_url", "https://openrouter.ai/api/alpha/decisions"))}
    directory = Path(config["output_dir"]) / run_id
    if resume:
        if json.loads((directory / "run.json").read_text(encoding="utf-8")) != protocol:
            raise ValueError("Resume protocol/config/manifest hash mismatch")
    else:
        directory.mkdir(parents=True, exist_ok=False)
        _write(directory / "run.json", protocol)
        _write(directory / "manifest.json", manifest)
        _write(directory / "config.json", config)
    public_path = directory / "episodes.jsonl"
    private_path = directory / "private_eval.jsonl"
    public = [json.loads(line) for line in public_path.read_text(encoding="utf-8").splitlines()] if public_path.exists() else []
    private = [json.loads(line) for line in private_path.read_text(encoding="utf-8").splitlines()] if private_path.exists() else []
    if len(public) != len(private) or [x["episode_id"] for x in public] != [x["episode_id"] for x in private]:
        raise ValueError("Cannot resume incomplete result logs")
    selected = manifest["episodes"][:limit] if limit else manifest["episodes"]
    expected_ids = [spec["episode_id"] for spec in selected]
    done_ids = [row["episode_id"] for row in public]
    if done_ids != expected_ids[:len(done_ids)]:
        raise ValueError("Cannot resume with a changed game order or limit")
    client = ChatClient(config["worker"], config["requests"])
    policy = JevPolicy(config) if config["policy"] == "jev" else None
    alfred = make_alfred(data_root(config), config["budget"]["max_environment_steps"])
    eligible = {str(Path(p).resolve()) for p in alfred.game_files}
    for spec in selected[len(done_ids):]:
        gamefile = (data_root(config) / spec["relative_gamefile"]).resolve()
        if str(gamefile) not in eligible:
            raise ValueError(f"Official collector rejected {spec['episode_id']}")
        epdir = directory / "episodes" / hashlib.sha256(spec["episode_id"].encode()).hexdigest()[:16]
        epdir.mkdir(parents=True, exist_ok=False)
        def log(kind, record):
            _append(epdir / f"{kind}.jsonl", record)
        try:
            with AlfredEpisode(alfred, gamefile) as episode:
                result = run_episode(config, spec, episode, client, policy, log)
        except Exception as exc:
            log("errors", {"error_type": type(exc).__name__, "message": str(exc)[:300]})
            result = {"episode_id": spec["episode_id"], "task_type": spec["task_type"],
                      "termination_reason": "environment_setup_error", "won": None,
                      "environment_steps": 0, "dispatches": 0, "model_calls": 0}
        evaluation_available = result["termination_reason"] not in (
            "environment_error", "environment_setup_error", "model_or_context_error")
        won = result.pop("won")
        private_result = {"episode_id": spec["episode_id"],
                          "won": won if evaluation_available else None,
                          "evaluation_available": evaluation_available}
        _append(public_path, result)
        _append(private_path, private_result)
        print(f"{len(done_ids)+1}/{len(selected)} {spec['task_type']} {result['termination_reason']} won={private_result['won']}", flush=True)
        done_ids.append(spec["episode_id"])
        if result["termination_reason"] in ("environment_setup_error", "environment_error", "model_or_context_error"):
            print("Pilot stopped after an infrastructure/model failure; investigate this episode before a fresh matched run.")
            return 2
    if len(done_ids) == len(selected):
        summary = {"episodes": len(private), "policy": config["policy"]}
        private = [json.loads(line) for line in private_path.read_text(encoding="utf-8").splitlines()]
        summary.update({"episodes": len(private), "won": sum(row["won"] is True for row in private),
                        "infrastructure_failures": sum(not row["evaluation_available"] for row in private),
                        "termination": dict(Counter(row["termination_reason"] for row in
                                                    [json.loads(line) for line in public_path.read_text(encoding="utf-8").splitlines()]))})
        _write(directory / "metrics.json", summary)
        print(json.dumps(summary, indent=2))
    return 0


def add_parser(subparsers):
    root = subparsers.add_parser("alfworld", help="ALFWorld TextWorld pilot")
    commands = root.add_subparsers(dest="alfworld_command", required=True)
    make = commands.add_parser("manifest", help="Select 40 real valid_seen games")
    make.add_argument("--data-root", required=True)
    make.add_argument("--output", required=True)
    make.add_argument("--seed", type=int, default=42)
    make.set_defaults(handler=lambda a: _manifest(a))
    check = commands.add_parser("preflight")
    check.add_argument("--config", required=True)
    check.set_defaults(handler=lambda a: _preflight(a))
    run = commands.add_parser("run")
    run.add_argument("--config", required=True)
    run.add_argument("--run-id", required=True)
    run.add_argument("--resume", action="store_true")
    run.add_argument("--limit", type=int)
    run.set_defaults(handler=lambda a: _run(load(a.config), a.run_id, a.resume, a.limit))
    compare = commands.add_parser("compare", help="Paired 40-game JEV/single report")
    compare.add_argument("--single", required=True)
    compare.add_argument("--jev", required=True)
    compare.add_argument("--output", required=True)
    compare.set_defaults(handler=lambda a: _compare(a))


def _manifest(args):
    selection = select_pilot(census(Path(args.data_root)), seed=args.seed)
    _write(Path(args.output), selection)
    print(json.dumps({"count": len(selection["episodes"]),
                      "by_type": dict(Counter(row["task_type"] for row in selection["episodes"]))}, indent=2))
    return 0


def _preflight(args):
    errors, manifest = preflight(load(args.config))
    print(json.dumps({"ok": not errors, "errors": errors,
                      "episodes": len(manifest["episodes"]) if manifest else None}, indent=2))
    return 0 if not errors else 2


def _compare(args):
    def read_run(path):
        root = Path(path)
        manifest = json.loads((root / "manifest.json").read_text(encoding="utf-8"))
        public = [json.loads(s) for s in (root / "episodes.jsonl").read_text(encoding="utf-8").splitlines()]
        private = [json.loads(s) for s in (root / "private_eval.jsonl").read_text(encoding="utf-8").splitlines()]
        if len(public) != len(private) or len(public) != 40:
            raise ValueError("Both runs must complete all 40 paired games")
        if [r["episode_id"] for r in private] != [r["episode_id"] for r in public]:
            raise ValueError("Public/private log mismatch")
        return manifest, public, private
    sm, sp, sv = read_run(args.single)
    jm, jp, jv = read_run(args.jev)
    for path, required in ((args.single, "single"), (args.jev, "jev")):
        if json.loads((Path(path) / "config.json").read_text(encoding="utf-8"))["policy"] != required:
            raise ValueError(f"Expected {required} run at {path}")
    if sm != jm or [r["episode_id"] for r in sv] != [r["episode_id"] for r in jv]:
        raise ValueError("Runs differ in manifest or game order")
    valid = [i for i, (a, b) in enumerate(zip(sv, jv))
             if a["evaluation_available"] and b["evaluation_available"]]
    paired = Counter((bool(sv[i]["won"]), bool(jv[i]["won"])) for i in valid)
    report = {"paired_games": len(valid), "infrastructure_excluded": 40 - len(valid),
              "single_wins": paired[(True, False)], "jev_wins": paired[(False, True)],
              "both_win": paired[(True, True)], "both_fail": paired[(False, False)],
              "single_success": sum(sv[i]["won"] is True for i in valid),
              "jev_success": sum(jv[i]["won"] is True for i in valid),
              "by_type": {t: {"n": sum(sp[i]["task_type"] == t for i in valid),
                               "single_won": sum(sp[i]["task_type"] == t and sv[i]["won"] is True for i in valid),
                               "jev_won": sum(sp[i]["task_type"] == t and jv[i]["won"] is True for i in valid)}
                          for t in sorted({r["task_type"] for r in sp})},
              "model_calls": {"single": sum(sp[i]["model_calls"] for i in valid),
                              "jev": sum(jp[i]["model_calls"] for i in valid)},
              "input_tokens": {"single": sum(sp[i].get("input_tokens", 0) for i in valid),
                               "jev": sum(jp[i].get("input_tokens", 0) for i in valid)},
              "output_tokens": {"single": sum(sp[i].get("output_tokens", 0) for i in valid),
                                "jev": sum(jp[i].get("output_tokens", 0) for i in valid)},
              "environment_steps": {"single": sum(sp[i]["environment_steps"] for i in valid),
                                    "jev": sum(jp[i]["environment_steps"] for i in valid)}}
    _write(Path(args.output), report)
    print(json.dumps(report, indent=2))
    return 0
