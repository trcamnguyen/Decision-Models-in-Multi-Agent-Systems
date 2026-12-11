"""Shared, read-only inputs of the orchestrator evaluation.

Everything here comes from the frozen pool-selection artifacts (pool_v1). Nothing is
recomputed or rerun: the outcome of a routing decision is a lookup in matrix.csv (eps = 0).
"""
from __future__ import annotations

import csv
import hashlib
import json
import sys
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

import yaml

HERE = Path(__file__).resolve().parent
PROJECT = HERE.parents[1]                       # laya_td_mbpp_pilot/
POOL_DIR = PROJECT / "experiments/pool_selection"
DATASET = PROJECT / "data/private/mbpp_plus.jsonl"
CARDS = PROJECT / "docs/pool_selection/agent_cards.yaml"
WORKER_CONFIG = PROJECT / "configs/pool_workers.yaml"
ORCH_CONFIG = PROJECT / "configs/orchestrators.yaml"
PRICING = PROJECT / "configs/pricing.yaml"
RESULTS = HERE / "results"
LOGS = HERE / "logs"
FIXTURES = HERE / "fixtures"

SEED = 2026
N_BOOT = 10_000
SPLITS = ("dev", "test")
ALL_WORKERS = ("W_A", "W_B", "W_C", "W_D", "W_E", "W_F")

sys.path.insert(0, str(POOL_DIR))
import render_cards  # noqa: E402  (frozen t1 template, reused as is)


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


@lru_cache(maxsize=None)
def frozen_pool() -> dict:
    data = yaml.safe_load((POOL_DIR / "pool_frozen.yaml").read_text(encoding="utf-8"))
    if data["pool_version"] != "pool_v1":
        raise SystemExit(f"unexpected pool version {data['pool_version']}")
    return data


def pool() -> tuple[str, ...]:
    """Worker ids in the fixed option order (W_A, W_D, W_E, W_F)."""
    return tuple(frozen_pool()["workers"])


@lru_cache(maxsize=None)
def split_ids() -> dict[str, tuple[str, ...]]:
    split = json.loads((POOL_DIR / "split.json").read_text(encoding="utf-8"))
    return {name: tuple(split[name]) for name in SPLITS}


@lru_cache(maxsize=None)
def matrix() -> dict[str, dict]:
    """task_id -> {"split": .., "pass": {worker: 0/1 (Plus)}}."""
    with (POOL_DIR / "matrix.csv").open(encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    out = {r["task_id"]: {"split": r["split"], "pass": {w: int(r[f"{w}_pass_plus"]) for w in ALL_WORKERS},
                          "m8_matrix": {w: float(r[f"{w}_cost"]) for w in ALL_WORKERS}} for r in rows}
    for name, ids in split_ids().items():
        if sorted(t for t, r in out.items() if r["split"] == name) != sorted(ids):
            raise SystemExit(f"matrix.csv {name} rows do not match split.json")
    return out


@lru_cache(maxsize=None)
def worker_specs() -> dict[str, dict]:
    config = yaml.safe_load(WORKER_CONFIG.read_text(encoding="utf-8"))
    backbones = config["backbones"]
    return {w["id"]: {**w, **backbones[w["model"]]} for w in config["workers"]}


@lru_cache(maxsize=None)
def worker_tokens() -> dict[str, dict[str, tuple[int, int]]]:
    """worker -> task_id -> (prompt_tokens, completion_tokens), from the original raw logs.

    cost_log.json only has aggregate GPU time, so per-task tokens are read from
    main/raw/W_*.jsonl (approved deviation, see CHANGELOG). Checked against matrix.csv M8.
    """
    specs, mat = worker_specs(), matrix()
    out: dict[str, dict[str, tuple[int, int]]] = {}
    for w in ALL_WORKERS:
        rows = [json.loads(l) for l in (POOL_DIR / f"main/raw/{w}.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()]
        out[w] = {r["task_id"]: (int(r["prompt_tokens"]), int(r["completion_tokens"])) for r in rows}
        for t, (i, o) in out[w].items():
            if t in mat and abs(round(specs[w]["size_b"] * (i + o), 4) - mat[t]["m8_matrix"][w]) > 1e-6:
                raise SystemExit(f"{w} {t}: raw tokens disagree with matrix.csv M8")
    return out


@lru_cache(maxsize=None)
def task_prompts() -> dict[str, str]:
    """task_id -> MBPP+ prompt exactly as it was inserted into the worker prompt ({task_prompt})."""
    raw = DATASET.read_bytes()
    expected = json.loads((POOL_DIR / "split.json").read_text(encoding="utf-8"))["dataset_sha256"]
    if hashlib.sha256(raw).hexdigest() != expected:
        raise SystemExit("mbpp_plus.jsonl hash differs from split.json")
    return {r["task_id"]: r["prompt"] for r in map(json.loads, raw.decode("utf-8").splitlines()) if r}


@lru_cache(maxsize=None)
def cards() -> dict[str, str]:
    """worker id -> t1 card description (frozen template, no hand-written text)."""
    data = render_cards.load(CARDS)
    if data["template_version"] != render_cards.TEMPLATE_VERSION:
        raise SystemExit("agent card template version mismatch")
    rendered = render_cards.render([c for c in data["cards"] if c["id"] in pool()])
    return {c["id"]: c["description"] for c in rendered}


@dataclass(frozen=True)
class Task:
    task_id: str
    split: str
    prompt: str


def tasks(split: str) -> list[Task]:
    prompts = task_prompts()
    return [Task(t, split, prompts[t]) for t in split_ids()[split]]
