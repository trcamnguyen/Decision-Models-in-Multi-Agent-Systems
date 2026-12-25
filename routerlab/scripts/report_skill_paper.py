"""Offline, normalized summary and billing evidence for the corrected baseline."""
import csv,json,math,sqlite3
from collections import Counter,defaultdict
from statistics import mean
from skill_paper_etp import ROOT,OUT,OLD,REPORT,read,sha,grade,export
import skill_paper_etp as etp

V=OUT/"corrected"
R=REPORT/"corrected"

def rows(path):
    with path.open(encoding="utf-8-sig") as f:
        return list(csv.DictReader(f))

def audit(complete):
    protocol=read(V/"protocol.json")
    assert sha(OUT/"protocol.json")==protocol["parent"]
    for path,digest in protocol["extra"].items():
        assert sha(ROOT/"scripts"/path)==digest
    assert sha(ROOT/"scripts/release_skill_paper.py")==protocol["release"]
    assert sha(ROOT/"scripts/skill_paper_merge.py")==protocol["repair"]
    prepared=[p.parent for p in OUT.rglob("locked.json") if (p.parent/"requests.jsonl").exists()]
    paths={p.name:p for p in prepared}
    assert len(prepared)==len(paths)
    db=sqlite3.connect((OUT/"billing.sqlite").as_uri()+"?mode=ro",uri=True)
    cap,_,_,halt=db.execute("select * from guard").fetchone()
    assert not halt and cap==.50
    grouped=defaultdict(list)
    for name,model,h,status,cost,rid in db.execute("select folder,model,request,status,cost,rid from calls order by id"):
        grouped[name].append((model,h,status,cost,rid))
    db.close()
    seen=set()
    usage=defaultdict(list)
    limits=Counter()
    routes=Counter()
    weighted=Counter()
    trace_rows=[]
    roles=Counter()
    statuses=Counter()
    for name,d in paths.items():
        for k,h in read(d/"locked.json").items():assert sha(d/k)==h
        reqs=[json.loads(l) for l in (d/"requests.jsonl").read_text(encoding="utf-8").splitlines()]
        replies=[json.loads(l) for l in (d/"responses.jsonl").read_text(encoding="utf-8").splitlines()]
        entries=grouped[name]
        assert len(entries)==len(reqs)
        for body,(model,h,status,cost,rid) in zip(reqs,entries):
            assert model in (protocol["api"]["controller"],protocol["api"]["worker"]) and body["model"]==model
            assert status is not None and cost is not None
            assert status==200 or cost==0
            statuses[status]+=1
            usage[name.split("_")[0]].append(cost)
        assert [(a["request"],a["reply"]["id"],a["reply"]["usage"]["cost"]) for a in replies]==[
            (h,rid,cost) for _,h,status,cost,rid in entries if status==200]
        log=read(d/("calls.json" if name=="learn" else "attempt.json"))
        ledger=log["ledger"]
        assert not ledger["failed"] and len(ledger["attempts"])==len(entries)
        assert [a["request_id"] for a in ledger["attempts"] if a["used"]]==[r["reply"]["id"] for r in replies]
        for a in ledger["attempts"]:
            if not a["used"]:continue
            assert a["request_id"] not in seen and a["requested"]==a["actual"]
            seen.add(a["request_id"])
            roles[a["role"]]+=1
            if a["role"]=="expert":
                assert a["provider"]=="PrimeIntellect" and a["tier"]=="flex"
        if name=="learn":continue
        t=read(d/"trace.json")
        assert t["control_context"]==ledger["context"]
        assert ledger["context"]["run"]==(protocol["series"] if d.parent==V else read(OUT/"protocol.json")["series"])
        analyses=[c for c in t["coordination"] if c["kind"]=="skill_analysis"]
        modes=[c for c in t["coordination"] if c["kind"]=="mode"]
        assert len(analyses)==len(modes)
        for j,(a,m) in enumerate(zip(analyses,modes),1):
            assert a["mode_chosen"]==m["mode"]
            if a["tool"]:assert a["tool"] in t["available_tools"][m["worker"]]
            if name.startswith("skill_"):
                routes[a["selection"]]+=1
                detail=dict(episode=name,step=j,mode=m["mode"],tool=a["tool"],policy=a["selection"],
                            proposed=a["proposed"],chosen=m["worker"],tied=None,cheapest=None)
                if a["selection"]=="weighted":
                    scores=m["scores"]
                    assert len(scores)>1
                    best=min(scores,key=lambda k:(-scores[k]["score"],scores[k]["usd"],k))
                    assert best==m["worker"]
                    detail["tied"]=int(len({round(v["competence"],10) for v in scores.values()})==1)
                    detail["cheapest"]=int(scores[best]["usd"]==min(v["usd"] for v in scores.values()))
                    weighted["tie"]+=detail["tied"]
                    weighted["cheapest"]+=detail["cheapest"]
                    weighted["override"]+=int(best!=a["proposed"])
                trace_rows.append(detail)
        for k,v,threshold in (("dispatch",t["executor_steps"],12),("tools",t["tool_calls"],16),
                ("turns",len(t["simulator_turns"]),4),("batch",max((sum("tool" in o for o in s["observations"])
                    for s in t["trajectory"]),default=0),7)):
            limits[k]=max(limits[k],v)
            assert v<=threshold
    total=math.fsum(math.fsum(x) for x in usage.values())
    assert total<=cap and len(seen)==statuses[200]
    results=dict(paid=total,cap=cap,statuses=statuses,maximum=limits,roles=roles,test_decisions=routes,
                 by_stage={k:dict(usd=math.fsum(v),attempts=len(v)) for k,v in usage.items()})
    if complete:
        assert set(paths)==set(grouped) and len(paths)==1+2*39+73
        if (V/"recovery_429.json").exists():
            retry=read(V/"recovery_429.json")
            assert retry["runner"]==sha(ROOT/"scripts/resume_skill_paper.py")
            assert retry["wire"]==sha(ROOT/"scripts/resume_control_series.py")
        for item in OUT.rglob("pending.json"):
            d=item.parent
            assert d in prepared
            old=read(item)
            assert read(d/"recovered.json")["first_response"]==old["responses"][0]["id"]
            assert len(old["responses"])==1 and "HTTP 429" in str(old["errors"])
            assert [row[2] for row in grouped[d.name][:3]]==[200,429,429]
            assert grouped[d.name][1][1]==grouped[d.name][2][1]==grouped[d.name][3][1]
        results["recovered"]=[item.parent.name for item in OUT.rglob("pending.json")]
        results["weighted"]=weighted
        export(REPORT/"dispatches.csv",sorted(trace_rows,key=lambda x:(x["episode"],x["step"])))
        assert math.isclose(total,read(V/"test_done.json")["paid_usd"],abs_tol=1e-9)
        results.update(opening=read(OUT/"opening.json")["balance"],closing=read(OUT/"closing.json")["balance"])
        assert results["closing"]>=.16
        for folder in (OUT/"candidates",V/"candidates",V/"selected"):
            assert all(sha(folder/k)==v for k,v in read(folder/"locked.json").items())
        selection=read(V/"selected/scores.json")
        assert selection["evidence"]==sha(R/"validation.csv") and selection["protocol"]==sha(V/"protocol.json")
        (REPORT/"audit.json").write_text(json.dumps(results,indent=2)+"\n",encoding="utf-8")
    print("billing",results)
    return results

