from __future__ import annotations

from .contracts import ROUTER_ACTIONS


# Canonical, router-facing descriptions of the action transition semantics.
# These are deliberately separate from executor role prompts: routers need to
# know what each action can observe and change, but not output-format details.
ROUTER_CAPABILITY_CARDS: dict[str, str] = {
    "coder": (
        "Inputs: task, optional current code, Base feedback, and prior findings. "
        "Effect: writes or replaces code; changed code is automatically Base-tested. "
        "Availability: with or without current code, for any Base outcome. Cost: 1 step."
    ),
    "logic_reviewer": (
        "Inputs: task, optional current code, and Base feedback. Effect: produces "
        "logical-defect findings for later code-producing agents; does not change code "
        "or run tests. Availability: with or without current code, whether Base Tests "
        "pass or fail. Cost: 1 step."
    ),
    "edge_case_analyst": (
        "Inputs: task, optional current code, and Base feedback. Effect: produces "
        "boundary and input-space findings for later code-producing agents; does not "
        "change code or run tests. Availability: with or without current code, whether "
        "Base Tests pass or fail. Cost: 1 step."
    ),
    "repair_agent": (
        "Inputs: current code, Base feedback, and prior findings. Effect: repairs "
        "existing code; changed code is automatically Base-tested. Availability: "
        "requires current code; otherwise this action is a charged no-op. Cost: 1 step."
    ),
    "STOP": (
        "Inputs: current state. Effect: ends the episode and submits the current code; "
        "with no current code, ends without a submission and the task fails. Cost: 0 steps."
    ),
}


if tuple(ROUTER_CAPABILITY_CARDS) != ROUTER_ACTIONS:
    raise RuntimeError("Router capability cards must exactly match ROUTER_ACTIONS order")


def router_capability_payload() -> dict[str, str]:
    """Return a copy safe to place in a provider request payload."""

    return dict(ROUTER_CAPABILITY_CARDS)


# Protocol v7 short option descriptions, shared by every router in the main
# condition. Each is at most 12 words and at most 24 Laya tokens (measured in
# tests/test_laya_render.py and routerlab/verification/laya_input_v7.json), and
# each opens with a different verb so the options differ from the first token.
ROUTER_OPTION_DESCRIPTIONS_SHORT: dict[str, str] = {
    "coder": "Write a new complete solution; Base tests run automatically.",
    "logic_reviewer": "Find logic errors in the current code or plan; no code change.",
    "edge_case_analyst": "List boundary inputs the solution may mishandle; no code change.",
    "repair_agent": "Fix the current code using test feedback and findings.",
    "STOP": "Submit the current code and end the episode.",
}

QUESTION_INSTRUCTIONS_SHORT = (
    "Which action should run next to solve the task within the remaining budget?"
)
SHORT_DESCRIPTION_MAX_WORDS = 12
SHORT_DESCRIPTION_MAX_LAYA_TOKENS = 24
SHORT_QUESTION_MAX_LAYA_TOKENS = 40

if tuple(ROUTER_OPTION_DESCRIPTIONS_SHORT) != ROUTER_ACTIONS:
    raise RuntimeError("Short router descriptions must exactly match ROUTER_ACTIONS order")


def router_option_descriptions(
    style: str, actions: tuple[str, ...] | list[str] = ROUTER_ACTIONS
) -> dict[str, str]:
    """Return ``{action: description}`` for ``actions`` in the order given.

    ``style`` is ``short`` (v7 default) or ``full`` (v6 capability cards, kept
    as an ablation). Unknown actions raise instead of being silently dropped.
    """

    if style == "short":
        source = ROUTER_OPTION_DESCRIPTIONS_SHORT
    elif style == "full":
        source = ROUTER_CAPABILITY_CARDS
    else:
        raise ValueError(f"Unknown router option style: {style!r}")
    unknown = [action for action in actions if action not in source]
    if unknown:
        raise ValueError(f"Unknown router actions: {unknown}")
    return {action: source[action] for action in actions}
