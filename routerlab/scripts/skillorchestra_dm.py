"""Paired SkillOrchestra-DM benchmark. Offline preflight unless --execute is supplied."""
from __future__ import annotations

import argparse
from hashlib import sha256
import json
from pathlib import Path
import re
import time

from routerlab.toolsandbox import native_cli, native_skills, skill_dm
from routerlab.toolsandbox.native_bridge import NativeEpisode, EpisodeLimit, read_config, make_clients
from routerlab.toolsandbox.runlog import RunStore

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "runs/toolsandbox/native-systems/paired-s42"
SETTINGS = ROOT / "configs/toolsandbox/skill_dm.json"
NATIVE = ROOT / "configs/toolsandbox/native_systems.yaml"


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def setup(data):
    settings = json.loads(SETTINGS.read_bytes())
    config = read_config(NATIVE)
    native_skills.load_upstream(config)
    path = data/"selected_handbook.json"
    if digest(path) != settings["handbook_sha256"]:
        raise ValueError("Unexpected handbook hash")
    handbook = native_cli._load_handbook(path)
    if issues := handbook.validate():
        raise ValueError(issues)
    stats = handbook.learning_stats
    folds = {k: native_cli._ids(data/"manifests"/(k+".json")) for k in ("train", "validation", "test")}
    if (set(stats["toolsandbox_fit_ids"]) != folds["train"]
            or set(stats["toolsandbox_selection_ids"]) != folds["validation"]
            or [len(s) for s in folds.values()] != [43, 13, 73]
            or set.union(*folds.values()) != native_cli._ids(config["manifest"])):
        raise ValueError("Handbook development IDs or split inventory mismatch")
    native_cli._reject_overlap(folds["train"], folds["validation"], "fit vs validation")
    native_cli._reject_overlap(folds["test"], folds["train"] | folds["validation"], "test vs development")
    return settings, config, handbook.as_prompt()


def arms(names):
    if len(names) != len(set(names)):
        raise ValueError("Duplicate router")
    return [(name, variant) for name in names
            for variant in ((skill_dm.BASE,) if name == "control" else (skill_dm.BASE, skill_dm.PROGRESS))]


def profile_config(config, profile):
    models = {k: config["models"][k] for k in ("worker", "user")}
    if profile["kind"] == "chat":
        models["orchestrator"] = dict(config["models"]["orchestrator"],
                                      checkpoint=profile["checkpoint"], extra_body=profile.get("extra_body", {}))
    return dict(config, models=models)


def schedule(specs, pairs):
    for i, spec in enumerate(specs):
        shift = i % len(pairs)
        for arm in pairs[shift:] + pairs[:shift]:
            yield spec["task_id"], arm


def execute(args, settings, config, text, scenarios, specs, manifest, pairs):
    from threading import Lock
    from types import SimpleNamespace
    from run_toolsandbox_maps_then_parser import install_stable_maps, pilot

    if not args.run_id or not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9._-]*", args.run_id):
        raise ValueError("Supply --run-id with a safe directory name")
    out = ROOT/"runs/toolsandbox/skill-dm"/args.run_id
    snapshot = dict(settings=settings, split=args.split, manifest_sha256=digest(manifest),
                    task_ids=[r["task_id"] for r in specs], arms=[list(x) for x in pairs],
                    seed=config["seed"], maps=pilot.MAPS_NEW,
                    prompt_sha256=sha256(text.encode()).hexdigest(),
                    source_sha256={Path(p).name: digest(Path(p)) for p in (
                        NATIVE, __file__, skill_dm.__file__, native_skills.__file__,
                        Path(native_skills.__file__).with_name("native_bridge.py"))})
    metadata = out/"run_config.json"
    if args.resume:
        if not metadata.exists() or json.loads(metadata.read_bytes()) != snapshot:
            raise ValueError("Cannot resume a missing or changed run")
    else:
        out.mkdir(parents=True, exist_ok=False)
        native_cli._write(metadata, snapshot)
    stores = {arm: RunStore(out/arm[0]/arm[1], resume=args.resume) for arm in pairs}
    for store in stores.values():
        public_ids = ([json.loads(line)["task_id"] for line in store.public.read_text(
            encoding="utf8").splitlines()] if store.public.exists() else [])
        if len(public_ids) != len(store.completed) or set(public_ids) != store.completed:
            raise ValueError(f"Partial or duplicate trace in {store.path}")
    install_stable_maps(Lock(), SimpleNamespace(value=0))
    for uid, arm in schedule(specs, pairs):
        store = stores[arm]
        if uid in store.completed:
            continue
        name, variant = arm
        print(uid, name, variant, flush=True)
        profile = settings["routers"][name]
        cfg = profile_config(config, profile)
        clients = make_clients(cfg)
        model_calls = []
        for role in ("worker", "user"):
            clients[role] = skill_dm.WorkerLog(clients[role], cfg["models"][role]["checkpoint"],
                                               role, model_calls)
        router = skill_dm.choose_with(profile, clients.get("orchestrator"))
        episode = NativeEpisode(uid, scenarios, cfg, clients)
        pilot._api.clear()
        error = None
        try:
            termination = skill_dm.run(episode, text, variant, router, profile["checkpoint"])
        except EpisodeLimit as exc:
            termination, error = str(exc), exc
        except Exception as exc:
            # Mark infrastructure failure separately. Never record it as a scored pass/fail.
            native_cli._write(store.path/f"failure-{time.time_ns()}.json", {
                "task_id": uid, "error_type": type(exc).__name__, "usage": episode.usage,
                "coordination": episode.coordination, "dispatches": episode.dispatches,
                "model_calls": model_calls})
            raise
        elapsed = time.monotonic() - episode.started
        public, private = episode.result(variant, termination, error=error)
        public.update(router=name, checkpoint=profile["checkpoint"], split=args.split,
                      model_calls=model_calls,
                      maps_requests=list(pilot._api), elapsed_including_admission=elapsed,
                      handbook_sha256=settings["handbook_sha256"])
        store.write(public, private)
    for arm, store in stores.items():
        print(arm, store.summarize())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--split", choices=("validation", "test"), default="validation")
    parser.add_argument("--routers", nargs="+", default=["jev", "nemotron"],
                        choices=tuple(json.loads(SETTINGS.read_bytes())["routers"]))
    parser.add_argument("--data", type=Path, default=DATA)
    parser.add_argument("--limit", type=native_cli._positive)
    parser.add_argument("--execute", action="store_true", help="Enable paid requests and live tools")
    parser.add_argument("--run-id")
    parser.add_argument("--resume", action="store_true")
    args = parser.parse_args()
    settings, config, text = setup(args.data)
    pairs = arms(args.routers)
    manifest = args.data/"manifests"/(args.split+".json")
    if args.execute:
        from dotenv import load_dotenv
        load_dotenv(ROOT/".env")
        load_dotenv(ROOT.parent/".env")
    scenarios, specs = native_cli._prepare(config, manifest, args.limit, offline=not args.execute)
    for spec in specs:
        ep = NativeEpisode(spec["task_id"], scenarios, config, {})
        if not ep.environment.validate_registry()["ok"] or not skill_dm.options(ep.roles, True):
            raise ValueError(f"Incompatible scenario {ep.task_id}")
    print(json.dumps(dict(offline=not args.execute, split=args.split, tasks=len(specs), arms=pairs,
                          episodes=len(specs)*len(pairs), handbook_chars=len(text))))
    if args.execute:
        execute(args, settings, config, text, scenarios, specs, manifest, pairs)


if __name__ == "__main__":
    main()
