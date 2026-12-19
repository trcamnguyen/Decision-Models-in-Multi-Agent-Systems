"""Control-flow tests T1-T8 for the Jev-LiteMAS core, with scripted models."""
from __future__ import annotations

import time
from collections import deque

import pytest

from routerlab import litemas
from routerlab.decision_models import DecisionContract, DecisionHTTPError
from routerlab.litemas import EXECUTE, REVISE, STOP, WITHDRAW, DecisionModel, EpisodeEnded, Progress


class Script:
    """Each expert turn proposes ``writes`` writes (default 1) and repairs whatever is returned."""

    experts = ("domain", "ml", "method")

    def __init__(self, routes, screens=(), reviews=(), *, writes=(), stop_vetoes=()):
        self.routes, self.screens, self.reviews = deque(routes), deque(screens), deque(reviews)
        self.writes, self.vetoes = deque(writes), deque(stop_vetoes)
        self.outcomes, self.seen_by_router, self.feedback = [], [], []

    def route(self, progress, legal, rejected_stop):
        self.seen_by_router.append((legal, progress.version, rejected_stop, progress.gen_calls))
        return self.routes.popleft()

    def run_expert(self, expert, progress):
        for _ in range(self.writes.popleft() if self.writes else 1):
            while True:
                outcome = litemas.review_proposal(self, progress, **self.options)
                self.outcomes.append(outcome)
                if outcome != REVISE:
                    break
                self.feedback.append(progress.feedback)
            if outcome == WITHDRAW:
                break

    def screen(self, progress):
        return self.screens.popleft()

    def review(self, progress):
        return self.reviews.popleft()

    def stop_rejection(self, progress):
        return self.vetoes.popleft() if self.vetoes else None


def run(script, budget=12, max_revisions=2, strict_budget=True):
    progress = Progress()
    script.options = {"budget": budget, "max_revisions": max_revisions, "strict_budget": strict_budget}
    return litemas.run(script, progress, budget=budget), progress


def test_t1_paper_figure_2b():
    script = Script(["domain", "ml", STOP], ["pass", "escalate", "pass"], [("revise", "c2")])
    ending, progress = run(script)
    assert ending == "stop"
    assert progress.events == [
        ("route", "domain", 0),
        ("expert", "domain", 1), ("screen", "pass", 1), ("route", "ml", 1),
        ("expert", "ml", 2), ("screen", "escalate", 2), ("review", "revise", 2),
        ("repair", "ml", 2), ("screen", "pass", 2), ("route", STOP, 2),
    ]
    assert progress.gen_calls == 4
    assert script.outcomes == [EXECUTE, REVISE, EXECUTE]
    assert script.feedback == ["c2"] and progress.feedback is None


def test_t2_accept_overrules_the_screen_without_repair():
    script = Script(["ml", STOP], ["escalate"], [("accept", "")])
    ending, progress = run(script)
    assert (ending, progress.gen_calls, progress.repair_turns, script.outcomes) == ("stop", 2, 0, [EXECUTE])


def test_t3_every_repair_is_screened_again_until_the_revision_limit():
    script = Script(["ml", STOP], ["escalate"] * 3, [("revise", x) for x in "abc"])
    ending, progress = run(script)
    assert script.outcomes == [REVISE, REVISE, WITHDRAW]
    assert (ending, progress.repair_turns, progress.review_turns, progress.gen_calls) == ("stop", 2, 3, 6)
    assert progress.events[-2] == ("withdraw", "max_revisions", 1)
    assert progress.feedback == "c"


def test_an_approved_write_restarts_the_revision_count():
    script = Script(["ml", STOP], ["escalate", "pass", "escalate", "pass"], [("revise", "a"), ("revise", "b")],
                    writes=[2])
    run(script, max_revisions=1)
    assert script.outcomes == [REVISE, EXECUTE, REVISE, EXECUTE]


def test_t4_the_last_budgeted_turn_may_run_a_passed_write_but_never_an_unreviewed_one():
    passed = Script(["domain", "ml"], ["pass", "pass"])
    ending, progress = run(passed, budget=2)
    assert (ending, progress.gen_calls, passed.outcomes) == ("budget_exhausted", 2, [EXECUTE, EXECUTE])
    flagged = Script(["ml"], ["escalate"])
    ending, progress = run(flagged, budget=1)
    assert (ending, progress.gen_calls, flagged.outcomes) == ("budget_exhausted", 1, [WITHDRAW])
    assert progress.feedback is None


