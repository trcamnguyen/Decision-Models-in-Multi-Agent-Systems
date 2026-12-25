"""Offline checks and matched inference on the post-adjudication ToolSandbox labels."""
from pathlib import Path
from collections import Counter, defaultdict
from contextlib import closing
from statistics import mean
from itertools import combinations
import argparse
import math
import sqlite3
from ts_blind_s42 import OUT, D, RUN, R, read, rows, save, write, digest, reconcile, PRIVATE, BLIND
from routerlab.litemas_v2 import cells
from routerlab.litemas_v2.analysis import holm, paired, agreement
from rq2_compare import VARIANTS, trace_counts

BASE = D/RUN
MODELS = [(m,r) for protocol,m,r,_ in cells() if protocol=="toolsandbox"]
METRICS = ["quality","similarity","paid_usd","usd","seconds","tokens"]
PREVIOUS = R/"rq2_s42/matrix.csv"


def label(key):
    return " ".join(key).strip()


def billing():
    from ts_recover_s42 import target
    status=read(BASE/"summary.json")
    plan=read(BASE/"protocol.json")
    assert plan["cap"]==1.65 and plan["floor"]==.16 and not status["halt"] and not status["pending"]
    with closing(sqlite3.connect((BASE/"billing.sqlite").as_uri()+"?mode=ro",uri=True)) as db:
        records=db.execute("select folder,status,rid,cost,model from calls order by id").fetchall()
    assert records and len(records)>=status["attempts"]
    assert all(isinstance(cost,(int,float)) and cost>=0 for _,_,_,cost,_ in records)
    ids=[r[2] for r in records if r[1]==200]
    assert len(ids)==len(set(ids)) and all(ids)
    total=math.fsum(r[3] for r in records)
    charged=math.fsum(r[3] for r in records if r[1]!=-1)
    held=math.fsum(r[3] for r in records if r[1]==-1)
    assert math.isclose(charged+held,total)
    assert total<=plan["cap"] and math.isclose(math.fsum(r[3] for r in records[:status["attempts"]]),status["paid_usd"])
    begin=read(BASE/"opening.json")["balance"]
    end=read(BASE/("closing_recovery.json" if (BASE/"closing_recovery.json").exists() else "closing.json"))["balance"]
    settled=read(BASE/"settled_balance.json")["balance"] if (BASE/"settled_balance.json").exists() else end
    assert min(end,settled)>=.16
    known=set()
    groups=defaultdict(list)
    result=[]
    recovered=[]
    for i,ctx in enumerate(plan["queue"],1):
        d=BASE/f"{i:03d}_{ctx['method']}_{ctx['router'] or 'base'}"
        original=d
        d=target(original)
        known.update([original.name,d.name])
        events=[r for r in records if r[0] in (d.name,original.name)]
        if d!=original:
            recovered.append(dict(**read(d/"recovery.json"),selected=d.relative_to(BASE).as_posix(),
                superseded_usd=math.fsum(e[3] for e in events if e[0]!=d.name and e[1]!=-1)))
        if (d/"locked.json").is_file():
            locks=read(d/"locked.json")
            assert all(digest(d/name)==h for name,h in locks.items())
            raw=read(d/"attempt.json")
            used=[e for e in raw["ledger"]["attempts"] if e["used"]]
            assert not raw["ledger"]["failed"] and raw["ledger"]["context"]==ctx
            assert [(x["request_id"],x["billed"]) for x in used]==[(r[2],r[3]) for r in events if r[1]==200 and r[0]==d.name]
            assert len(used)==len(raw["responses"])
            t=read(d/"trace.json")
            assert t["task_id"]==ctx["task"] and t["dialogue_adapter"]=="ts-user-turn-1"
            assert t["executor_steps"]<=12 and t["tool_calls"]<=16
            assert all(len((s.get("executor") or {}).get("tool_calls",[]))<=7 for s in t["trajectory"])
            if ctx["method"] in ("Random","Fixed"):
                assert all(e["role"] in ("expert","simulator") for e in used)
            else:
                assert t["framework"]["mode"]==("routing_only" if ctx["method"]=="M1" else "litemas_progress")
                assert not t["framework"]["sr"]
                assert all((x["progress"] is not None)==(ctx["method"]=="M3") for x in t["framework"]["decisions"])
            outcome="complete"
        elif (d/"pending.json").exists():
            outcome="infrastructure"
        else:
            assert not events
            outcome="unstarted"
        groups[ctx["method"],ctx["router"]].append((outcome,events))
    assert all(r[0] in known for r in records)
    for (m,r),items in groups.items():
        requests=[e for _,ev in items for e in ev]
        counts=Counter(o for o,_ in items)
        result.append(dict(method=m,router=r,complete=counts["complete"],infrastructure=counts["infrastructure"],
                           unstarted=counts["unstarted"],attempts=len(requests),ok=sum(e[1]==200 for e in requests),
                           usd=math.fsum(e[3] for e in requests if e[1]!=-1),
                           reserved=math.fsum(e[3] for e in requests if e[1]==-1)))
    assert sum(r["complete"] for r in result)==status["complete"]+len(recovered)
    if recovered:
        write(OUT/"recoveries.csv",recovered)
    write(OUT/"ledger.csv",result)
    save(OUT/"account.json",dict(cap=plan["cap"],opening=begin,closing=end,usd=charged,reserved=held,
        budget_used=total,settled=settled,balance_delta=begin-settled,unattributed=begin-settled-charged,
        http=dict(Counter(e[1] for e in records)),complete=status["complete"]+len(recovered),seal=plan["seal"]))
    print(result)


