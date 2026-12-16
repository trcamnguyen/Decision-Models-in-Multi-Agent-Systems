"""Separate commands for whole-system ToolSandbox baselines."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import random
import re
from collections import defaultdict
from pathlib import Path

from . import UPSTREAM_REVISION
from .maps import maps_provider
from .native_bridge import EpisodeLimit, NativeEpisode, as_json, make_clients, read_config
from .official import RAPID_API_TOOLS, installed_revision, load_named_scenarios
from .runlog import RunStore


def _read(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def _write(path: Path, value) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("x", encoding="utf-8") as handle:
        json.dump(value, handle, ensure_ascii=False, indent=2, default=str)
        handle.write("\n")


def _manifest(path: Path) -> dict:
    manifest = _read(path)
    ids = [row["task_id"] for row in manifest["episodes"]]
    if not ids or len(ids) != len(set(ids)):
        raise ValueError(f"Manifest must contain distinct scenarios: {path}")
    return manifest


def _ids(path: Path) -> set[str]:
    return {row["task_id"] for row in _manifest(path)["episodes"]}


def _reject_overlap(left, right, purpose: str) -> None:
    if overlap := sorted(set(left).intersection(right)):
        raise ValueError(f"{purpose}: overlapping scenario IDs {overlap[:6]}")
    if shared := sorted({_family(name) for name in left}.intersection(_family(name) for name in right)):
        raise ValueError(f"{purpose}: overlapping scenario families {shared[:6]}")


def _prepare(config: dict, manifest: Path, limit: int | None, *, offline: bool = False):
    actual = installed_revision()
    if actual != UPSTREAM_REVISION:
        raise ValueError(f"ToolSandbox revision {actual or 'unknown'}; expected {UPSTREAM_REVISION}")
    specs = _manifest(manifest)["episodes"][:limit]
    scenarios = load_named_scenarios(config["seed"])
    if missing := [row["task_id"] for row in specs if row["task_id"] not in scenarios]:
        raise ValueError(f"Unknown ToolSandbox scenarios: {missing[:6]}")
    if not offline:
        if any(RAPID_API_TOOLS.intersection(row.get("required_tools", ())) for row in specs) and not os.getenv("RAPID_API_KEY"):
            raise ValueError("RAPID_API_KEY is required for the selected scenarios")
        for name, settings in config["models"].items():
            if not os.getenv(settings["api_key_env"]):
                raise ValueError(f"{name}: missing {settings['api_key_env']}")
    return scenarios, specs


def _load_handbook(path: Path):
    from skillorchestra.core.handbook import SkillHandbook

    handbook = SkillHandbook.load(path)
    if not handbook.skills or not handbook.learning_stats.get("toolsandbox_fit_ids"):
        raise ValueError("Supply a non-empty ToolSandbox handbook produced by the learn command")
    return handbook


def _revision_setup(config: dict, system: str) -> None:
    if system == "magentic-one":
        from . import native_magentic  # noqa: F401
    else:
        from .native_skills import load_upstream

        load_upstream(config)


def preflight(args) -> int:
    config = read_config(args.config)
    _revision_setup(config, args.system)
    scenarios, specs = _prepare(config, args.manifest or config["manifest"], args.limit, offline=args.offline)
    for spec in specs:
        participant = NativeEpisode(spec["task_id"], scenarios, config, {})
        if not participant.environment.validate_registry()["ok"]:
            raise ValueError(f"Tool registry contains an unknown tool for {spec['task_id']}")
    print(as_json({"ok": True, "system": args.system, "episodes": len(specs), "revision": UPSTREAM_REVISION}))
    return 0


def _snapshot(config: dict, args, manifest: Path) -> dict:
    return json.loads(as_json({
        "system": args.system, "config": config, "manifest_path": str(manifest.resolve()),
        "manifest_sha256": hashlib.sha256(manifest.read_bytes()).hexdigest(),
        "handbook_sha256": hashlib.sha256(args.handbook.read_bytes()).hexdigest() if args.handbook else None,
        "unguided": args.unguided,
    }))


def run(args) -> int:
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]*", args.run_id):
        raise ValueError("--run-id must be a directory name made of letters, digits, dots, dashes or underscores")
    config = read_config(args.config)
    manifest = args.manifest or config["manifest"]
    _revision_setup(config, args.system)
    if args.system == "magentic-one" and (args.handbook or args.unguided):
        raise ValueError("Handbook options are for SkillOrchestra")
    if args.system == "skillorchestra" and bool(args.handbook) == args.unguided:
        raise ValueError("SkillOrchestra requires --handbook or explicit --unguided for a smoke test")
    scenarios, specs = _prepare(config, manifest, args.limit)
    handbook = _load_handbook(args.handbook) if args.handbook else None
    if handbook:
        stats = handbook.learning_stats
        seen = stats["toolsandbox_fit_ids"] + stats.get("toolsandbox_selection_ids", [])
        _reject_overlap(_ids(manifest), seen, "Evaluation and handbook development")
    clients = make_clients(config)
    path = Path(config["output_dir"]) / args.system / args.run_id
    snapshot = _snapshot(config, args, manifest)
    metadata = path / "run_config.json"
    if args.resume and metadata.exists() and _read(metadata) != snapshot:
        raise ValueError("Run configuration, manifest or handbook differs from the existing run")
    if args.resume and path.exists() and not metadata.exists():
        raise ValueError("Existing run has no configuration snapshot")
    store = RunStore(path, resume=args.resume)
    if not metadata.exists():
        _write(metadata, snapshot)
    map_events = []
    with maps_provider(config.get("services", {}).get("maps_backend", "upstream"), map_events):
        for index, spec in enumerate(specs, 1):
            task_id = spec["task_id"]
            if task_id in store.completed:
                continue
            print(f"[{index}/{len(specs)}] {task_id}", flush=True)
            episode = NativeEpisode(task_id, scenarios, config, clients)
            error = None
            map_events.clear()
            try:
                if args.system == "magentic-one":
                    from .native_magentic import run as run_system

                    termination = run_system(episode)
                else:
                    from .native_skills import run as run_system

                    termination = run_system(episode, handbook)
            except EpisodeLimit as exc:
                termination, error = str(exc), exc
            public, private = episode.result(args.system, termination, error=error)
            if map_events:
                public["maps_requests"] = map_events.copy()
            store.write(public, private)
    print(json.dumps(store.summarize(), indent=2))
    return 0


def skill_collect(args) -> int:
    from .native_skills import collect, load_upstream

    config = read_config(args.config)
    _reject_overlap(_ids(args.train), _ids(args.test or config["manifest"]), "Training and evaluation manifests")
    if args.output.exists():
        raise FileExistsError(args.output)
    load_upstream(config)
    scenarios, specs = _prepare(config, args.train, args.limit)
    clients = make_clients(config)
    rows = collect(lambda task_id: NativeEpisode(task_id, scenarios, config, clients),
                   [row["task_id"] for row in specs], config["models"]["worker"]["checkpoint"])
    if not rows:
        raise ValueError("No usable development trajectories collected")
    _write(args.output, rows)
    return 0


def skill_learn(args) -> int:
    from .native_skills import learn, load_upstream

    config = read_config(args.config)
    rows = _read(args.traces)
    _reject_overlap([row["query_id"] for row in rows], _ids(args.test or config["manifest"]), "Trace and evaluation manifests")
    if args.output.exists():
        raise FileExistsError(args.output)
    load_upstream(config)
    learn(config, rows, args.output, refinement_rounds=args.refinement_rounds)
    return 0


def skill_select(args) -> int:
    from .native_skills import load_upstream, select

    config = read_config(args.config)
    load_upstream(config)
    handbook = _load_handbook(args.handbook)
    validation_ids = _ids(args.validation)
    _reject_overlap(validation_ids, _ids(args.test or config["manifest"]), "Validation and evaluation manifests")
    _reject_overlap(validation_ids, handbook.learning_stats["toolsandbox_fit_ids"], "Validation and learning data")
    report = args.output.with_suffix(".selection.json")
    if args.output.exists() or report.exists() or args.output == report:
        raise FileExistsError(args.output)
    scenarios, specs = _prepare(config, args.validation, args.limit)
    clients = make_clients(config)
    scores = select(config, handbook, lambda task_id: NativeEpisode(task_id, scenarios, config, clients),
                    [row["task_id"] for row in specs], args.output)
    _write(report, scores)
    print(json.dumps(scores, indent=2))
    return 0


def _family(task_id: str) -> str:
    # Keep known wording, user-turn and tool-augmentation variants together.
    value = task_id.split("__", 1)[0]
    return re.sub(
        r"(?:_(?:alt\d*|multiple_user_turn|single_user_turn|implicit|canonicalize|"
        r"insufficient_information|low_battery_mode|wifi_off|ambiguous|"
        r"no_remove_contact|no_search_contacts|twice))+$", "", value,
    )


def split(args) -> int:
    source = _manifest(args.manifest)
    groups = defaultdict(list)
    for row in source["episodes"]:
        groups[_family(row["task_id"])].append(row)
    families = sorted(groups)
    random.Random(args.seed).shuffle(families)
    if args.train_families + args.validation_families >= len(families):
        raise ValueError("The split must leave at least one test scenario family")
    a, b = args.train_families, args.train_families + args.validation_families
    folds = {"train": families[:a], "validation": families[a:b], "test": families[b:]}
    if any((args.output / f"{name}.json").exists() for name in folds):
        raise FileExistsError(args.output)
    for name, selected in folds.items():
        assigned = set(selected)
        episodes = [row for row in source["episodes"] if _family(row["task_id"]) in assigned]
        _write(args.output / f"{name}.json", {**source, "split_seed": args.seed, "episodes": episodes})
        print(f"{name}: {len(episodes)} tasks ({len(assigned)} families)")
    return 0


def _positive(value: str) -> int:
    result = int(value)
    if result <= 0:
        raise argparse.ArgumentTypeError("expected a positive integer")
    return result


def _nonnegative(value: str) -> int:
    result = int(value)
    if result < 0:
        raise argparse.ArgumentTypeError("expected a nonnegative integer")
    return result


def add_parser(commands) -> None:
    root = commands.add_parser("native", help="Whole-system Magentic-One and SkillOrchestra baselines")
    sub = root.add_subparsers(dest="native_command", required=True)
    for name, handler in (("preflight", preflight), ("run", run)):
        command = sub.add_parser(name)
        command.add_argument("--config", type=Path, required=True)
        command.add_argument("--system", choices=("magentic-one", "skillorchestra"), required=True)
        command.add_argument("--manifest", type=Path)
        command.add_argument("--limit", type=_positive)
        command.set_defaults(handler=handler)
        if name == "preflight":
            command.add_argument("--offline", action="store_true")
        else:
            command.add_argument("--run-id", required=True)
            command.add_argument("--resume", action="store_true")
            command.add_argument("--handbook", type=Path)
            command.add_argument("--unguided", action="store_true")
    for name, handler, data in (("collect", skill_collect, "train"), ("learn", skill_learn, "traces"),
                                ("select", skill_select, "validation")):
        command = sub.add_parser(name)
        command.add_argument("--config", type=Path, required=True)
        command.add_argument(f"--{data}", type=Path, required=True)
        command.add_argument("--test", type=Path)
        command.add_argument("--output", type=Path, required=True)
        command.set_defaults(handler=handler)
        if name != "learn":
            command.add_argument("--limit", type=_positive)
        else:
            command.add_argument("--refinement-rounds", type=_nonnegative, default=3)
        if name == "select":
            command.add_argument("--handbook", type=Path, required=True)
    command = sub.add_parser("split")
    command.add_argument("--manifest", type=Path, required=True)
    command.add_argument("--output", type=Path, required=True)
    command.add_argument("--seed", type=int, default=42)
    command.add_argument("--train-families", type=_positive, default=12)
    command.add_argument("--validation-families", type=_positive, default=6)
    command.set_defaults(handler=split)
