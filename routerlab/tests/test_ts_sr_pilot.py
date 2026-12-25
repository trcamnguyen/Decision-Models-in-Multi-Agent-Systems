"""Network-free guards for the optional validation run."""
from pathlib import Path
import sys
from unittest.mock import Mock, patch

import pytest

with patch.object(sys, "path", [str(Path(__file__).resolve().parents[1] / "scripts"), *sys.path]):
    import pilot_ts_sr_adapter as p


def test_default_is_offline(monkeypatch):
    monkeypatch.setattr(p, "load_dotenv", Mock(side_effect=AssertionError))
    monkeypatch.setattr(p, "balance", Mock(side_effect=AssertionError))
    p.run(None)
    assert not p.load_dotenv.called and not p.balance.called
    assert {x["task"] for x in p.queue()}.isdisjoint(p.splits()["test"])


@pytest.mark.parametrize("cap", [-1, 0, 0.51, float("nan")])
def test_cap(tmp_path, cap):
    with pytest.raises(ValueError):
        p.Meter(cap, tmp_path)


def mock_meter(tmp_path, monkeypatch, available=1.0, cap=.05):
    monkeypatch.setattr(p, "balance", lambda: available)
    monkeypatch.setattr(p, "headers", lambda: {})
    meter = p.Meter(cap, tmp_path)
    meter.session = Mock()
    meter.session.post.return_value.status_code = 200
    meter.session.post.return_value.json.return_value = dict(usage=dict(cost=.01))
    send = meter.sender(tmp_path, {"router": "jev"})
    url = p.SPEC["routers"]["deepseek"][1]
    return meter, lambda: send(url, dict(model=p.SPEC["expert"]), {}, 10)


def test_budget_includes_pending_reserve(tmp_path, monkeypatch):
    meter, request = mock_meter(tmp_path, monkeypatch)
    for _ in range(3):
        request()
    with pytest.raises(RuntimeError, match="budget guard"):
        request()
    assert meter.paid == .03 and meter.session.post.call_count == 3
    with pytest.raises(FileExistsError):
        p.Meter(.05, tmp_path)


def test_floor_before_request(tmp_path, monkeypatch):
    meter, request = mock_meter(tmp_path, monkeypatch, available=.17)
    with pytest.raises(RuntimeError, match="budget guard"):
        request()
    assert not meter.session.post.called


def test_unknown_charge_not_retried(tmp_path, monkeypatch):
    meter, request = mock_meter(tmp_path, monkeypatch)
    meter.session.post.return_value.json.return_value = {}
    with pytest.raises(RuntimeError, match="Unverified charge"):
        request()
    assert meter.session.post.call_count == 1
