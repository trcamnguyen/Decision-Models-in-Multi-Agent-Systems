"""Offline audit, paired statistics and provenance for a single, complete V3 run."""
import csv
import hashlib
import json
import math
from collections import Counter
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
BASE=ROOT/"runs/tau2_global"
V1=BASE/"jev-qwen35-2b-pilot54-s42"
V2=BASE/"jev-v2-qwen35-2b-pilot54-s42"
OUT=BASE/"jev-v3-qwen35-2b-pilot54-s42"
LOCK=ROOT/"manifests/tau2_global_single_dual_frozen_s42.json"


def read(path):
    return json.loads(path.read_text(encoding="utf8"))


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def inspect(record,result,run):
    sim=record["simulation"]
    p=run["paired"]
    routes=record["routes"]
    all_msgs=sim["messages"]
    history=[m for m in all_msgs if not (m["role"]=="user" and m.get("tool_calls")
             or m["role"]=="tool" and m["requestor"]!="assistant")]
    assert history[0]["role"]=="assistant" and not history[0].get("raw_data")
    assert result["reward"]==result["reward_info"]["reward"] in (0,1)
    assert result["reason"]==sim["termination_reason"]
    assert result["caller"]["providers"]==["Together"] and result["caller"]["models"]==[p["caller"]]
    if result["worker"]["calls"]:
        assert result["worker"]["models"]==[p["worker"]]
    judge=p["communicate" if record["domain"]=="airline" else "judge"].removeprefix("openrouter/")
    assert all(j["provider"]=="OpenAI" and j["model"]==judge for j in result["judge"])
    actions=[(i,m) for i,m in enumerate(history) if i and m["role"]=="assistant"]
    raw_calls=[(c["function"]["name"],c["id"]) for _,m in actions if m.get("raw_data")
               for c in m["raw_data"]["choices"][0]["message"].get("tool_calls") or []]
    assert raw_calls==[(c["name"],c["id"]) for c in record["dispatches"]]
    results={m["id"]:m for m in history if m["role"]=="tool"}
    for i,m in actions:
        for c in m.get("tool_calls") or []:
            assert c["id"] in results
    names=dict(run["decision"]["options"])
    assert len(names)==10 and set(names)==set(run["profiles"])|{"STOP"}
    notes={}
    findings=[]
    deliveries={}
    n=0
    tokens=0
    kinds=Counter()
    prev=None
    counts=Counter()
    for idx,r in enumerate(routes,1):
        choice=r["choice"]
        assert choice in names and "kind" not in r
        assert not r["metadata"]["input_truncated"] and not r["metadata"]["refusal"]
        assert r["state"]["previous_specialist"]==prev
        assert r["state"]["observation_count"]==r["at"]
        assert r["at"]==(actions[n][0] if n<len(actions) else len(history))
        assert r["state"]["available_notes"]==[dict(author=k,observations_at_creation=v["at"]) for k,v in notes.items()]
        prev=choice
        for event in r["state"]["recent_events"]:
            if event.get("calls"):
                assert not event["text"]
        if choice=="STOP":
            assert idx==len(routes) and not actions[n][1].get("raw_data")
            counts["stop_after_tool"]+=history[r["at"]-1]["role"]=="tool"
            n+=1
            kinds["stop"]+=1
            continue
        dom,kind=choice.split("_")
        kinds[kind]+=1
        counts["wrong_role_domain"]+=dom!=record["domain"]
        if kind=="executor":
            _,msg=actions[n]
            n+=1
            available=[v for k,v in notes.items() if k.startswith(dom+"_")]
            assert r["received"]==available
            for note in available:
                deliveries.setdefault(note["route"],idx)
            counts["with_advice"]+=bool(available)
            counts["outside_mask"]+=len(r["outside_mask"])
        else:
            msg=r["private_reply"]
            allowed=[f"e{i}" for i,m in enumerate(history[:r["at"]])
                     if not (kind=="analyst" and m["role"]=="assistant" and not m.get("tool_calls"))]
            assert allowed==r["event_refs"]
            if r["note"]:
                assert r["note_status"]=="valid" and set(r["note"]["evidence"])<=set(allowed)
                notes[choice]=dict(author=choice,at=r["at"],route=idx,**r["note"])
            findings.append(dict(id=record["id"],route=idx,role=choice,at=r["at"],
                                 status=r["note_status"],note=r["note"]))
        raw=msg["raw_data"]
        assert raw["model"]==p["worker"]
        tokens+=raw["usage"]["total_tokens"]
        counts["length"]+=raw["choices"][0]["finish_reason"]=="length"
    for finding in findings:
        finding["first_delivery"]=deliveries.get(finding["route"])
    assert n==len(actions)
    assert len(findings)==result["internal_calls"]
    assert tokens==result["worker"]["tokens"]
    assert result["worker"]["calls"]==len(routes)-kinds["stop"]
    # Native _check_termination checks the step limit after the action,
    # so STOP at the last permitted step is scored as max_steps.
    steps=len(all_msgs)-1+len(findings)
    if kinds["stop"]:
        assert routes[-1]["choice"]=="STOP" and history[-1]["content"]=="###ROUTERLAB_STOP###"
        assert result["reason"]==("max_steps" if steps>=run["budget"]["max_steps"] else "agent_stop")
    else:
        assert result["reason"]!="agent_stop"
    if result["reason"]=="max_steps":
        assert steps>=run["budget"]["max_steps"]
    return dict(routes=len(routes),executor=kinds["executor"],analyst=kinds["analyst"],reviewer=kinds["reviewer"],
        stop=kinds["stop"],stop_after_tool=counts["stop_after_tool"],valid_notes=sum(bool(f["note"]) for f in findings),
        delivered_notes=len(deliveries),executions_with_advice=counts["with_advice"],worker_tokens=tokens,
        internal_tokens=sum(r["private_reply"]["raw_data"]["usage"]["total_tokens"] for r in routes if "private_reply" in r),
        length=counts["length"],wrong_role_domain=counts["wrong_role_domain"],outside_mask=counts["outside_mask"],
        wrong_domain=result["wrong_domain"],invalid=result["invalid"],tool_errors=result["tool_errors"],
        router_attempts=sum(r["attempts"] for r in routes),
        router_tokens=sum(r["usage"]["input_tokens"]+r["usage"]["output_tokens"] for r in routes),
        router_usd=sum(r["usage"]["cost_usd"] for r in routes),caller_usd=result["caller"]["usd"],
        judge_usd=sum(j["usd"] for j in result["judge"]),elapsed=result["elapsed"]),findings


