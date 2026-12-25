"""Post-run cross-checks and matched counts. No inference or label changes."""
from collections import Counter
import csv
import hashlib
import json
from math import isclose
import sqlite3
from pathlib import Path

from ts_review1_packets import ROOT, SOURCE, REPORT


def read(p):
    return json.loads(p.read_bytes())


def records(p):
    with p.open(encoding="utf-8-sig") as source:
        return list(csv.DictReader(source))


def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def main():
    if not __debug__:
        raise RuntimeError("Enable assertions")
    seal=ROOT/"configs/litemas/ts_review1.lock.json"
    protocol=read(SOURCE/"protocol.json")
    assert protocol["seal"]==sha(seal) and protocol["queue"]==read(seal)["queue"]
    rows=records(REPORT/"episodes.csv")
    labels=records(REPORT/"screen.csv")
    reviewed={r["sha"]:r for r in labels}
    assert len(reviewed)==len(labels) and set(reviewed)<={r["sha"] for r in rows}
    assert len(rows)==657==len(set(x["sha"] for x in rows))
    assert not list(SOURCE.glob("*/pending.json"))
    with sqlite3.connect((SOURCE/"billing.sqlite").as_uri()+"?mode=ro",uri=True) as db:
        paid={rid:(folder,request,cost) for rid,folder,request,cost in db.execute(
            "select rid,folder,request,cost from calls where status=200")}
        assert len(paid)==db.execute("select count(*) from calls").fetchone()[0]
        assert db.execute("select halt from guard").fetchone()==(0,)
    initial=len(paid)
    total=sum(v[2] for v in paid.values())
    assert total<=protocol["cap"] and isclose(total,read(SOURCE/"summary.json")["paid_usd"])
    assert isclose(total,sum(float(r["paid_usd"]) for r in rows))
    invalid=[]
    roles=Counter()
    groups={}
    for r,c in zip(rows,protocol["queue"],strict=True):
        path=SOURCE/r["episode"]
        assert c==read(path/"context.json")
        assert (r["method"],r["router"],r["task"])==(c["method"],c["router"],c["task"])
        assert r["candidate"] in ("0","1")
        if r["review"]:
            assert r["sha"] in reviewed
        if r["sha"] in reviewed:
            assert reviewed[r["sha"]]["pass"]==r["candidate"]
        else:
            assert r["automatic"]==r["candidate"]
        trace=read(path/"trace.json")
        assert sha(path/"trace.json")==r["sha"]
        assert trace["dialogue_adapter"]=="ts-user-turn-1"
        fw=trace["framework"]
        assert fw["reviewer_version"]==(None if r["method"]=="Single" else protocol["version"])
        assert (r["method"]=="M4")==("sr_adapter" in fw)
        assert trace["executor_steps"]<=12 and trace["tool_calls"]<=16
        attempt=read(path/"attempt.json")
        log=(path/"responses.jsonl").read_text(encoding="utf-8").splitlines()
        for item,a,b in zip(log,attempt["ledger"]["attempts"],attempt["responses"],strict=True):
            raw=json.loads(item)
            assert raw["reply"]==b and a["used"] and a["request_id"]==b["id"]
            assert paid.pop(b["id"])==(path.name,raw["request"],a["billed"])
            roles[a["role"]]+=1
        if r["termination"]=="executor_error":
            err=trace["trajectory"][-1]["executor_error"]
            assert err["message"]=="Invalid verdict" and a["role"]=="review"
            assert "status" in json.loads(b["choices"][0]["message"]["content"])
            invalid.append(r["episode"])
        arm=(r["method"],r["router"])
        matched=groups.setdefault(arm,{})
        assert r["task"] not in matched
        matched[r["task"]]=int(r["candidate"])
    assert not paid and len(groups)==9
    single=groups[("Single","")]
    assert len(single)==73 and all(x.keys()==single.keys() for x in groups.values())
    def compare(a,b):
        d=Counter(a[k]-b[k] for k in a)
        return dict(wins=d[1],losses=d[-1],ties=d[0])
    pairs={r:compare(groups[("M4",r)],groups[("M2",r)]) for m,r in groups if m=="M4"}
    result=dict(seal=sha(seal),episodes=len(rows),screened=len(labels),requests=initial,by_role=roles,
                paid_usd=total,invalid_verdict=invalid,paired_m4_vs_m2=pairs,
                hashes={f:sha(REPORT/f) for f in ("episodes.csv","summary.csv","screen.csv","readers/evidence.jsonl")})
    (REPORT/"audit.json").write_text(json.dumps(result,indent=2)+"\n",encoding="utf-8")
    print(len(rows),len(labels),initial,roles,total,pairs)


if __name__=="__main__":
    main()