@pytest.mark.parametrize("strict, calls, outcomes", [(True, 2, [WITHDRAW]), (False, 3, [REVISE, EXECUTE])])
def test_t5_strict_budget_blocks_the_extra_repair(strict, calls, outcomes):
    script = Script(["ml"], ["escalate", "pass"], [("revise", "c")])
    ending, progress = run(script, budget=2, strict_budget=strict)
    assert (ending, progress.gen_calls, script.outcomes) == ("budget_exhausted", calls, outcomes)


@pytest.mark.parametrize("script, reason", [
    (Script(["ml", "unknown"], ["pass"]), "invalid_router_output"),
    (Script(["ml"], ["maybe"]), "invalid_screen_output"),
    (Script(["ml"], ["escalate"], [("fine", "")]), "review_error"),
])
def test_t6_invalid_outputs_are_errors_and_never_replaced(script, reason):
    with pytest.raises(EpisodeEnded) as caught:
        run(script)
    assert caught.value.reason == reason


def test_t7_a_turn_without_writes_goes_straight_to_routing():
    ending, progress = run(Script(["domain", "ml", STOP], writes=[0, 0]))
    assert (ending, progress.gen_calls) == ("stop", 2)
    assert {event[0] for event in progress.events} == {"route", "expert"}


def test_t8_first_route_sees_an_empty_state_without_stop_and_costs_nothing():
    script = Script(["domain", "domain", STOP], ["pass", "pass"])
    _, progress = run(script)
    assert script.seen_by_router[0] == (Script.experts, 0, None, 0)
    assert script.seen_by_router[1][0] == (*Script.experts, STOP)  # reselection stays legal
    assert progress.events[0] == ("route", "domain", 0)
    with pytest.raises(EpisodeEnded, match="invalid_router_output"):
        run(Script([STOP]))


def test_domain_may_veto_one_stop():
    script = Script(["ml", STOP, "ml", STOP], ["pass", "pass"], stop_vetoes=["operation_pending"])
    assert run(script)[0] == "stop"
    assert script.seen_by_router[2][2] == "operation_pending"
    with pytest.raises(EpisodeEnded, match="stop_incomplete"):
        run(Script(["ml", STOP, STOP], ["pass"], stop_vetoes=["a", "b"]))


QUESTION = DecisionContract("screen", "Proceed?", (("pass", "ok"), ("escalate", "not ok")))
SETTINGS = {"name": "jev", "provider": "openrouter", "checkpoint": "typesafe/jev-1.14"}


def reply(choice):
    return {"model": "typesafe/jev-1.14-20261014", "usage": {"input_tokens": 5, "cost": 0.1}, "answers": {
        "screen": {"choice": choice, "probabilities": {"pass": 0.3, "escalate": 0.7}}}}


def choose(monkeypatch, transport, **options):
    monkeypatch.setenv("OPENROUTER_API_KEY", "test")
    monkeypatch.setattr(litemas.time, "sleep", lambda _: None)
    model = DecisionModel(SETTINGS, transport=transport)
    return model.choose({"x": 1}, QUESTION, deadline=time.monotonic() + 60, timeout=5, **options)


def test_decision_model_sends_the_given_question_and_retries_overload(monkeypatch):
    sent = []

    def transport(url, body, headers, timeout):
        sent.append(body)
        if len(sent) == 1:
            raise DecisionHTTPError(529, url, "overloaded")
        return reply("escalate")

    decision = choose(monkeypatch, transport)
    assert (decision["action"], decision["valid"], decision["transient_retries"]) == ("escalate", True, 1)
    assert decision["probabilities"] == {"pass": 0.3, "escalate": 0.7}
    assert decision["metadata"]["resolved_model"] == "typesafe/jev-1.14-20261014"
    assert sent[-1]["questions"]["screen"]["criteria"] == {"pass": "ok", "escalate": "not ok"}


def test_decision_model_flags_unknown_choices_and_raises_permanent_errors(monkeypatch):
    assert choose(monkeypatch, lambda *_: reply("other"))["valid"] is False

    def denied(url, *_):
        raise DecisionHTTPError(401, url, "denied")

    with pytest.raises(DecisionHTTPError):
        choose(monkeypatch, denied)