def paired(rows,other):
    wins=[r["id"] for r in rows if r["v3"]>r[other]]
    losses=[r["id"] for r in rows if r["v3"]<r[other]]
    n=len(wins)+len(losses)
    return dict(n=len(rows),v3=sum(r["v3"] for r in rows),other=sum(r[other] for r in rows),wins=wins,losses=losses,
                both=sum(r["v3"]==r[other]==1 for r in rows),neither=sum(r["v3"]==r[other]==0 for r in rows),
                p=min(1,2*sum(math.comb(n,i) for i in range(min(len(wins),len(losses))+1))/2**n))


def main():
    run=read(OUT/"protocol.json")
    lock=read(LOCK)
    assert digest(LOCK)==run["baseline_sha256"]
    for group in (run["sources"],run["references"],lock["sha256"]):
        for f,h in group.items():
            assert digest(ROOT/f)==h,f
    p=run["paired"]
    ids=p["order"]
    assert p==read(V1/"protocol.json")["paired"]==read(V2/"protocol.json")["paired"]
    assert len(set(ids))==len(ids)==54 and ids==list(lock["scores"])
    taskids={r["episode_id"]:r["canonical_task_id"] for src in p["domains"].values() for r in src["manifest"]["episodes"]}
    for filename in ("trajectory.json","result.json"):
        assert {f.parent.name for f in OUT.glob("*/*/"+filename)}==set(ids)
        assert len(list(OUT.glob("*/*/"+filename)))==54
    rows=[]
    notes=[]
    for eid in ids:
        path=OUT/"dual"/eid
        record=read(path/"trajectory.json")
        result=read(path/"result.json")
        assert eid==record["id"]==result["id"] and result["domain"]==record["domain"]==eid.partition("-")[0]
        assert record["mode"]==result["mode"]=="dual"
        assert record["simulation"]["task_id"]==taskids[eid] and record["simulation"]["seed"]==42
        detail,support=inspect(record,result,run)
        notes.extend(support)
        rows.append(dict(id=eid,domain=result["domain"],single=int(lock["scores"][eid]),
                         v1=int(read(V1/"dual"/eid/"result.json")["reward"]),
                         v2=int(read(V2/"shared/dual"/eid/"result.json")["reward"]),
                         v3=int(result["reward"]),reason=result["reason"],**detail))
    stats={}
    for dom in ("airline","retail","telecom","all"):
        sub=[r for r in rows if dom in (r["domain"],"all")]
        stats[dom]={k:paired(sub,k) for k in ("single","v1","v2")}
    stats["totals"]={k:sum(r[k] for r in rows) for k,x in rows[0].items() if isinstance(x,(int,float))}
    stats["termination"]=dict(Counter(r["reason"] for r in rows))
    stats["tasks_with_consultation"]=sum(r["analyst"]+r["reviewer"]>0 for r in rows)
    stats["tasks_with_delivery"]=sum(r["delivered_notes"]>0 for r in rows)
    stats["status"]=dict(Counter(n["status"] for n in notes))
    with (OUT/"paired.csv").open("w",encoding="utf8",newline="") as f:
        writer=csv.DictWriter(f,fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    for filename,value in (("summary.json",stats),("findings.json",notes)):
        (OUT/filename).write_text(json.dumps(value,indent=2,ensure_ascii=False),encoding="utf8")
    print(stats["all"],stats["totals"],stats["status"])


if __name__=="__main__":
    main()
