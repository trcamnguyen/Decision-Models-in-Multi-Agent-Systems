"""Non-model policies for S1 (random) and S2 (fixed) under the frozen E3 contract.

The harness itself is not modified: ``run_baseline.py`` loads the copied jev114 config
(``workflow.method = "e3"``, ``evidence_only``, ``current_state_v1``, streaks) and only swaps
the policy object, so executors see exactly the prompts and state the 13 routers saw.
"""

from __future__ import annotations

import hashlib
import random

import common  # noqa: F401  (puts routerlab on sys.path)
from routerlab.toolsandbox.contracts import ACTIONS
from routerlab.toolsandbox.policies import BaselinePolicy

POLICY_KINDS = ("random", "fixed")


def random_key(seed: int, task_id: str, executor_steps: int) -> str:
    return f"toolsandbox-supplement-random|{seed}|{task_id}|{executor_steps}"


def random_action(seed: int, task_id: str, executor_steps: int) -> str:
    """Uniform over all 7 ACTIONS (STOP included, no mask), keyed only by the decision point.

    Re-running, resuming, retrying an episode or changing the shard split reproduces the
    same decision for the same (seed, task, executor step).
    """
    digest = hashlib.sha256(random_key(seed, task_id, executor_steps).encode("utf-8")).digest()
    return ACTIONS[random.Random(int.from_bytes(digest, "big")).randrange(len(ACTIONS))]


class RandomPolicy:
    """Never calls a model. Does not force STOP when the budget is spent."""

    kind = "random"

    def __init__(self, seed: int):
        self.seed = int(seed)

    def select(self, payload: dict, state, deadline: float) -> dict:
        action = random_action(self.seed, state.task_id, state.executor_steps)
        return {
            "action": action,
            "valid": True,
            "usage": {},
            "metadata": {
                "policy": "random",
                "seed": self.seed,
                "rng_key": random_key(self.seed, state.task_id, state.executor_steps),
                "router_model_called": False,
            },
        }


class FixedPolicy:
    """The default sequence already in ``BaselinePolicy("fixed")``; unchanged."""

    kind = "fixed"

    def __init__(self):
        self.inner = BaselinePolicy("fixed")

    def select(self, payload: dict, state, deadline: float) -> dict:
        decision = self.inner.select(payload, state, deadline)
        decision["metadata"] = {
            "policy": "fixed",
            "sequence": list(self.inner.sequence),
            "router_model_called": False,
        }
        return decision


def build_policy(kind: str, seed: int | None):
    if kind == "random":
        if seed is None:
            raise ValueError("random policy requires --policy-seed")
        return RandomPolicy(seed)
    if kind == "fixed":
        if seed is not None:
            raise ValueError("fixed policy takes no seed")
        return FixedPolicy()
    raise ValueError(f"Unknown policy {kind!r}; expected one of {POLICY_KINDS}")
