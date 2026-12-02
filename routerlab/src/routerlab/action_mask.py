"""Protocol v7 legal-action mask (``protocol.action_mask: masked``).

Pure function over a small session view, so the rule table in
``docs/PROTOCOL_V7_VI.md`` section "Action mask" is testable on its own.

Ported in spirit from ``laya_td_mbpp_pilot/src/slm_mas/state.py::legal_actions``
(no import of ``slm_mas``): STOP and repair are not offered before code exists.
"""

from __future__ import annotations

from dataclasses import dataclass

from .contracts import ROUTER_ACTIONS, STOP_ACTION


CODE_PRODUCING_ACTIONS = ("coder", "repair_agent")
FINDING_ACTIONS = ("logic_reviewer", "edge_case_analyst")


@dataclass(frozen=True)
class MaskView:
    code_exists: bool
    remaining_steps: int
    within_wall_time: bool
    # ``BudgetTracker.can_run_base(reserve_final=True)``: a code-producing
    # action is only legal when its automatic Base Test can still run.
    can_run_base: bool


def legal_actions(
    view: MaskView, *, stop_requires_candidate: bool = True
) -> tuple[str, ...]:
    """Return the legal router actions in canonical ``ROUTER_ACTIONS`` order.

    | State                                   | Legal actions                     |
    |-----------------------------------------|-----------------------------------|
    | no steps left, or wall time exhausted   | () - the router is not called     |
    | no code                                 | coder, logic_reviewer, edge_case  |
    | code, steps left, Base runs left        | all five                          |
    | code, steps left, no Base run left      | logic_reviewer, edge_case, STOP   |

    ``stop_requires_candidate=False`` additionally allows STOP before code.
    """

    if view.remaining_steps <= 0 or not view.within_wall_time:
        return ()
    allowed: set[str] = set(FINDING_ACTIONS)
    if view.can_run_base:
        allowed.add("coder")
        if view.code_exists:
            allowed.add("repair_agent")
    if view.code_exists or not stop_requires_candidate:
        allowed.add(STOP_ACTION)
    return tuple(action for action in ROUTER_ACTIONS if action in allowed)


def is_canonical_subset(actions: tuple[str, ...]) -> bool:
    """True when ``actions`` is a non-empty subset of ROUTER_ACTIONS in canonical order."""

    if not actions or len(set(actions)) != len(actions):
        return False
    positions = [ROUTER_ACTIONS.index(a) for a in actions if a in ROUTER_ACTIONS]
    return len(positions) == len(actions) and positions == sorted(positions)