def comparisons():
    for m in ("M1","M2","M3","M4"):
        for left,right in combinations([k for k in MODELS if k[0]==m],2):
            yield "RQ2",m,left,right
        for b in [k for k in MODELS if not k[1]]:
            yield "RQ1",m,b,(m,"jev")
    for r in ("jev","nemotron","gemini","deepseek"):
        for left,right in (("M2","M3"),("M3","M4"),("M2","M4")):
            if (left,r) in MODELS and (right,r) in MODELS:
                yield "RQ3","all",(left,r),(right,r)


def infer(by_cell):
    families=defaultdict(list)
    for rq,scope,left,right in comparisons():
        for metric in METRICS:
            a,b=by_cell[left],by_cell[right]
            if len(a)!=73 or len(b)!=73 or any(x[metric] is None for x in a+b):
                families[rq,scope,metric].append(None)
                continue
            s=paired(a,b,metric,strict=True)
            low,high=s.pop("ci95")
            families[rq,scope,metric].append(dict(rq=rq,family=scope,metric=metric,
                left=label(left),right=label(right),**s,ci_low=low,ci_high=high))
    result=[]
    for family in families.values():
        adj=holm([1.0 if row is None else row["p"] for row in family])
        for item,q in zip(family,adj):
            if item is not None:
                result.append(dict(**item,p_holm=q,planned=len(family),available=sum(bool(r) for r in family)))
    return result


def reliability(items):
    a={r["sha"]:r["judge_a"] for r in items}
    b={r["sha"]:r["judge_b"] for r in items}
    return dict(**agreement(a,b),disagree=sum(a[k]!=b[k] for k in a),
                pass_a=sum(a.values()),pass_b=sum(b.values()),ai_pass=sum(r["ai_etp"] for r in items))


def audit_trail(items):
    """Only join labels and reasons after blind voting and adjudication are complete."""
    reasons={}
    for who in "ABC":
        keys=read(PRIVATE/(who+".json"))["mapping"]
        reasons[who]={keys[r["case"]]:r["reason"] for r in rows(BLIND/who/"ballot.csv")}
    audit=[]
    for item in items:
        sha=item["sha"]
        assert (sha in reasons["C"])==bool(item["adjudicated"])
        audit.append({**{k:item[k] for k in ("sha","method","router","task","group","previous",
                                              "judge_a","judge_b","adjudicated","ai_etp")},
            **{"reason_"+k:v.get(sha,"") for k,v in reasons.items()}})
    write(OUT/"audit.csv",audit)


