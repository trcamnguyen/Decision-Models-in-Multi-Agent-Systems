"""Offline checks for the report layer. No inference or model responses required."""
import sys
from pathlib import Path
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/"scripts"))
from audit_skill_bank_parity import rank
from bank_skill_control import choose
from skill_paper_policy import choose as ts_choose
from rq2_compare import trace_counts, comparisons, METRICS


@pytest.mark.parametrize("weights", [{"s": 3}, {"bad": 1, "s": 2}, {"s": 0}, {}, None])
@pytest.mark.parametrize("proposal", ["binder", None])
def test_same_profile_and_permissions(weights, proposal):
    roles = ["proposer", "binder"]
    book = {"act": {"skills": {"s": {}}, "profiles": {
        r: {"means": {"s": .8 if r == "proposer" else .3}, "usd": .0001} for r in roles}}}
    decision = dict(mode="act", instruction="Call QueryScene", worker=proposal,
                    tool="QueryScene", weights=weights)
    state = dict(task=dict(actions_remaining=5, tools=[{"name":"QueryScene"}]),
                 remaining_generations=3, handbook=book)
    ts = ts_choose(decision, {"act": roles}, {r:["QueryScene"] for r in roles}, book, choose)
    assert rank(decision, state) == (ts[1], ts[3], ts[4], ts[5])


def test_illegal_mode_not_rescued():
    with pytest.raises(ValueError):
        rank(dict(mode="verify",instruction="Check"),dict(task={"tools":[]},remaining_generations=1),True)


def test_cached_write_not_counted_twice():
    event = dict(tool="save",arguments={},event_id="tool-1")
    trace = dict(framework=dict(decisions=[],checks=[],event_journal=dict(count=2,missing_events=[])),
                 tool_calls=2,trajectory=[dict(action="role",executor=dict(tool_calls=[
                     event, dict(event,event_id="tool-2",cached_from="tool-1")]))])
    s = trace_counts(trace, "toolsandbox", 1)
    assert (s["cache_num"], s["repeat_num"], s["repeat_including_cache_num"]) == (1,0,1)


def test_blocked_routers_cannot_reduce_holm_family():
    arms = {}
    for router, value in (("nemotron", 0), ("deepseek", 1)):
        arms[router] = [dict(uid=i,source_id=i//2,quality=value,**dict.fromkeys(METRICS[1:]))
                        for i in range(16)]
    row, = comparisons(("toolsandbox", "M1"), arms)
    assert row["clusters"] == 8 and row["delta"] == 1 and row["planned"] == 6
    assert row["available"] == 1 and row["p_holm"] == pytest.approx(6*row["p"])
    arms["nemotron"][0]["uid"] = -1
    with pytest.raises(ValueError):
        list(comparisons(("toolsandbox", "M1"), arms))
