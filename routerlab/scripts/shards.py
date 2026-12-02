"""Split a task manifest into N shards and merge the shard runs back into one run.

Shards let several ``routerlab run`` processes work on disjoint tasks at the same
time. Every episode is still run exactly as in a single process; only the task
order across processes changes. The merged run directory has the same layout
as a normal run (config.json, manifest.json, public_trace.jsonl, private_eval.jsonl,
solutions.jsonl, episodes/, errors.json, metrics.json) plus shards.json.

    python scripts/shards.py split --manifest manifests/mbpp_plus_v7_dev100_s42.json --shards 3 --out-dir runs/_shards/dev100
    python scripts/shards.py merge --manifest manifests/mbpp_plus_v7_dev100_s42.json --out runs/<run_name>/dev100 runs/<run_name>/dev100-shard1of3 ...
"""

from __future__ import annotations

import argparse
import json
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from routerlab.cli import _load_existing_results, _read_jsonl, _without_null_fields  # noqa: E402
from routerlab.metrics import aggregate_metrics  # noqa: E402

LOGS = ("public_trace.jsonl", "private_eval.jsonl", "solutions.jsonl")


def _load_manifest(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def shard_manifests(manifest: dict, shards: int) -> list[dict]:
    """Round-robin split, so each shard gets a similar mix along the seed-42 order."""

    if shards < 1:
        raise ValueError("shards must be positive")
    ids = list(manifest["task_ids"])
    return [
        {
            "dataset": manifest.get("dataset", "mbpp+"),
            "dataset_hash": manifest["dataset_hash"],
            "split": manifest.get("split"),
            "locked": bool(manifest.get("locked", False)),
            "task_ids": ids[index::shards],
            "note": f"shard {index + 1}/{shards} (round-robin) of {manifest.get('_source', 'manifest')}",
        }
        for index in range(shards)
    ]


def split(args: argparse.Namespace) -> int:
    source = Path(args.manifest)
    manifest = _load_manifest(source)
    manifest["_source"] = source.name
    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    for index, shard in enumerate(shard_manifests(manifest, args.shards), start=1):
        path = out_dir / f"{source.stem}.shard{index}of{args.shards}.json"
        path.write_text(json.dumps(shard, indent=2) + "\n", encoding="utf-8")
        print(path)
    return 0


def merge(args: argparse.Namespace) -> int:
    manifest = _load_manifest(Path(args.manifest))
    order = list(manifest["task_ids"])
    shard_dirs = [Path(item) for item in args.shard_dirs]
    out = Path(args.out)
    if out.exists() and any(out.iterdir()):
        if not args.overwrite:
            raise SystemExit(f"{out} exists; pass --overwrite to rebuild the merged run")
        shutil.rmtree(out)
    out.mkdir(parents=True, exist_ok=True)

    configs = [json.loads((d / "config.json").read_text(encoding="utf-8")) for d in shard_dirs]

    def comparable(config: dict) -> dict:
        # Each shard records its own shard manifest path; everything else must match.
        value = json.loads(json.dumps(config))
        value.get("dataset", {}).pop("manifest", None)
        return _without_null_fields(value)

    base = comparable(configs[0])
    for directory, config in zip(shard_dirs, configs):
        if comparable(config) != base:
            raise SystemExit(f"config.json of {directory} differs from the first shard")
    merged_config = json.loads(json.dumps(configs[0]))
    merged_config.setdefault("dataset", {})["manifest"] = str(args.manifest)

    rows: dict[str, dict[str, dict]] = {name: {} for name in LOGS}
    results = {}
    errors: list[dict] = []
    source_of: dict[str, str] = {}
    for directory in shard_dirs:
        for result in _load_existing_results(directory):
            if result.task_id in results:
                raise SystemExit(f"task {result.task_id} appears in more than one shard")
            results[result.task_id] = result
            source_of[result.task_id] = directory.name
        for name in LOGS:
            for row in _read_jsonl(directory / name):
                rows[name][str(row["task_id"])] = row
        error_path = directory / "errors.json"
        if error_path.exists() and error_path.stat().st_size:
            errors.extend(json.loads(error_path.read_text(encoding="utf-8")))
        episodes = directory / "episodes"
        if episodes.is_dir():
            for episode in episodes.iterdir():
                shutil.copytree(episode, out / "episodes" / episode.name, dirs_exist_ok=True)

    unknown = sorted(set(results) - set(order))
    if unknown:
        raise SystemExit(f"shards contain tasks outside the manifest: {unknown[:5]}")
    missing = [task_id for task_id in order if task_id not in results]
    ordered = [results[task_id] for task_id in order if task_id in results]

    (out / "config.json").write_text(json.dumps(merged_config, indent=2, ensure_ascii=False), encoding="utf-8")
    (out / "manifest.json").write_text(
        json.dumps(
            {"dataset": "mbpp+", "dataset_hash": manifest["dataset_hash"], "task_ids": order},
            indent=2,
        ),
        encoding="utf-8",
    )
    for name in LOGS:
        with (out / name).open("w", encoding="utf-8") as handle:
            for task_id in order:
                if task_id in rows[name]:
                    handle.write(json.dumps(rows[name][task_id], ensure_ascii=False) + "\n")
    (out / "errors.json").write_text(json.dumps(errors, indent=2, ensure_ascii=False), encoding="utf-8")
    (out / "metrics.json").write_text(
        json.dumps(aggregate_metrics(ordered), indent=2, ensure_ascii=False), encoding="utf-8"
    )
    (out / "shards.json").write_text(
        json.dumps(
            {
                "manifest": str(args.manifest),
                "shards": [d.name for d in shard_dirs],
                "completed": len(ordered),
                "missing": missing,
                "task_source": source_of,
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    print(f"merged {len(ordered)}/{len(order)} tasks into {out}; missing {len(missing)}; errors {len(errors)}")
    return 0 if not missing and not errors else 2


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="command", required=True)
    s = sub.add_parser("split")
    s.add_argument("--manifest", required=True)
    s.add_argument("--shards", type=int, required=True)
    s.add_argument("--out-dir", required=True)
    s.set_defaults(handler=split)
    m = sub.add_parser("merge")
    m.add_argument("--manifest", required=True)
    m.add_argument("--out", required=True)
    m.add_argument("--overwrite", action="store_true")
    m.add_argument("shard_dirs", nargs="+")
    m.set_defaults(handler=merge)
    args = parser.parse_args(argv)
    return int(args.handler(args))


if __name__ == "__main__":
    raise SystemExit(main())
