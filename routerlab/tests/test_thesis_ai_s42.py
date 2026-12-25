from collections import Counter
from pathlib import Path
import sys
import pytest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
import bank_blind_s42 as blind
import thesis_ai_s42 as thesis


def test_hide_identity_preserve_evidence():
    action=dict(name="Book",arguments=dict(id=2),output="ok",exception=None,before="db1",after="db2")
    trace=dict(initial=dict(user=["Book it"]),steps=[dict(action=action,prediction={"model":"x"}),
               dict(action={"name":"Finish","answer":"done"})],answer="done",mode="private",stop="private")
    evidence=blind.packet(trace,Path("trace.json"),"id","state")
    assert evidence==dict(user=["Book it"],group="state",events=[dict(name="Book",arguments={"id":2},
                          output="ok",exception=None,changed=True)],answer="done")


def test_mapping_order_and_disagreement_only(tmp_path,monkeypatch):
    for name,directory in (("WORK","work"),("PRIVATE","private"),("OUT","out")):
        monkeypatch.setattr(blind,name,tmp_path/directory)
    info={str(k):{"task":str(k)} for k in range(4)}
    packets={k:dict(user=[k],events=[],answer=None) for k in info}
    monkeypatch.setattr(blind,"inventory",lambda:(info,packets))
    blind.process("seal")
    def ballot(who,yes):
        keys=blind.read(blind.PRIVATE/(who+".json"))["mapping"]
        blind.write(blind.WORK/who/"ballot.csv",[{"case":x,"pass":int(k in yes),"reason":"fixture"} for x,k in keys.items()])
        return keys
    a=ballot("A",{"0","1"})
    b=ballot("B",{"0","3"})
    assert not a.keys()&b.keys()
    blind.process("adjudicate")
    assert set(ballot("C",{"3"}).values())=={"1","3"}
    blind.process("resolve")
    assert [x["task"] for x in blind.rows(blind.OUT/"bank_audit.csv") if x["ai_etp"]=="1"]==["0","3"]
    ballot("A",{"0","3"})
    with pytest.raises(AssertionError):
        blind.process("resolve")


def test_invalid_labels():
    x=dict(task="t",judge_a="0",judge_b="0",ai_etp="1",adjudicated="0")
    with pytest.raises(AssertionError):
        thesis.parse(x)
    with pytest.raises(AssertionError):
        thesis.parse(dict(x,judge_b="1"))
    assert thesis.parse(dict(x,judge_b="1",adjudicated="1"))["quality"]==1


def test_planned_comparisons():
    assert Counter(x[0] for x in thesis.contrasts())==dict(RQ1=20,RQ2=19,RQ3=8)
    assert Counter(x[0] for x in thesis.contrasts(True))==dict(RQ2=12,RQ3=4)
