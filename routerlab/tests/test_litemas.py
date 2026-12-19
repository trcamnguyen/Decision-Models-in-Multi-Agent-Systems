"""Control-flow tests T1-T8 for the Jev-LiteMAS core, with scripted models."""
from __future__ import annotations

import time
from collections import deque

import pytest

from routerlab import litemas
from routerlab.decision_models import DecisionContract, DecisionHTTPError
from routerlab.litemas import STOP, DecisionModel, EpisodeEnded, Progress


class Script:
    experts = ("domain", "ml", "method")

    def __init__(self, routes, screens=(), reviews=(), *, review_points=True, stop_vetoes=()):
        self.routes, self.screens, self.reviews = deque(routes), deque(screens), deque(reviews)
        self.review_points, self.vetoes = review_points, deque(stop_vetoes)
        self.outputs, self.seen_by_router, self.seen_by_experts = [], [], []

    def route(self, progress, legal, rejected_stop):
        self.seen_by_router.append((legal, list(self.outputs), rejected_stop, progress.gen_calls))
        return self.routes.popleft()

    def run_expert(self, expert, progress, feedback):
        previous = self.outputs[-1] if self.outputs else None
        self.seen_by_experts.append((expert, previous, feedback and dict(feedback)))
        self.outputs.append(f"y{len(self.outputs) + 1}")

    def screen(self, progress):
        return self.screens.popleft()

    def review(self, progress):
        return self.reviews.popleft()

    def review_point(self, progress):
        return self.review_points

    def repair_expert(self, progress):
        return progress.author

    def stop_rejection(self, progress):
        return self.vetoes.popleft() if self.vetoes else None


def run(script, budget=12, **options):
    progress = Progress()
    return litemas.run(script, progress, budget=budget, **options), progress


def test_t1_paper_figure_2b():
    script = Script(["domain", "ml", STOP], ["pass", "escalate", "pass"], [("revise", "c2")])
    ending, progress = run(script)
    assert ending == "stop"
    assert progress.events == [
        ("route", "domain", 0),
        ("expert", "domain", 1), ("screen", "pass", 1), ("route", "ml", 1),
        ("expert", "ml", 2), ("screen", "escalate", 2), ("review", "revise", 2),
        ("repair", "ml", 3), ("screen", "pass", 3), ("route", STOP, 3),
    ]
    assert progress.gen_calls == 4
    assert script.seen_by_experts[-1] == ("ml", "y2", {"verdict": "revise", "text": "c2", "for_version": 2})
    assert script.seen_by_router[1][1] == ["y1"]
    assert not progress.revision_pending


def test_t2_accept_overrules_the_screen_without_repair():
    ending, progress = run(Script(["ml", STOP], ["escalate"], [("accept", "")]))
    assert (ending, progress.gen_calls, progress.repair_turns) == ("stop", 2, 0)
    assert [event[0] for event in progress.events] == ["route", "expert", "screen", "review", "route"]


def test_t3_every_repair_is_screened_again():
    script = Script(["ml", STOP], ["escalate", "escalate", "pass"], [("revise", "a"), ("revise", "b")])
    ending, progress = run(script)
    assert (ending, progress.gen_calls, progress.version) == ("stop", 5, 3)
    assert [event[2] for event in progress.events if event[0] == "screen"] == [1, 2, 3]


def test_t4_pass_does_not_finish_the_task_and_budget_ends_before_screen_or_route():
    script = Script(["domain", "ml"], ["pass"])
    ending, progress = run(script, budget=2)
    assert (ending, progress.gen_calls) == ("budget_exhausted", 2)
    assert progress.events[-1] == ("expert", "ml", 2)


@pytest.mark.parametrize("strict, calls, repairs", [(True, 2, 0), (False, 3, 1)])
def test_t5_strict_budget_blocks_the_extra_repair(strict, calls, repairs):
    ending, progress = run(Script(["ml"], ["escalate"], [("revise", "c")]), budget=2, strict_budget=strict)
    assert (ending, progress.gen_calls, progress.repair_turns) == ("budget_exhausted", calls, repairs)
    assert progress.revision_pending is strict


@pytest.mark.parametrize("script, reason", [
    (Script(["ml", "unknown"], ["pass"]), "invalid_router_output"),
    (Script(["ml"], ["maybe"]), "invalid_screen_output"),
    (Script(["ml"], ["escalate"], [("fine", "")]), "review_error"),
])
def test_t6_invalid_outputs_are_errors_and_never_replaced(script, reason):
    with pytest.raises(EpisodeEnded) as caught:
        run(script)
    assert caught.value.reason == reason


def test_t7_no_review_point_goes_straight_to_routing():
    ending, progress = run(Script(["domain", "ml", STOP], review_points=False))
    assert (ending, progress.gen_calls) == ("stop", 2)
    assert {event[0] for event in progress.events} == {"route", "expert"}


def test_t8_first_route_sees_an_empty_state_without_stop_and_costs_nothing():
    script = Script(["domain", "domain", STOP], ["pass", "pass"])
    _, progress = run(script)
    assert script.seen_by_router[0] == (Script.experts, [], None, 0)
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
