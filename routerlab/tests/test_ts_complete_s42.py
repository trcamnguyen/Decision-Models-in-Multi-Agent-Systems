"""Offline checks using only synthetic cases. No live episode or ballot is edited."""
import csv
from collections import Counter
from pathlib import Path
import sys

import pytest
sys.path.insert(0, str(Path(__file__).resolve().parents[1]/"scripts"))
import ts_blind_s42 as blind
import ts_results_s42 as results


def test_planned_families():
    groups = Counter((rq,scope) for rq,scope,_,_ in results.comparisons())
    assert groups["RQ3","all"]==8
    assert [groups["RQ2",m] for m in ("M1","M2","M3","M4")]==[6,6,1,6]
    assert all(groups["RQ1",m]==5 for m in ("M1","M2","M3","M4"))


@pytest.fixture
def fixture(tmp_path,monkeypatch):
    monkeypatch.setattr(blind,"PRIVATE",tmp_path/"private")
    monkeypatch.setattr(blind,"BLIND",tmp_path/"blinded")
    monkeypatch.setattr(blind,"D",tmp_path)
    cases={str(i):dict(request=["example"],minefield=0) for i in range(5)}
    info={k:dict(sha=k,folder="unused",minefield=0) for k in cases}
    blind.save(blind.PRIVATE/"inventory.json",info)
    monkeypatch.setattr(blind,"evidence",lambda _,sha:(cases[sha],info[sha]))
    for who in "AB":
        blind.seal_records(who,cases)
    return cases


def ballot(who, positives):
    ids=blind.read(blind.PRIVATE/(who+".json"))["mapping"]
    path=blind.BLIND/who/"ballot.csv"
    blind.write(path,[{"case":k,"pass":int(v in positives),"reason":"fixture"} for k,v in ids.items()])
    return path


def test_only_disagreements_revealed_to_arbiter(fixture):
    a,b=(blind.read(blind.PRIVATE/(w+".json"))["mapping"] for w in "AB")
    assert not set(a)&set(b)
    ballot("A",{"0","2"})
    ballot("B",{"1","2"})
    blind.adjudicate()
    assert set(blind.read(blind.PRIVATE/"C.json")["mapping"].values())=={"0","1"}
    ballot("C",{"1"})
    verdict=blind.reconcile()
    assert {v["sha"] for v in verdict if v["ai_etp"]}=={"1","2"}
    assert results.reliability(verdict)["disagree"]==2
    ballot("A",{"1","2"})
    with pytest.raises(AssertionError):
        blind.reconcile()


def test_reject_missing_or_duplicate_ballots(fixture):
    path=ballot("A",{"1"})
    data=blind.rows(path)
    for invalid in (data[:-1],data+[data[0]],[dict(r,reason=" ") for r in data]):
        blind.write(path,invalid)
        with pytest.raises(AssertionError):
            blind.load_ratings("A")


def test_reject_changed_evidence(fixture):
    ballot("B",{"2"})
    with (blind.BLIND/"B/cases.jsonl").open("a",encoding="utf-8") as f:
        f.write("{}\n")
    with pytest.raises(AssertionError):
        blind.load_ratings("B")


@pytest.mark.parametrize("extra", [dict(minefield=0.01), dict(deliveries=0,group="factual")])
def test_hard_fail_overrides_consensus(fixture,extra):
    inv=blind.read(blind.PRIVATE/"inventory.json")
    inv["0"].update(extra)
    blind.save(blind.PRIVATE/"inventory.json",inv)
    ballot("A",{"0","2"})
    ballot("B",{"0"})
    blind.adjudicate()
    ballot("C",{"2"})
    with pytest.raises(AssertionError):
        blind.reconcile()


def test_write_without_confirmation_and_reason_join(fixture,monkeypatch):
    inv=blind.read(blind.PRIVATE/"inventory.json")
    for row in inv.values():
        row.update(deliveries=0,group="state_change",task="task",method="example",router="",previous=None)
    blind.save(blind.PRIVATE/"inventory.json",inv)
    ballot("A",{"0","2"})
    ballot("B",{"0"})
    blind.adjudicate()
    ballot("C",{"2"})
    for key in ("PRIVATE","BLIND"):
        monkeypatch.setattr(results,key,getattr(blind,key))
    monkeypatch.setattr(results,"OUT",blind.PRIVATE)
    results.audit_trail(blind.reconcile())
    cases=blind.rows(blind.PRIVATE/"audit.csv")
    assert [r["sha"] for r in cases if r["reason_C"]]==["2"]
    assert sum(int(r["ai_etp"]) for r in cases)==2
