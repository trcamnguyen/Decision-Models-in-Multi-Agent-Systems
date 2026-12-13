"""Agent-card variants shown to the routers (both generated from agent_cards.yaml fields; nothing hand-written).

  t1          the frozen pool-selection template (render_cards.py), with cost signals:
              "... uses fewer/more output tokens. Relative cost per token: X."
  t1-nocost   main condition for objective (a) (approved 2026-12-11): the same template without any cost
              signal - no "Relative cost per token" line and no "uses fewer/more output tokens" clause.
              Size, specialization, family and plan/direct strategy are kept. t1 is kept for objective (b).

  t1-devstats, t1-devcat, t1-devknn
              capability conditions C1-C3: the t1-nocost card plus results on DEV tasks (capability.py, fixed
              templates in configs/capability_cards.yaml). devcat and devknn change from task to task.

Check the no-cost cards with the pool-selection checks P1-P4:  python cards.py --check
"""
from __future__ import annotations

import argparse
import sys

import capability
import data
import render_cards                      # frozen t1 template (pool_selection), imported via data's sys.path

CAPABILITY_VARIANTS = ("t1-devstats", "t1-devcat", "t1-devknn")
VARIANTS = ("t1", "t1-nocost", *CAPABILITY_VARIANTS)
STRATEGY_NOCOST = {
    "direct": "Writes the Python function directly, without a plan.",
    "plan_then_code": "Writes a short step-by-step plan first, then the Python function.",
}


def describe_nocost(card: dict) -> str:
    size = render_cards.fmt_size(card["size_b"])
    return (f"{render_cards.article(size)} {size}B-parameter {render_cards.SPEC_TEXT[card['specialization']]} model "
            f"({card['family']}). {STRATEGY_NOCOST[card['strategy']]}")


def describe(card: dict, variant: str) -> str:
    if variant == "t1":
        return render_cards.render_description(card)
    if variant == "t1-nocost":
        return describe_nocost(card)
    raise ValueError(variant)


def pool_cards(variant: str) -> dict[str, str]:
    """worker id -> rendered card for the pool workers."""
    spec = render_cards.load(data.CARDS)
    if spec["template_version"] != render_cards.TEMPLATE_VERSION:
        raise SystemExit("agent card template version mismatch")
    return {c["id"]: describe(c, variant) for c in spec["cards"] if c["id"] in data.pool()}


def pool_cards_for_task(variant: str, task_id: str) -> dict[str, str]:
    """worker id -> card shown for this task; identical to pool_cards for the static variants t1 and t1-nocost."""
    if variant not in CAPABILITY_VARIANTS:
        return pool_cards(variant)
    return {w: text + capability.card_suffix(variant, task_id, w) for w, text in pool_cards("t1-nocost").items()}


def check_nocost() -> None:
    """Run pool_selection/check_cards.py (P1-P4) on the no-cost rendering, unchanged otherwise.
    P4 (distinguishable) uses only the fields still visible: relative_cost is no longer shown."""
    import check_cards
    check_cards.render_description = describe_nocost
    check_cards.VISIBLE_KEYS = ("family", "size_b", "specialization", "strategy")
    sys.argv = ["check_cards.py", str(data.CARDS), "--workers", str(data.WORKER_CONFIG)]
    check_cards.main()


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--show", choices=VARIANTS)
    ap.add_argument("--task", help="task id, for the capability variants")
    args = ap.parse_args()
    if args.show:
        if args.show in CAPABILITY_VARIANTS and not args.task:
            ap.error("--task is required for the capability variants")
        for w, text in pool_cards_for_task(args.show, args.task).items():
            print(f"{w}: {text}")
    if args.check:
        check_nocost()
