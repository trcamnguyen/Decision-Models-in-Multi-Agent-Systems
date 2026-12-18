"""Validate full paired V2 records and emit reproducible descriptive statistics."""
import csv
import hashlib
import json
import math
from collections import Counter
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
BASE=ROOT/"runs/tau2_global"
V1=BASE/"jev-qwen35-2b-pilot54-s42"
OUT=BASE/"jev-v2-qwen35-2b-pilot54-s42"
LOCK=ROOT/"manifests/tau2_global_single_dual_frozen_s42.json"
ARMS=("shared","local","union")


def read(path):
    return json.loads(path.read_text(encoding="utf8"))


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def values(args):
    if isinstance(args,dict):
        for k,v in args.items():
            if k.endswith("_id") or k.endswith("_ids"):
                yield from values(v)
            elif isinstance(v,(list,dict)):
                for sub in v if isinstance(v,list) else [v]:
                    if isinstance(sub,dict):
                        yield from values(sub)
    elif isinstance(args,list):
        for v in args:
            yield from values(v)
    elif isinstance(args,str) and len(args)>=5:
        yield args


def inspect(record,result,run):
    sim=record["simulation"]
    routes=record["routes"]
    disp=record["dispatches"]
    arm=result["arm"]
    all_msgs=sim["messages"]
    history=[t for t in all_msgs if not (t["role"]=="user" and t.get("tool_calls")
               or t["role"]=="tool" and t.get("requestor")!="assistant")]
    assert history[0]["role"]=="assistant" and not history[0].get("raw_data")
    assistants=[i for i,t in enumerate(history) if i and t["role"]=="assistant"]
    assert len(assistants)==len(routes)
    assert result["reward"]==result["reward_info"]["reward"] in (0,1)
    assert result["reason"]==sim["termination_reason"]
    assert result["caller"]["providers"]==["Together"] and result["caller"]["models"]==[run["paired"]["caller"]]
    assert result["worker"]["models"]==[run["paired"]["worker"]]
    judge=run["paired"]["communicate" if record["domain"]=="airline" else "judge"].removeprefix("openrouter/")
    assert all(j["provider"]=="OpenAI" and j["model"]==judge for j in result["judge"])
    calls=[(c["function"]["name"],c["id"]) for m in history if m["role"]=="assistant" and m.get("raw_data")
           for c in m["raw_data"]["choices"][0]["message"].get("tool_calls") or []]
    assert calls==[(c["name"],c["id"]) for c in disp]
    names={c["id"]:c["name"] for c in disp}
    results={t["id"]:t for t in history if t["role"]=="tool"}
    owners={}
    seen=set()
    roles=[]
    exposed=0
    links=[]
    authorized=set()
    for i,r in zip(assistants,routes,strict=True):
        if r["kind"]=="retain":
            assert i>1 and roles[-1]==r["role"] and r["span"]<=3
            assert history[i-1]["role"]=="tool" and not history[i-1]["error"]
        else:
            assert r["span"]==1 and not r["metadata"]["input_truncated"] and not r["metadata"]["refusal"]
        if r["role"]=="STOP":
            assert i==assistants[-1] and result["reason"]=="agent_stop"
            continue
        assert i==r["at"],(record["id"],i,r["at"])
        role=r["role"]
        roles.append(role)
        assert role in run["profiles"]
        exposed_rows=r["evidence"]["tool_evidence"]
        for row in exposed_rows:
            assert row["at"]<i and history[row["at"]]["role"]=="tool"
            assert row["source"]==owners[history[row["at"]]["id"]]
        foreign=[row for row in exposed_rows if row["source"]!=role and row["kind"]!="error"]
        if arm=="local":
            assert not foreign and all(row["source"]==role for row in exposed_rows)
            assert r["history_length"]==sum(not (t["role"]=="tool" and owners[t["id"]]!=role
                    or t["role"]=="assistant" and t.get("tool_calls") and owners[t["tool_calls"][0]["id"]]!=role)
                    for t in history[:i])
        else:
            assert r["history_length"]==i
        exposed+=bool(foreign)
        for call in history[i].get("tool_calls") or []:
            cid=call["id"]
            owners[cid]=role
            name=names[cid]
            if cid not in results or results[cid]["error"]:
                continue
            authorized.add(name)
            # A first use by this role of an exact ID in a different role's
            # visible result. A provenance clue only, not a claim about reasoning.
            for value in set(values(call["arguments"])):
                if (role,value) in seen:
                    continue
                seen.add((role,value))
                for src in reversed(foreign):
                    if json.dumps(value,ensure_ascii=False) in src["result"] or value==src["result"]:
                        links.append(dict(at=i,source=src["source"],source_at=src["at"],reader=role,
                                          action=name,value=value))
                        break
    assert len(roles)==result["worker"]["calls"]
    if arm=="union":
        assert len(set(roles))==1
    assert (routes[-1]["role"]=="STOP")== (result["reason"]=="agent_stop")
    routed=[r for r in routes if r["kind"]=="route"]
    usage=[r["usage"] for r in routed]
    masks=[set(p[1]) for name,p in run["profiles"].items() if not name.endswith("_union")]
    needs_two=bool(authorized) and not any(authorized<=tools for tools in masks)
    return dict(worker_calls=len(roles),worker_tokens=result["worker"]["tokens"],roles=len(set(roles)),
        switches=sum(a!=b for a,b in zip(roles,roles[1:])),routes=len(routed),retained=len(routes)-len(routed),
        router_attempts=sum(r["attempts"] for r in routed),stop=int(routes[-1]["role"]=="STOP"),
        cross_exposure_turns=exposed,cross_id_links=len(links),multi_mask=int(needs_two),
        wrong_role_domain=sum(not role.startswith(record["domain"]+"_") for role in roles),
        wrong_domain=result["wrong_domain"],invalid=result["invalid"],tool_errors=result["tool_errors"],
        mask_errors=sum(len(r.get("outside_mask",[])) for r in routes),
        router_usd=sum(u["cost_usd"] for u in usage),router_tokens=sum(u["input_tokens"]+u["output_tokens"] for u in usage),
        caller_usd=result["caller"]["usd"],judge_usd=sum(j["usd"] for j in result["judge"]),
        elapsed=result["elapsed"]),links


