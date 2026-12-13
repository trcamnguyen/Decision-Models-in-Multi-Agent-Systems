"""The single router input shared by every orchestrator (section 4 of the task spec).

Every router receives the same state, the same `choice` question and the same options in the same
order; adapters only change the wire format. What varies between designs is recorded on the input:

  card_variant        t1 (frozen, with cost signals) | t1-nocost (main condition C0, objective a) |
                      t1-devstats, t1-devcat, t1-devknn (C1-C3: t1-nocost + dev results, capability.py)
  option_description  "empty" (initial design) | "id" (every router: description = worker id)
  order               option order shown; main condition = balanced rotation per task (seed 2026)
  card_order          order of the Workers block in the state; equals `order` except in diagnostic D3

Cards always live in the state (card_placement = state, measure_inputs.py).
"""
from __future__ import annotations

import json
import random
from dataclasses import dataclass
from functools import lru_cache

import capability
import cards
import data

QUESTION_NAME = "worker"
QUESTION = "Which worker is most likely to solve this task correctly?"
PLACEMENTS = ("criteria", "state")
OPTION_DESCRIPTIONS = ("empty", "id")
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
    options: dict[str, str]          # id -> description
    card_variant: str = "t1"
    option_description: str = "empty"
    card_order: tuple[str, ...] = ()

    @property
    def payload(self) -> dict:
        return {"state": self.state, "question": self.question, "options": [[k, self.options[k]] for k in self.order]}

    @property
    def input_hash(self) -> str:
        return data.sha256_text(json.dumps(self.payload, ensure_ascii=False, separators=(",", ":")))

    @property
    def design(self) -> dict:
        return {"card_variant": self.card_variant, "option_description": self.option_description,
                "option_order": list(self.order), "card_order": list(self.card_order or self.order),
                "placement": self.placement}

    def prompt_text(self) -> str:
        """Plain-text rendering for generative routers (A6-A8): same state, question and options."""
        lines = [self.state.rstrip("\n"), "", f"Question: {self.question}", "Options:"]
        lines += [f"{k}: {self.options[k]}" if self.options[k] else k for k in self.order]
        lines += ["", ANSWER_LINE.format(ids=", ".join(self.order))]
        return "\n".join(lines)


def rotation(k: int) -> tuple[str, ...]:
    """k-th cyclic rotation of the fixed option order (k = 0 is the canonical order W_A, W_D, W_E, W_F)."""
    base = data.pool()
    k %= len(base)
    return base[k:] + base[:k]


@lru_cache(maxsize=None)
def balanced_rotations(split: str) -> dict[str, int]:
    """Main-condition option order: task -> rotation k, so each worker is shown first on 1/4 of the tasks.
    Tasks (sorted by number) are shuffled with seed 2026 and assigned k = i mod 4; fixed per task id."""
    ids = sorted(data.split_ids()[split], key=lambda t: int(t.split("/")[1]))
    random.Random(data.SEED).shuffle(ids)
    return {t: i % len(data.pool()) for i, t in enumerate(ids)}


def cards_block(variant: str, order: tuple[str, ...], task_id: str) -> str:
    text = cards.pool_cards_for_task(variant, task_id)
    block = "Workers:\n" + "\n".join(f"{w}: {text[w]}" for w in order)
    if variant == "t1-devknn":
        block += "\n\n" + capability.neighbors_block(task_id, order)
    return block


def build(task: data.Task, placement: str, order: tuple[str, ...] | None = None, *, card_variant: str = "t1",
          option_description: str = "empty", card_order: tuple[str, ...] | None = None) -> RouterInput:
    if placement not in PLACEMENTS or option_description not in OPTION_DESCRIPTIONS:
        raise ValueError((placement, option_description))
    order = tuple(order or rotation(0))
    card_order = tuple(card_order or order)
    if placement == "criteria":
        if card_variant == "t1-devknn":
            raise ValueError("t1-devknn needs the cards in the state")
        text = cards.pool_cards_for_task(card_variant, task.task_id)
        state, options = task.prompt, {w: text[w] for w in order}
    else:
        state = task.prompt.rstrip("\n") + "\n\n" + cards_block(card_variant, card_order, task.task_id) + "\n"
        options = {w: (w if option_description == "id" else "") for w in order}
    return RouterInput(task.task_id, task.split, placement, order, state, QUESTION, options,
                       card_variant, option_description, card_order)


# ------------------------------------------------------------------ common-tokenizer length (Laya)
@lru_cache(maxsize=1)
def _laya_tokenizer():
    import glob
    import os
    from transformers import AutoTokenizer
    snaps = glob.glob(os.path.expanduser(
        "~/.cache/huggingface/hub/models--convaiinnovations--laya-typed-decisions/snapshots/989e28febe5886389496fe13a8036c62b2a20ae0"))
    if not snaps:
        raise SystemExit("Laya checkpoint 989e28f not in the HF cache: run measure_inputs.py once")
    return AutoTokenizer.from_pretrained(snaps[0] + "/tokenizer")


def laya_lengths(inp: RouterInput, max_len: int = 1024, head_max_len: int = 256) -> dict:
    """Router input length in the common (Laya) tokenizer: the SDK sequence for decision routers
    (head + state + [SEP]) and the plain prompt text for generative routers."""
    from laya.common import build_head, build_sequence
    tok = _laya_tokenizer()
    q = {"t": "choice", "ins": inp.question, "crit": {k: inp.options[k] for k in inp.order}}
    head, _, _ = build_head(tok, q, head_max_len)
    _, _, trunc = build_sequence(tok, inp.state, q, max_len, head_max_len, return_truncation_stats=True)
    generative = len(tok(inp.prompt_text().replace(tok.mask_token, " "), add_special_tokens=False)["input_ids"])
    return {"decision": len(head) + trunc["state_tokens"] + 1, "generative": generative}
