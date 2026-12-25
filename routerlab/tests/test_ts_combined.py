"""No credentials, no outbound requests."""
import json
from contextlib import closing
import pytest
import validate_ts_combined as v


@pytest.mark.parametrize("change",[dict(phase="test"),dict(split="test73"),dict(method="M3"),
                                   dict(seed=41),dict(task="outside"),dict(run="other")])
def test_reject_scope(change):
    c = next(v.p.queue())
    task = {"task_id":c["task"]}
    with pytest.raises(ValueError,match="Restricted"):
        v.adapter.unit(dict(c,**change),task,None,scenarios=None)


def test_reserve_and_settle(tmp_path,monkeypatch):
    monkeypatch.setattr(v,"OUT",tmp_path)
    monkeypatch.setattr(v.p,"balance",lambda:1.)
    v.initialize(.05)
    i = v.book("a","x","1")
    j = v.book("b","x","2")
    with pytest.raises(RuntimeError,match="budget guard"):
        v.book("c","x","3")
    v.settle(i,429,{})
    v.settle(j,200,{"usage":{"cost":.001}})
    with pytest.raises(RuntimeError,match="already settled"):
        v.settle(j,200,{"usage":{"cost":.001}})
    k = v.book("c","x","3")
    with pytest.raises(RuntimeError,match="Unverified"):
        v.settle(k,200,{})
    with pytest.raises(RuntimeError,match="reconciliation"):
        v.book("d","x","4")
    with closing(v.db()) as db:
        assert v.totals(db)["paid_usd"] == .001
        assert v.totals(db)["pending"] == 1


def test_keep_floor(tmp_path,monkeypatch):
    monkeypatch.setattr(v,"OUT",tmp_path)
    monkeypatch.setattr(v.p,"balance",lambda:.18)
    with pytest.raises(ValueError):
        v.initialize(.51)
    v.initialize(.50)
    with pytest.raises(RuntimeError,match="budget guard"):
        v.book("a","x","1")