def compare(rows,left,right):
    pairs={key:[] for key in ("wins","losses","both","neither")}
    for r in rows:
        label={(1,0):"wins",(0,1):"losses",(1,1):"both",(0,0):"neither"}[r[left],r[right]]
        pairs[label].append(r["id"])
    w,l=len(pairs["wins"]),len(pairs["losses"])
    return dict(n=len(rows),left=left,right=right,left_pass=sum(r[left] for r in rows),
                right_pass=sum(r[right] for r in rows),**pairs,
                mcnemar_exact=min(1,2*sum(math.comb(w+l,i) for i in range(min(w,l)+1))/2**(w+l)))


def main():
    run=read(OUT/"protocol.json")
    lock=read(LOCK)
    assert digest(LOCK)==run["baseline_sha256"]
    assert all(digest(ROOT/f)==h for f,h in lock["sha256"].items())
    assert all(digest(V1/f)==h for f,h in run["v1"].items())
    assert run["paired"]==read(V1/"protocol.json")["paired"]
    for filename,sha in run["sources"].items():
        assert any((folder/filename).exists() and digest(folder/filename)==sha for folder in
                   (ROOT/"scripts",ROOT/"src/routerlab",ROOT/"src/routerlab/telecom")),filename
    p=run["paired"]
    taskids={r["episode_id"]:r["canonical_task_id"] for src in p["domains"].values() for r in src["manifest"]["episodes"]}
    wide=set(run["wide"])
    assert len(wide)==12 and len(taskids)==54
    paired=[]
    details=[]
    provenance={}
    for arm in ARMS:
        ids=set(taskids) if arm=="shared" else wide
        for filename in ("trajectory.json","result.json"):
            assert {f.parent.name for f in (OUT/arm/"dual").glob("*/"+filename)}==ids,arm
    for eid in p["order"]:
        domain=eid.partition("-")[0]
        row=dict(id=eid,domain=domain,wide=eid in wide,single=int(lock["scores"][eid]),
                 v1=int(read(V1/"dual"/eid/"result.json")["reward"]),shared=None,local=None,union=None)
        for arm in ARMS if eid in wide else ("shared",):
            folder=OUT/arm/"dual"/eid
            record=read(folder/"trajectory.json")
            result=read(folder/"result.json")
            assert eid==record["id"]==result["id"] and domain==record["domain"]==result["domain"]
            assert arm==record["arm"]==result["arm"] and record["mode"]==result["mode"]=="dual"
            assert record["simulation"]["task_id"]==taskids[eid] and record["simulation"]["seed"]==42
            metrics,links=inspect(record,result,run)
            provenance[arm+"/"+eid]=links
            row[arm]=int(result["reward"])
            details.append(dict(arm=arm,id=eid,domain=domain,passed=row[arm],reason=result["reason"],**metrics))
        paired.append(row)
    summary={}
    for group in ("airline","retail","telecom","overall","wide"):
        part=[r for r in paired if group in ("overall",r["domain"]) or (group=="wide" and r["wide"])]
        controls=["single","v1"]+(["local","union"] if group=="wide" else [])
        summary[group]={arm:compare(part,"shared",arm) for arm in controls}
    summary["usage"]={}
    for arm in ARMS:
        subset=[r for r in details if r["arm"]==arm]
        counts={k:sum(r[k] for r in subset) for k,v in subset[0].items() if isinstance(v,(int,float))}
        counts["termination"]=dict(Counter(r["reason"] for r in subset))
        counts["with_links"]=sum(bool(r["cross_id_links"]) for r in subset)
        counts["with_switch"]=sum(bool(r["switches"]) for r in subset)
        summary["usage"][arm]=counts
    for filename,rows in (("paired.csv",paired),("diagnostics.csv",details)):
        with (OUT/filename).open("w",encoding="utf8",newline="") as f:
            writer=csv.DictWriter(f,fieldnames=list(rows[0]))
            writer.writeheader()
            writer.writerows(rows)
    for filename,document in (("links.json",provenance),("summary.json",summary)):
        (OUT/filename).write_text(json.dumps(document,indent=2),encoding="utf8")
    print(summary["overall"]["single"])
    print(summary["wide"])


if __name__=="__main__":
    main()
