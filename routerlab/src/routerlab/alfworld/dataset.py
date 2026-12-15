from __future__ import annotations

import hashlib
import json
import random
from collections import defaultdict
from pathlib import Path

TASK_TYPES = (
    "pick_and_place_simple", "look_at_obj_in_light",
    "pick_clean_then_place_in_recep", "pick_heat_then_place_in_recep",
    "pick_cool_then_place_in_recep", "pick_two_obj_and_place",
)


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def census(data_root: Path, split: str = "valid_seen") -> list[dict]:
    root = data_root.resolve()
    split_dir = root / "json_2.1.1" / split
    if not split_dir.is_dir():
        raise FileNotFoundError(f"ALFWorld split absent: {split_dir}")
    rows = []
    for traj in sorted(split_dir.rglob("traj_data.json")):
        if "movable" in str(traj.parent) or "Sliced" in str(traj.parent):
            continue
        task_type = json.loads(traj.read_text(encoding="utf-8")).get("task_type")
        game = traj.with_name("game.tw-pddl")
        if task_type not in TASK_TYPES or not game.is_file():
            continue
        if json.loads(game.read_text(encoding="utf-8")).get("solvable") is not True:
            continue
        relative = game.relative_to(root).as_posix()
        rows.append({"episode_id": relative.removesuffix("/game.tw-pddl"),
                     "split": split, "task_type": task_type,
                     "relative_gamefile": relative, "sha256": sha256(game)})
    return rows


def select_pilot(rows: list[dict], count: int = 40, seed: int = 42) -> dict:
    if count < len(TASK_TYPES):
        raise ValueError("Pilot must cover all six task types")
    by_type = defaultdict(list)
    for row in rows:
        by_type[row["task_type"]].append(row)
    if any(not by_type[t] for t in TASK_TYPES):
        raise ValueError("Dataset does not contain all six task types")
    rng = random.Random(seed)
    for group in by_type.values():
        group.sort(key=lambda row: row["episode_id"])
        rng.shuffle(group)
    selected = []
    for _ in range(count):
        available = [t for t in TASK_TYPES if by_type[t]]
        if not available:
            raise ValueError(f"Only {len(selected)} eligible games, need {count}")
        task_type = min(available, key=lambda t: (sum(r["task_type"] == t for r in selected), TASK_TYPES.index(t)))
        selected.append(by_type[task_type].pop())
    return {"dataset": "alfworld", "split": "valid_seen", "seed": seed,
            "selection": "balanced-six-types-v1", "episodes": selected}


def validate_manifest(manifest: dict, data_root: Path) -> None:
    root = data_root.resolve()
    ids = set()
    if manifest.get("dataset") != "alfworld" or manifest.get("split") != "valid_seen":
        raise ValueError("Expected ALFWorld valid_seen manifest")
    for row in manifest["episodes"]:
        relative = Path(row["relative_gamefile"])
        game = (root / relative).resolve()
        if not game.is_relative_to(root) or not game.is_file():
            raise ValueError(f"Invalid gamefile: {relative}")
        if row["episode_id"] in ids or row["sha256"] != sha256(game):
            raise ValueError(f"Duplicate ID or game hash mismatch: {relative}")
        if relative.parts[:2] != ("json_2.1.1", "valid_seen"):
            raise ValueError("Unexpected split")
        ids.add(row["episode_id"])
