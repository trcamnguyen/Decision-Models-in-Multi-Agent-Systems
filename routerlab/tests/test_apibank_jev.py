import json
from pathlib import Path

import pytest

from routerlab.apibank.data import build, points, read, smoke
from routerlab.apibank.report import summarize
from routerlab.apibank.workflow import predict


class Script:
    def __init__(self, replies, decisions):
        self.replies = iter(replies)
        self.decisions = iter(decisions)
        self.log = []

    def generate(self, role, prompt, state):
        self.log.append((role, state))
        return next(self.replies)

    def decide(self, contract, state):
        self.log.append((contract.name, state))
        return next(self.decisions)


def test_public_prefix_only():
    rows = [dict(role="User", text="hello"),
            dict(role="API", api_name="ToolSearcher", param_dict={"keywords": "time"},
                 result=dict(input="PRIVATE", output="schema", exception=None)),
            dict(role="API", api_name="Date", param_dict={"x": "GOLD"}, result=dict(output="FUTURE")),
            dict(role="AI", text="END")]
    for level in (2, 3):
        a, b = points("secret", level, rows)
        assert b.history[-1] == dict(role="API", name="ToolSearcher", arguments={"keywords": "time"},
                                     output="schema")
        assert len(a.history) == 1 and len(b.history) == 2
        public = json.dumps(b.public({level: {"ToolSearcher": "search"}}))
        for secret in ("GOLD", "FUTURE", "PRIVATE", "secret", "Date", "END"):
            assert secret not in public
    assert next(points("secret", 1, rows)).schemas == ("Date", "ToolSearcher")


def test_repair_returns_to_author_then_handoff():
    backend = Script(["draft", '{"verdict":"REVISE","feedback":"fix time"}', "fixed", "final"],
                     ["ESCALATE", "PASS", "binder", "PASS", "STOP"])
    result = predict({}, backend)
    assert (result["call"], result["termination"]) == ("final", "STOP")
    assert [name for name, _ in backend.log] == [
        "proposer", "screen", "review", "proposer", "screen", "next_action", "binder", "screen", "next_action"]
    assert backend.log[1][1] == backend.log[2][1]
    assert backend.log[3][1]["drafts"][0]["feedback"] == "fix time"
    assert backend.log[5][1]["drafts"][-1]["call"] == "fixed"
    assert backend.log[6][1]["drafts"][-1]["call"] == "fixed"
    assert "released" not in result["drafts"][0]


def test_accept_is_not_stop():
    backend = Script(["a", '{"verdict":"ACCEPT"}', "b"], ["ESCALATE", "verifier", "PASS", "STOP"])
    assert predict({}, backend)["call"] == "b"


@pytest.mark.parametrize("review", ["oops", "[]", '{"verdict":"REVISE","feedback":"  "}'])
def test_bad_review_is_failure(review):
    result = predict({}, Script(["a", review], ["ESCALATE"]))
    assert result["call"] is None and result["termination"] == "invalid_review"


def test_budget_does_not_submit_unapproved_draft():
    backend = Script(["safe", "pending"], ["PASS", "binder", "ESCALATE"])
    result = predict({}, backend, budget=2)
    assert result["call"] == "safe" and result["termination"] == "budget_before_review"
    backend = Script(["bad", '{"verdict":"REVISE","feedback":"fix"}'] * 3, ["ESCALATE"] * 3)
    result = predict({}, backend)
    assert result["termination"] == "revision_limit" and result["call"] is None


@pytest.mark.parametrize("mode,roles", [("single", ["proposer"]), ("fixed", ["proposer", "verifier"]),
                                       ("route_only", ["proposer", "next_action"])])
def test_controls(mode, roles):
    backend = Script(["a", "b"], ["STOP"])
    predict({}, backend, mode)
    assert [role for role, _ in backend.log] == roles


def test_resources_by_episode_and_partial_coverage():
    batch = list(points("e", 2, [dict(role="API", api_name="a", param_dict={}, result={"output": 0})] * 2))
    events = [dict(kind="review", input=5, output=1, usd=None),
              dict(kind="screen", input=2, output=1, usd=0.1, choice="PASS")]
    row = dict(episode="e", level=2, seconds=3, events=events, score=dict(correct=True, reason="pass"),
               prediction=dict(termination="STOP", drafts=[]))
    assert summarize(batch, {batch[0].key: row})["strict_accuracy"] is None
    summary = summarize(batch, {p.key: row for p in batch})
    assert summary["strict_accuracy"] == 1
    stats = summary["mean_per_episode"]
    assert stats["generation_usd"] is None and stats["decision_usd"] == 0.2
    assert stats["generation_input"] == 10 and stats["seconds"] == 6


ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.skipif(not (ROOT / "runs/apibank/level-3.json").exists(), reason="Run setup_apibank.py")
def test_frozen_sample():
    manifest, batch = build(ROOT / "runs/apibank")
    assert manifest == read(ROOT / "manifests/apibank_jev_s42.json")
    assert len({p.episode for p in batch}) == 150
    assert len(smoke(batch)) == 8
    assert {p.level for p in smoke(batch)} == {1, 2, 3}
    assert len({p.key for p in batch}) == 447
    assert not {p.target["api_name"] for p in batch} & {"Translate", "Dictionary"}


@pytest.mark.skipif(not (ROOT / "runs/apibank/minilm/model.safetensors").exists(), reason="Needs MiniLM")
def test_upstream_scorer():
    pytest.importorskip("sentence_transformers")
    from routerlab.apibank.native import native, reference

    root = ROOT / "runs/apibank"
    _, batch = build(root)
    query = next(p for p in batch if p.target["api_name"] == "Calculator" and p.level == 1)
    with native(root) as (catalog, score):
        assert all(p.public(catalog)["tools"] for p in batch)
        assert score(query, reference(query))["correct"]
        assert score(query, "[Unknown()]")["reason"] == "wrong_name"
        assert not score(query, "[Calculator(formula='4321987+1')]")["correct"]
        assert score(query, "[Calculator()] [Calculator()]")["reason"] == "invalid_format"
        assert score(query, None)["reason"] == "invalid_format"
        for level in (2, 3):
            search = next(p for p in batch if p.level == level and p.target["api_name"] == "ToolSearcher")
            assert score(search, reference(search))["correct"]
