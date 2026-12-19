"""Test free/paid selection and resumption without external requests."""
import sys
from pathlib import Path
from unittest.mock import Mock

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
try:
    import run_apibank_nemotron as n
    import report_apibank_nemotron as report
finally:
    sys.path.pop(0)


def remaining(count):
    return dict(limit=1000, used=1000-count, remaining=count)


def test_free_rolling_window(monkeypatch, tmp_path):
    clock = [100.0]
    monkeypatch.setattr(n, "quota", lambda: remaining(500))
    monkeypatch.setattr(n.time, "monotonic", lambda: clock[0])
    monkeypatch.setattr(n.time, "sleep", lambda s: clock.__setitem__(0, clock[0]+s))
    tier = n.Tier(tmp_path)
    assert all(tier.select() == n.FREE for _ in range(20))
    assert clock[0] == 100
    assert tier.select() == n.FREE and clock[0] == 161


def test_minute_limit_does_not_switch(monkeypatch, tmp_path):
    monkeypatch.setattr(n, "quota", lambda: remaining(40))
    tier = n.Tier(tmp_path)
    tier.limited(15)
    assert not tier.paid and tier.pause > n.time.monotonic()


def test_switch_only_after_confirmation(monkeypatch, tmp_path):
    q = Mock(side_effect=[remaining(1), remaining(1), remaining(0)])
    monkeypatch.setattr(n, "quota", q)
    tier = n.Tier(tmp_path)
    assert [tier.select() for _ in range(4)] == [n.FREE, n.FREE, n.MODEL, n.MODEL]
    assert q.call_count == 3


def test_guard_enforces_cap_and_floor_on_resume(monkeypatch, tmp_path):
    monkeypatch.setattr(n, "balance", lambda: 1)
    meter = n.Ledger(tmp_path, .01)
    meter.reserve()
    meter.finish(n.backend.EXPERT, {"usage": {"cost": .008}})
    with pytest.raises(n.train.pilot.BudgetStop):
        n.Ledger(tmp_path, .01).reserve()
    monkeypatch.setattr(n, "balance", lambda: n.FLOOR+.001)
    with pytest.raises(n.train.pilot.BudgetStop):
        n.Ledger(tmp_path, 1).reserve()


def test_resume_exact_prefix_before_paid(monkeypatch, tmp_path):
    monkeypatch.setattr(n, "quota", lambda: remaining(0))
    monkeypatch.setattr(n, "balance", lambda: 2)
    response = dict(model=n.MODEL+"-20261208", usage={"cost": .00001})
    http = Mock()
    http.post.return_value.status_code = 200
    http.post.return_value.json.return_value = response
    monkeypatch.setattr(n.TLS, "http", http, raising=False)
    args = tmp_path, "jev", "T1", n.Tier(tmp_path), n.Ledger(tmp_path, 1)
    payload = {"model": n.MODEL, "input": "first"}
    for _ in range(2):
        assert n.Transport(*args)(n.ENDPOINT, payload, {}, 1) == response
    with pytest.raises(RuntimeError, match="drift"):
        n.Transport(*args)(n.ENDPOINT, dict(payload, input="different"), {}, 1)
    assert http.post.call_count == 1 and args[-1].state["paid"] == 1


def test_free_endpoint_with_charge_is_rejected(monkeypatch, tmp_path):
    monkeypatch.setattr(n, "quota", lambda: remaining(100))
    monkeypatch.setattr(n, "balance", lambda: 2)
    http = Mock()
    http.post.return_value.status_code = 200
    http.post.return_value.json.return_value = dict(model=n.MODEL, usage={"cost": .00001})
    monkeypatch.setattr(n.TLS, "http", http, raising=False)
    meter = n.Ledger(tmp_path, 1)
    send = n.Transport(tmp_path, "jev", "T1", n.Tier(tmp_path), meter)
    with pytest.raises(RuntimeError, match="charge"):
        send(n.ENDPOINT, {"model": n.MODEL}, {}, 1)
    assert not send.path.exists() and meter.state["cost"] == .00001


def test_paired_differences():
    rows = [
        dict(uid=str(i), method=method, **{m: int(j > 0) for m in report.METRICS})
        for i in range(6) for j, method in enumerate(report.METHODS)
    ]
    pairs = list(report.compare(rows))
    assert len(pairs) == 9
    assert (pairs[0]["wins"], pairs[0]["losses"], pairs[0]["exact_p"]) == (6, 0, .03125)
    assert (pairs[3]["delta_pp"], pairs[3]["ties"], pairs[3]["exact_p"]) == (0, 6, 1)


def test_diagnostics_respect_visible_tools():
    events, steps = [], []
    for name, tools in [("ToolName", []), ("ToolSearcher", []), ("ToolSearcher", ["ToolSearcher"]),
                        ("API", ["API"]), ("Finish", [])]:
        call = "[" + name + "()]"
        steps.append(dict(prediction=dict(call=call), event_range=[len(events), len(events)+2]))
        events.extend([
            dict(requested=n.backend.EXPERT, raw=call,
                 state=dict(task=dict(tools=[dict(name=x) for x in tools]))),
            dict(requested=n.FREE, kind="screen", choice="PASS")
        ])
    d = report.diagnostics(events,steps)
    assert d["passed_bad_name"] == 2 and d["draft_visible_api"] == 1
    assert d["executed_placeholder"] == d["executed_unavailable_search"] == 1
