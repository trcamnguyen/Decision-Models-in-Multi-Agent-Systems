"""Dev-only capability information for the card variants t1-devstats, t1-devcat and t1-devknn.

Every label used here goes through `_dev_label`, which refuses a task outside the dev split. Test tasks are only
ever queries: their prompt is embedded, assigned to the nearest dev cluster and compared with dev prompts.
Settings: configs/capability_cards.yaml (frozen with tag capcards-frozen).

  python capability.py --build     embeddings + k-means -> results/capability/ (committed with the freeze)
  python capability.py --check     leak checks on all 377 tasks
"""
from __future__ import annotations

import argparse
import json
from functools import lru_cache

import numpy as np
import yaml

import data

CONFIG = data.PROJECT / "configs/capability_cards.yaml"
OUT = data.RESULTS / "capability"


@lru_cache(maxsize=None)
def config() -> dict:
    c = yaml.safe_load(CONFIG.read_text(encoding="utf-8"))
    if c["label_split"] != "dev" or c["pool_version"] != data.frozen_pool()["pool_version"]:
        raise SystemExit("capability_cards.yaml: labels must come from dev, on the frozen pool")
    return c


def dev_ids() -> tuple[str, ...]:
    return data.split_ids()["dev"]


def _dev_label(task_id: str, worker: str) -> int:
    row = data.matrix()[task_id]
    if row["split"] != "dev":
        raise RuntimeError(f"label leak: {task_id} is not a dev task")
    return row["pass"][worker]


# ------------------------------------------------------------------ embeddings and clusters (cached)
def all_ids() -> tuple[str, ...]:
    return data.split_ids()["dev"] + data.split_ids()["test"]


def _clean(task_id: str) -> str:
    """Same text as H1 (learnability_probe/probe.py: texts)."""
    return data.task_prompts()[task_id].strip().strip('"').strip()


def _embedding_key() -> str:
    c = config()
    return data.sha256_text(json.dumps([c["embedding_model"], c["embedding_revision"], all_ids(), [_clean(t) for t in all_ids()]]))


