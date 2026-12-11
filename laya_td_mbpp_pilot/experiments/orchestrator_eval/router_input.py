"""The single router input shared by every orchestrator (section 4 of the task spec).

Every router receives the same state, the same `choice` question and the same options in the
same order; adapters only change the wire format. The card placement (`criteria` or `state`)
is decided once by measure_inputs.py and pinned in configs/orchestrators.yaml.
"""
from __future__ import annotations

import json
from dataclasses import dataclass

import data

QUESTION_NAME = "worker"
QUESTION = "Which worker is most likely to solve this task correctly?"
PLACEMENTS = ("criteria", "state")
# A6-A8 only: the one line asking for a bare worker id (no chain of thought).
ANSWER_LINE = "Answer with only the ID of one worker: {ids}."


@dataclass(frozen=True)
class RouterInput:
    task_id: str
    split: str
    placement: str
    order: tuple[str, ...]           # option order shown to the router
    state: str
    question: str
    options: dict[str, str]          # id -> description ("" when the cards live in the state)

    @property
    def payload(self) -> dict:
        return {"state": self.state, "question": self.question, "options": [[k, self.options[k]] for k in self.order]}

    @property
    def input_hash(self) -> str:
        return data.sha256_text(json.dumps(self.payload, ensure_ascii=False, separators=(",", ":")))

    def prompt_text(self) -> str:
        """Plain-text rendering for generative routers (A6-A8): same state, question and options."""
        lines = [self.state.rstrip("\n"), "", f"Question: {self.question}", "Options:"]
        lines += [f"{k}: {self.options[k]}" if self.options[k] else k for k in self.order]
        lines += ["", ANSWER_LINE.format(ids=", ".join(self.order))]
        return "\n".join(lines)


def rotation(k: int) -> tuple[str, ...]:
    """k-th cyclic rotation of the fixed option order (k = 0 is the canonical order)."""
    base = data.pool()
    k %= len(base)
    return base[k:] + base[:k]


def cards_block(order: tuple[str, ...]) -> str:
    cards = data.cards()
    return "Workers:\n" + "\n".join(f"{w}: {cards[w]}" for w in order)


def build(task: data.Task, placement: str, order: tuple[str, ...] | None = None) -> RouterInput:
    if placement not in PLACEMENTS:
        raise ValueError(placement)
    order = order or rotation(0)
    cards = data.cards()
    if placement == "criteria":
        state, options = task.prompt, {w: cards[w] for w in order}
    else:
        state, options = task.prompt.rstrip("\n") + "\n\n" + cards_block(order) + "\n", {w: "" for w in order}
    return RouterInput(task.task_id, task.split, placement, tuple(order), state, QUESTION, options)
