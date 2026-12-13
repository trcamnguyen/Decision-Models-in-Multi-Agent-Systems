"""Capability cards C1-C3: C0 inputs unchanged, dev labels only, every input within the Laya budget."""
import json
import sys
from pathlib import Path

import pytest

EVAL = Path(__file__).resolve().parents[1] / "experiments/orchestrator_eval"
sys.path.insert(0, str(EVAL))
np = pytest.importorskip("numpy")
import capability  # noqa: E402
import capability_rules  # noqa: E402
import cards  # noqa: E402
import data  # noqa: E402
import router_input  # noqa: E402
import run  # noqa: E402

if not data.DATASET.exists():
    pytest.skip("private MBPP+ file not available", allow_module_level=True)
TASKS = {t.task_id: t for s in data.SPLITS for t in data.tasks(s)}


def build(variant, task_id):
    k = router_input.balanced_rotations(TASKS[task_id].split)[task_id]
    return router_input.build(TASKS[task_id], "state", router_input.rotation(k), card_variant=variant, option_description="id")


@pytest.mark.parametrize("router", [f"A{i}" for i in range(1, 9)])
def test_c0_hash_matches_stage5_log(router):
    eps = [json.loads(l) for l in (data.LOGS / f"test/{router}.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()]
    assert len(eps) == 277
    group = run.session_groups("stage5")[0]
    for e in eps:
        t = TASKS[e["task_id"]]
        inp = run.build_input(group, t, group.rotations(t.task_id)[0], "state")
        assert inp.input_hash == e["steps"][0]["input_hash"], t.task_id


def test_no_test_label_is_used():
    assert capability.check_no_leak()["ok"]


def test_flipping_every_test_label_changes_no_input(monkeypatch):
    before = {(v, t): build(v, t).input_hash for v in cards.CAPABILITY_VARIANTS for t in TASKS}
    choices = {(r, t): capability_rules.choose(r, t) for r in capability_rules.RULES for t in TASKS}
    flipped = {t: {**r, "pass": {w: 1 - y for w, y in r["pass"].items()}} if r["split"] == "test" else r
               for t, r in data.matrix().items()}
    monkeypatch.setattr(data, "matrix", lambda: flipped)
    caches = (capability.dev_stats, capability.category_table)
    for c in caches:
        c.cache_clear()
    try:
        assert before == {(v, t): build(v, t).input_hash for v in cards.CAPABILITY_VARIANTS for t in TASKS}
        assert choices == {(r, t): capability_rules.choose(r, t) for r in capability_rules.RULES for t in TASKS}
    finally:
        for c in caches:
            c.cache_clear()


def test_kmeans_cache_is_reproducible_from_dev_only():
    vectors = np.array([capability.embeddings()[t] for t in capability.dev_ids()])
    _, labels = capability.fit_kmeans(vectors)
    stored = np.load(capability.OUT / "kmeans.npz")["dev_labels"]
    assert (labels == stored).all()
    assert [capability.category_of(t) for t in capability.dev_ids()] == [f"type {i + 1}" for i in stored]


def test_only_the_capability_text_differs_from_c0():
    for t in TASKS:
        base = build("t1-nocost", t)
        for v in cards.CAPABILITY_VARIANTS:
            inp = build(v, t)
            assert (inp.question, inp.options, inp.order, inp.card_order) == (base.question, base.options, base.order, base.card_order)
        assert build("t1-devknn", t).state.startswith(base.state + "\nSimilar dev tasks:\n- ")
        assert "assert" not in build("t1-devknn", t).state[len(base.state):]
        for v in ("t1-devstats", "t1-devcat"):
            lines = build(v, t).state.splitlines()
            assert len(lines) == len(base.state.splitlines())
            assert all(a.startswith(b) for a, b in zip(lines, base.state.splitlines()))


def test_every_input_fits_the_budget():
    pytest.importorskip("laya")
    config = run.load_config()
    for v in cards.CAPABILITY_VARIANTS:
        run.check_budget([build(v, t) for t in TASKS], config)