def fit_kmeans(dev_vectors: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    from sklearn.cluster import KMeans
    m = config()["category_method"]
    km = KMeans(n_clusters=m["n_clusters"], n_init=m["n_init"], random_state=m["seed"]).fit(dev_vectors.astype(np.float64))
    return km.cluster_centers_, km.labels_


def build() -> None:
    import os
    os.environ.setdefault("HF_HUB_OFFLINE", "1")
    from huggingface_hub import snapshot_download
    from sentence_transformers import SentenceTransformer
    c = config()
    path = snapshot_download(c["embedding_model"], revision=c["embedding_revision"], local_files_only=True)
    vectors = SentenceTransformer(path, device="cpu").encode(
        [_clean(t) for t in all_ids()], normalize_embeddings=True, batch_size=32).astype(np.float32)
    OUT.mkdir(parents=True, exist_ok=True)
    np.savez_compressed(OUT / "embeddings.npz", key=_embedding_key(), task_ids=np.array(all_ids()), embed=vectors)
    centers, labels = fit_kmeans(vectors[:len(dev_ids())])
    np.savez_compressed(OUT / "kmeans.npz", key=_embedding_key(), centers=centers, dev_labels=labels)


def _load(name: str):
    path = OUT / name
    if not path.exists():
        raise SystemExit(f"{path} missing: run capability.py --build")
    z = np.load(path)
    if str(z["key"]) != _embedding_key():
        raise SystemExit(f"{path} does not match the config/prompts: rebuild before the freeze only")
    return z


@lru_cache(maxsize=None)
def embeddings() -> dict[str, np.ndarray]:
    z = _load("embeddings.npz")
    return dict(zip(z["task_ids"].tolist(), z["embed"].astype(np.float64)))


# ------------------------------------------------------------------ the three kinds of capability information
@lru_cache(maxsize=None)
def dev_stats() -> dict[str, tuple[int, int]]:
    """worker -> (dev tasks solved, dev tasks)."""
    return {w: (sum(_dev_label(t, w) for t in dev_ids()), len(dev_ids())) for w in data.pool()}


@lru_cache(maxsize=None)
def _centers() -> np.ndarray:
    return _load("kmeans.npz")["centers"]


@lru_cache(maxsize=None)
def category_of(task_id: str) -> str:
    """Nearest dev cluster (Euclidean, as in k-means)."""
    return f"type {int(((_centers() - embeddings()[task_id]) ** 2).sum(1).argmin()) + 1}"


@lru_cache(maxsize=None)
def category_table() -> dict[tuple[str, str], tuple[int, int]]:
    """(category, worker) -> (solved, n), dev tasks only."""
    members: dict[str, list[str]] = {}
    for t in dev_ids():
        members.setdefault(category_of(t), []).append(t)
    return {(c, w): (sum(_dev_label(t, w) for t in ts), len(ts)) for c, ts in members.items() for w in data.pool()}


def dev_categories():
    return category_of, category_table()


@lru_cache(maxsize=None)
def dev_neighbors(task_id: str, k: int) -> tuple[str, ...]:
    """k most similar dev tasks by cosine, most similar first; a dev task never retrieves itself."""
    cand = [t for t in dev_ids() if t != task_id]
    sim = np.array([embeddings()[t] @ embeddings()[task_id] for t in cand])
    return tuple(cand[i] for i in np.argsort(-sim, kind="stable")[:k])


def solved_by(dev_task: str) -> tuple[str, ...]:
    return tuple(w for w in data.pool() if _dev_label(dev_task, w))


# ------------------------------------------------------------------ card text (templates from the config)
def short_prompt(task_id: str) -> str:
    """First description line, never an assert, at most knn_prompt_max_chars characters."""
    line = next(l.strip() for l in _clean(task_id).splitlines() if l.strip() and not l.strip().startswith("assert"))
    limit = config()["knn_prompt_max_chars"]
    return line if len(line) <= limit else line[:limit - 3].rsplit(" ", 1)[0] + "..."


def card_suffix(variant: str, task_id: str, worker: str) -> str:
    tpl = config()["templates"]
    if variant == "t1-devstats":
        solved, total = dev_stats()[worker]
        return tpl["devstats"].format(solved=solved, total=total)
    if variant == "t1-devcat":
        cat = category_of(task_id)
        solved, total = category_table()[cat, worker]
        return tpl["devcat"].format(category=cat, solved=solved, total=total)
    return ""


def neighbors_block(task_id: str, order: tuple[str, ...]) -> str:
    tpl, lines = config()["templates"], []
    for t in dev_neighbors(task_id, config()["knn_k"]):
        ok = solved_by(t)
        lines.append(tpl["devknn_line"].format(prompt=short_prompt(t),
                                               workers=", ".join(w for w in order if w in ok) or tpl["devknn_none"]))
    return "\n".join([tpl["devknn_header"], *lines])


# ------------------------------------------------------------------ self-check
def check_no_leak() -> dict:
    """Asserts that no test task enters a statistic, a cluster fit or a neighbour list."""
    dev, test = set(dev_ids()), set(data.split_ids()["test"])
    assert not dev & test and len(dev) == 100
    assert all(total == len(dev) for _, total in dev_stats().values())
    table = category_table()
    assert all(sum(n for (_, x), (_, n) in table.items() if x == w) == len(dev) for w in data.pool())
    assert all(sum(s for (_, x), (s, _) in table.items() if x == w) == dev_stats()[w][0] for w in data.pool())
    assert len(_load("kmeans.npz")["dev_labels"]) == len(dev)
    for t in all_ids():
        nb = dev_neighbors(t, config()["knn_k"])
        assert len(set(nb)) == config()["knn_k"] and set(nb) <= dev and t not in nb
        assert (category_of(t), data.pool()[0]) in table
    try:
        _dev_label(next(iter(test)), data.pool()[0])
    except RuntimeError:
        pass
    else:
        raise AssertionError("test labels are readable")
    return {"dev": len(dev), "test": len(test), "ok": True}


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--build", action="store_true")
    ap.add_argument("--check", action="store_true")
    args = ap.parse_args()
    if args.build:
        build()
    if args.check:
        print(check_no_leak())
        print("dev_stats", dev_stats())
        for (c, w), v in sorted(category_table().items()):
            print(c, w, v)