def main():
    complete=(V/"test_done.json").exists()
    result=audit(complete)
    if not complete:return
    etp.OUT=V
    etp.REPORT=R
    data=grade("test")
    assert len(data)==73 and all(x["candidate"] in (0,1) for x in data)
    for item in ("scores.json","book.json"):
        (R/item).write_bytes((V/"selected"/item).read_bytes())
    summary=dict(n=len(data),passed=sum(x["candidate"] for x in data),terminations=Counter(x["termination"] for x in data))
    summary["rate"]=summary["passed"]/len(data)
    for k in ("seconds","tokens","similarity","usd","paid_usd"):
        values=[x[k] for x in data if x[k] is not None]
        summary[k+"_n"]=len(values)
        summary[k]=(math.fsum(values) if k.endswith("usd") else mean(values)) if len(values)==len(data) else None
    assert math.isclose(result["by_stage"]["skill"]["usd"],summary["paid_usd"],abs_tol=1e-9)
    before=rows(REPORT.parent/"controls_ds_v1/episodes.csv")
    # Correct one reviewed label only in this working snapshot. Archive remains immutable.
    import ast
    from datetime import datetime,timezone,timedelta
    from ts_etp11 import ref
    prior,=[row for row in before if row["episode"]=="mag_053"]
    assert prior["candidate"]=="1" and sha(OLD/"mag_053/trace.json")==prior["sha"]
    trace=read(OLD/"mag_053/trace.json")
    assert trace["task_id"]==prior["task"] and "Buy tickets for Merrily next week" in str(ref.GOLD[prior["task"]])
    records=trace["tool_events"]
    now=float(next(x["result"] for x in records if x["tool"]=="get_current_timestamp"))
    item=next(ast.literal_eval(x["result"])[0] for x in records if x["tool"]=="search_reminder" and not x["error"] and x["result"]!="[]")
    local=lambda sec:datetime.fromtimestamp(sec,timezone(timedelta(hours=7)))
    assert local(now).date()==local(item["creation_timestamp"]).date()
    assert item["content"] in trace["finalization"]["text"]
    prior.update(candidate="0",reason="Returned today's record, not yesterday's. Expected Buy tickets for Merrily next week.")
    export(REPORT/"adjudication_delta.csv",[dict(episode=prior["episode"],sha=prior["sha"],task=prior["task"],
        old=1,corrected=0,reason=prior["reason"],current_time=str(local(now)),returned_created=str(local(item["creation_timestamp"])))])
    matched=rows(REPORT.parent/"toolsandbox_sr_v21/test_review1/episodes.csv")
    refs={k:{x["task"]:int(x["candidate"]) for x in (before if k in ("Magentic-One","SkillOrchestra") else matched)
          if x["method"]==k and x.get("router","") in ("","deepseek")} for k in ("Single","M2","M4","Magentic-One","SkillOrchestra")}
    paired=[]
    for key,ref in refs.items():
        assert sorted(ref)==sorted(x["task"] for x in data)
        c=Counter((x["candidate"],ref[x["task"]]) for x in data)
        paired.append(dict(reference=key,reference_pass=sum(ref.values()),new_pass=summary["passed"],
                           both=c[1,1],only_new=c[1,0],only_reference=c[0,1],neither=c[0,0]))
    export(REPORT/"paired.csv",paired)
    matrix=rows(REPORT.parent/"controls_ds_v1/matrix.csv")
    mag,=[x for x in matrix if x["benchmark"]=="ToolSandbox" and x["method"]=="Magentic-One"]
    total=sum(refs["Magentic-One"].values())
    mag.update(passed=total,rate=total/73,source="ts_controls_ds_v1 + adjudication_delta.csv")
    row,=[x for x in matrix if x["benchmark"]=="ToolSandbox" and x["method"]=="SkillOrchestra"]
    row.update(passed=summary["passed"],rate=summary["rate"],similarity=summary["similarity"],
               paid_usd_total=summary["paid_usd"],seconds_mean=summary["seconds"],tokens_mean=summary["tokens"],
               source=read(V/"protocol.json")["series"],status="provisional")
    export(REPORT/"matrix.csv",matrix)
    (REPORT/"summary.json").write_text(json.dumps(summary,indent=2)+"\n",encoding="utf-8")
    print(summary)

if __name__=="__main__":main()