def report():
    data=reconcile()
    # The corrected test report matched usage to the ledger for four missing
    # paid fields. Keep its SHA-keyed amounts distinct from normalized prices.
    paid={r["sha"]:float(r["paid_usd"]) for r in rows(R/"skill_paper_s42/corrected/test.csv")}
    assert len(paid)==73 and paid.keys()=={x["sha"] for x in data if x["method"]=="SkillOrchestra"}
    for item in data:
        if item["sha"] in paid:
            assert item["paid_usd"] is None or math.isclose(item["paid_usd"],paid[item["sha"]])
            item["paid_usd"]=paid[item["sha"]]
    write(OUT/"ai_episodes.csv",data)
    previous=rows(PREVIOUS)
    matrix=[dict(x,ai_passed="",ai_rate="",ai_n="",previous_passed="") for x in previous]
    stored={r["sha"]:r for r in rows(OUT/"partial_episodes.csv")}
    assert {x["sha"] for x in data if x["folder"].startswith(RUN+"/")}==stored.keys()
    baseline={}
    for csv in [R/"toolsandbox_sr_v21/test_review1/episodes.csv",R/"rq2_s42/m1/partial_episodes.csv",
                R/"skill_paper_s42/corrected/test.csv",R/"controls_ds_v1/episodes.csv"]:
        for x in rows(csv):
            baseline[x["sha"]]=int(x["candidate"])
    for x in rows(R/"skill_paper_s42/adjudication_delta.csv"):
        baseline[x["sha"]]=int(x["corrected"])
    by_cell=defaultdict(list)
    ids={x["task"] for x in data}
    assert len(ids)==73
    groups=defaultdict(list)
    changes=[]
    for r in data:
        k=r["method"],r["router"]
        assert k in MODELS
        r["uid"]=r["task"]
        r["source_id"]=VARIANTS.sub("",r["task"])
        r["quality"]=r["ai_etp"]
        r["previous"]=baseline.get(r["sha"])
        if r["previous"] is not None and r["previous"]!=r["quality"]:
            changes.append({key:r[key] for key in ("method","router","task","sha","previous","quality","adjudicated")})
        if r["router"]:
            trace=read(D/r["folder"]/"trace.json")
            r.update(trace_counts(trace,"toolsandbox",r["ai_etp"]))
        by_cell[k].append(r)
        groups[r["group"]].append(r)
    assert sum(x["previous"] is not None for x in data)==949
    audit_trail(data)
    if changes:
        write(OUT/"old_vs_ai.csv",changes)
    write(OUT/"agreement.csv",[dict(group=k,**reliability(v)) for k,v in [("all",data),*groups.items()]])
    result,by_group,behavior=[],[],[]
    for k in MODELS:
        m,r=k
        cohort=by_cell[k]
        cell,=[x for x in matrix if x["benchmark"]=="ToolSandbox" and (x["method"],x["router"])==k]
        assert len(cohort)==len({x["task"] for x in cohort})
        cell["ai_n"]=len(cohort)
        cell["previous_passed"]=cell["passed"]
        if len(cohort)!=73:
            cell.update(status="incomplete",passed="",rate="")
            continue
        assert {x["task"] for x in cohort}==ids
        if cell["previous_passed"]:
            assert sum(x["previous"] for x in cohort)==int(cell["previous_passed"])
        if cell["paid_usd_total"]:
            assert math.isclose(float(cell["paid_usd_total"]),math.fsum(x["paid_usd"] for x in cohort))
        out=dict(method=m,router=r,**reliability(cohort),rate=mean(x["quality"] for x in cohort))
        for metric in ["similarity","milestone","minefield","tokens","seconds","paid_usd","usd"]:
            v=[x[metric] for x in cohort if x[metric] is not None]
            out[metric+"_n"]=len(v)
            out[metric]=(math.fsum(v) if metric in ("paid_usd","usd") else mean(v)) if len(v)==73 else None
        result.append(out)
        if r:
            behavior.append(dict(method=m,router=r,**{field:sum(x[field] for x in cohort)
                              for field in cohort[0] if field.endswith(("_num","_den"))}))
        for group in groups:
            subset=[x for x in cohort if x["group"]==group]
            by_group.append(dict(method=m,router=r,group=group,n=len(subset),ai_pass=sum(x["quality"] for x in subset)))
        cell.update(status="ai_reviewed",passed=out["ai_pass"],rate=out["rate"],ai_passed=out["ai_pass"],
                    ai_rate=out["rate"],paid_usd_total=out["paid_usd"],tokens_mean=out["tokens"],
                    seconds_mean=out["seconds"],similarity=out["similarity"],source=cohort[0]["folder"].split("/")[0])
    write(OUT/"summary.csv",result)
    write(OUT/"matrix.csv",matrix)
    write(OUT/"by_group.csv",by_group)
    write(OUT/"behavior.csv",behavior)
    write(OUT/"judge_sensitivity.csv",[
        dict(rq=rq,family=scope,left=label(a),right=label(b),
             **{key:sum(x[key] for x in by_cell[b])-sum(x[key] for x in by_cell[a])
                for key in ("judge_a","judge_b","ai_etp")})
        for rq,scope,a,b in comparisons() if len(by_cell[a])==len(by_cell[b])==73])
    # Drop the union of the restarted task IDs from every arm, never single rows.
    excluded={x["task"] for x in data if x["folder"].endswith("_retry")}
    if excluded:
        sensitivity=[]
        for k in MODELS:
            cohort=[x for x in by_cell[k] if x["task"] not in excluded]
            if len(cohort)==len(ids)-len(excluded):
                sensitivity.append(dict(method=k[0],router=k[1],n=len(cohort),
                     ai_pass=sum(x["quality"] for x in cohort),rate=mean(x["quality"] for x in cohort)))
        write(OUT/"restart_sensitivity.csv",sensitivity)
    write(OUT/"contrasts.csv",infer(by_cell))
    save(OUT/"review_receipt.json",{who:dict(evidence=digest(BLIND/who/"cases.jsonl"),
        ballot=digest(BLIND/who/"ballot.csv"),rubric=digest(BLIND/who/"rubric.md")) for who in "ABC"})
    print(reliability(data),len(result),"complete cells",len(changes),"changes")


if __name__=="__main__":
    if not __debug__:
        raise RuntimeError("Enable assertions")
    parser=argparse.ArgumentParser()
    parser.add_argument("action",choices=["billing","report"])
    if parser.parse_args().action=="billing":
        billing()
    else:
        report()
