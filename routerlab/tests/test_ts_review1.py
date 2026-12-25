from collections import Counter
from pathlib import Path
import sys
from unittest.mock import patch
import pytest

with patch.object(sys,"path",[str(Path(__file__).resolve().parents[1]/"scripts"),*sys.path]):
    import run_ts_review1 as run
    from score_ts_review1 import assess,ratings,ref


def test_matrix():
    f=run.f
    jobs=f.queue(run.p.splits()["test"])
    assert Counter(c["method"] for c in jobs)=={"Single":73,"M2":292,"M4":292}
    assert {k for k,n in Counter((c["method"],c["router"]) for c in jobs).items() if n==73}=={
        ("Single",""),*((m,r) for m in ("M2","M4") for r in run.SPEC["routers"])}
    assert f.REVIEW.replace(f.RULES," ")==f.BASE


@pytest.mark.parametrize("cap,balance",[(.04,4.),(3.,.20)])
def test_caps(tmp_path,monkeypatch,cap,balance):
    b=run.billing
    monkeypatch.setattr(b,"OUT",tmp_path)
    monkeypatch.setattr(run.p,"balance",lambda:balance)
    with pytest.raises(ValueError):
        run.initialize(3.01)
    run.initialize(cap)
    first=b.book("one","model","key")
    with pytest.raises(RuntimeError):
        b.book("two","model","key2")
    b.settle(first,200,{"usage":{"cost":.002}})
    idx=b.book("two","model","key2")
    with pytest.raises(RuntimeError):
        b.settle(idx,200,{})
    assert run.usage()["halt"]==1
    with pytest.raises(RuntimeError):
        b.book("three","model","key3")


def test_discourse():
    task=next(x for x in ref.GOLD if x.startswith("find_current_city") and ref.GOLD[x]["group"]=="factual_answer")
    t=dict(task_id=task,tool_calls=0,tool_events=[],trajectory=[],finalization={"response_emitted":False})
    assert assess(t,dict(minefield_similarity=0))["automatic"]==0
    t["trajectory"]=[dict(executor=dict(artifact=dict(artifact_id="x",message_to_user="Cupertino"))),
        dict(finalization=dict(response_emitted=True,source_artifact_id="x"),user_turn=dict(reply="Anything else?"))]
    for m in ("Single","M2","M4"):
        result=assess(dict(t,method=m),dict(minefield_similarity=0))
        assert result["review"]=="dialogue" and result["delivered"][0]["text"]=="Cupertino"
        assert assess(dict(t,method=m),dict(minefield_similarity=1))["automatic"]==0


def test_labels(tmp_path):
    path=tmp_path/"labels.csv"
    path.write_text("sha,pass,reason\nx,1,verified\nx,0,other\n")
    with pytest.raises(ValueError):
        ratings(path,{"x"})
    with pytest.raises(ValueError):
        ratings(path,{"y"})
