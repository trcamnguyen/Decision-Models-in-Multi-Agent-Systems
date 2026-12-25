"""Check locked ToolSandbox trials against actual paid replies, offline."""
from collections import Counter,defaultdict
import hashlib
import json
import math
from pathlib import Path
import sqlite3

ROOT=Path(__file__).resolve().parents[1]
S=ROOT/"runs/litemas_v2_1/ts_controls_ds_v1"
R=ROOT/"reports/controls_ds_v1"
read=lambda p:json.loads(p.read_bytes())
sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()


def check(path):
    lock=read(path/"locked.json")
    assert lock and all(sha(path/name)==value for name,value in lock.items()),path
    assert set(lock)=={x.relative_to(path).as_posix() for x in path.rglob("*.json*") if x.name!="locked.json"}


def inspect_series():
    if not __debug__:
        raise RuntimeError("Assertions required")
    plan=read(S/"protocol.json")
    assert plan["runner"]==sha(ROOT/"scripts/run_control_series.py")
    assert plan["source"]==sha(R/"parity.json")
    for path,digest in read(R/"parity.json")["files"].items():
        assert sha(ROOT/path)==digest,path
    ids=plan["splits"]
    assert [len(ids[x]) for x in ("train","validation","test")]==[43,13,73]
    assert len(set().union(*ids.values()))==129
    grouped=defaultdict(list)
    missing={}
    if (S/"reconciliation.json").exists():
        rec=read(S/"reconciliation.json")
        assert rec["source"]==sha(ROOT/"scripts/continue_control_validation.py")
        missing=rec["held_ids"]
    ready={f.parent.name for f in S.glob("*/locked.json")}
    con=sqlite3.connect((S/"billing.sqlite").as_uri()+"?mode=ro",uri=True)
    for i,folder,request,rid,cost,status,model in con.execute("select id,folder,request,rid,cost,status,model from calls order by id"):
        if missing.get(folder)==i:
            assert status is None and cost is None and rid is None
            status="missing_response"
        grouped[folder].append((request,rid,cost,status,model))
    cap,_,_,halt=con.execute("select * from guard").fetchone()
    con.close()
    assert not halt and cap==plan["cap"]==1.50
    expected={"mag":"test","exp":"train"}
    if (S/"candidates/locked.json").exists():
        expected.update({v:"validation" for v in read(S/"candidates/index.json")["names"]})
        expected["skill"]="test"
    if (S/"complete.json").exists():
        exception=read(S/"exception_429.json")
        assert sha(ROOT/"scripts/resume_control_series.py")==exception["script"]
        assert set(exception["prefixes"])|set(missing)=={p.parent.name for p in S.glob("*/pending.json")}
        for prefix in missing:
            d=S/prefix
            assert read(d/"recovered.json")["reused"]==[v["id"] for v in read(d/"pending.json")["responses"]]
        for prefix in exception["prefixes"]:
            d=S/prefix
            assert read(d/"recovered.json")["reused"]==read(d/"pending.json")["responses"][0]["id"]
        assert read(S/"fit_protocol.json")==dict(script=sha(ROOT/"scripts/finish_control_series.py"),
                                               series=sha(S/"protocol.json"))
        for sub in ("selected","candidates"):
            check(S/sub)
        goal={f"{stage}_{i:03d}" for stage,split in expected.items() for i in range(1,len(ids[split])+1)}
        assert set(grouped)==goal|{"learn"}
        assert {x.parent.name for x in S.glob("*/locked.json")}==set(grouped)|{"candidates","selected"}
    paid=defaultdict(list)
    counts=Counter()
    ridset=set()
    evidence=Counter()
    statuses=Counter()
    roles=Counter()
    tokens=Counter()
    limits=defaultdict(Counter)
    for name,rows in grouped.items():
        d=S/name
        if name not in ready:
            continue
        check(d)
        stage=name.split("_")[0]
        logs=[json.loads(line) for line in (d/"responses.jsonl").read_text(encoding="utf-8").splitlines()]
        requests=[json.loads(line) for line in (d/"requests.jsonl").read_text(encoding="utf-8").splitlines()]
        assert [x["model"] for x in requests]==[x[-1] for x in rows],name
        assert [(x["request"],x["reply"]["id"],x["reply"]["usage"]["cost"]) for x in logs]==[
            (h,r,c) for h,r,c,s,_ in rows if s==200],name
        attempts=[]
        if stage=="learn":
            attempts=read(d/"calls.json")["ledger"]["attempts"]
        else:
            ident=read(d/"identity.json")
            uid=ids[expected[stage]][int(name.split("_")[1])-1]
            assert ident["stage"]==stage and ident["task"]==uid
            if stage=="skill":
                assert ident["book"]=="selected/book.json"
            if stage.startswith("val"):
                assert ident["book"]=="candidates/"+stage+".json"
            for p in d.rglob("attempt.json"):
                a=read(p)
                attempts.extend(a["ledger"]["attempts"])
                t=read(p.parent/"trace.json")
                assert t["task_id"]==uid==read(p.parent/"evaluation.json")["task_id"]
                assert a["ledger"]["context"]==t["control_context"]
                assert t["control_context"]["split"]==expected[stage]
                batch=max((sum("tool" in x for x in step["observations"]) for step in t["trajectory"]),default=0)
                for key,value,ceiling in (("dispatches",t["executor_steps"],12),("tools",t["tool_calls"],16),
                                         ("batch",batch,7),("simulator",len(t["simulator_turns"]),4)):
                    assert value<=ceiling,(name,key,value)
                    limits[stage][key]=max(limits[stage][key],value)
                evidence[stage]+=1
        used=[a for a in attempts if a["used"]]
        assert len(rows)==len(attempts),name
        for a in used:
            if a["role"]=="expert":
                assert a["provider"]=="PrimeIntellect" and a["tier"]=="flex"
            assert a["actual"]==a["requested"]
        assert Counter((a["request_id"],a["billed"]) for a in used)==Counter((r,c) for _,r,c,s,_ in rows if s==200),name
        for a in used:
            roles[a["role"]]+=1
            tokens[stage]+=a["usage"]["total_tokens"]
        for _,rid,cost,status,_ in rows:
            if status=="missing_response":
                statuses[status]+=1
                continue
            assert status is not None and cost is not None
            statuses[str(status)]+=1
            if status==200:
                assert rid and rid not in ridset
                ridset.add(rid)
            else:
                assert not cost
            paid[stage].append(cost)
        counts[stage]+=1
    total=math.fsum(v for vs in paid.values() for v in vs)
    assert total+len(missing)*plan["reserve"]<=cap
    result=dict(locked=counts,trajectories=evidence,paid_usd=total,
        by_stage={s:dict(paid_usd=math.fsum(v),requests=len(v),tokens=tokens[s]) for s,v in paid.items()},
        roles=roles,maxima=limits,statuses=statuses,distinct_success=len(ridset),cap=cap,
        missing=missing,reserved_usd=len(missing)*plan["reserve"])
    if (S/"complete.json").exists():
        assert math.isclose(total,read(S/"complete.json")["paid_usd"],abs_tol=1e-10)
        assert statuses["missing_response"]==len(missing)
        assert sum(counts.values())==len(grouped)
        (R/"audit.json").write_text(json.dumps(result,indent=2)+"\n",encoding="utf-8")
    print(counts,statuses,total,dict(limits))


if __name__=="__main__":
    inspect_series()
