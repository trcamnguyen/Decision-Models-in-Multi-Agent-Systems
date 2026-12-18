"""Offline, paired audit of Global Dynamic MAS V1 vs frozen Global Single Dual."""
import csv
from collections import Counter
from hashlib import sha256
import json
from math import comb
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
OUT=ROOT/"runs/tau2_global/jev-qwen35-2b-pilot54-s42"
LOCK=ROOT/"manifests/tau2_global_single_dual_frozen_s42.json"


def read(path):
    return json.loads(path.read_text(encoding="utf8"))


def audit():
    run=read(OUT/"protocol.json")
    assert sha256(LOCK.read_bytes()).hexdigest()==run["baseline_sha256"]
    lock=read(LOCK)
    for path,digest in lock["sha256"].items():
        assert sha256((ROOT/path).read_bytes()).hexdigest()==digest,path
    single=ROOT/lock["root"]
    p=run["paired"]
    assert p==read(single/"protocol_context_handling.json")
    assert list(lock["scores"])==p["order"]
    assert set(x.parent.name for x in (OUT/"dual").glob("*/result.json"))==set(p["order"])
    task_ids={row["episode_id"]:row["canonical_task_id"] for source in p["domains"].values()
              for row in source["manifest"]["episodes"]}
    rows=[]
    for eid in p["order"]:
        dom=eid.split("-")[0]
        folder=OUT/"dual"/eid
        base=read(single/"dual"/eid/"result.json")
        mas=read(folder/"result.json")
        trace=read(folder/"trajectory.json")
        sim=trace["simulation"]
        assert sim["task_id"]==task_ids[eid] and sim["seed"]==42
        assert base["reward"]==lock["scores"][eid]
        assert mas["domain"]==trace["domain"]==dom and mas["id"]==trace["id"]==eid
        assert mas["mode"]==trace["mode"]=="dual"
        assert mas["reward"]==mas["reward_info"]["reward"] in (0,1)
        assert mas["reason"]==sim["termination_reason"]
        assert mas["caller"]["providers"]==["Together"] and mas["caller"]["models"]==[p["caller"]]
        assert mas["worker"]["models"]==[p["worker"]]
        judge=p["communicate" if dom=="airline" else "judge"].removeprefix("openrouter/")
        assert all(j["provider"]=="OpenAI" and j["model"]==judge for j in mas["judge"])
        routes=trace["routes"]
        choices=[r["choice"] for r in routes]
        workers=[c for c in choices if c!="STOP"]
        assert len(workers)==mas["worker"]["calls"]
        assert all(c in run["profiles"] for c in workers)
        assert choices==workers+(["STOP"] if mas["reason"]=="agent_stop" else [])
        assert all(not r["metadata"]["input_truncated"] and not r["metadata"]["refusal"] for r in routes)
        messages=sim["messages"]
        calls=[(c["function"]["name"],c["id"]) for m in messages if m["role"]=="assistant" and m.get("raw_data")
               for c in m["raw_data"]["choices"][0]["message"].get("tool_calls") or []]
        assert calls==[(c["name"],c["id"]) for c in trace["dispatches"]]
        errors={m["id"] for m in messages if m["role"]=="tool" and m.get("error")}
        assert all(c["id"] in errors for c in trace["dispatches"] if c["status"]!="ok")
        row=dict(id=eid,domain=dom,single=int(base["reward"]),mas=int(mas["reward"]),
                 single_end=base["reason"],mas_end=mas["reason"],routes=len(routes),
                 switches=sum(a!=b for a,b in zip(workers,workers[1:])),roles=len(set(workers)),
                 wrong_role_domain=sum(c.partition("_")[0]!=dom for c in workers),
                 outside_mask=sum(len(r.get("outside_mask",[])) for r in routes),
                 stop=int(choices[-1]=="STOP"),router_usd=sum(r["usage"]["cost_usd"] for r in routes),
                 router_tokens=sum(r["usage"]["input_tokens"]+r["usage"]["output_tokens"] for r in routes),
                 router_attempts=sum(r["attempts"] for r in routes))
        for key,x in (("single",base),("mas",mas)):
            for field in ("wrong_domain","invalid","tool_errors","elapsed"):
                row[key+"_"+field]=x[field]
            row[key+"_worker_calls"]=x["worker"]["calls"]
            row[key+"_worker_tokens"]=x["worker"]["tokens"]
            row[key+"_caller_usd"]=x["caller"]["usd"]
            row[key+"_judge_usd"]=sum(j["usd"] for j in x["judge"])
        rows.append(row)
    return rows


def summarize(rows):
    result={}
    for dom in ("airline","retail","telecom","all"):
        part=[r for r in rows if dom in ("all",r["domain"])]
        summary={k:sum(r[k] for r in part) for k in part[0] if isinstance(part[0][k],(float,int))}
        for name,x,y in (("wins",0,1),("losses",1,0),("both",1,1),("neither",0,0)):
            summary[name]=[r["id"] for r in part if (r["single"],r["mas"])==(x,y)]
        w,l=len(summary["wins"]),len(summary["losses"])
        summary.update(n=len(part),delta_pp=100*(w-l)/len(part),termination=Counter(r["mas_end"] for r in part),
                       multi_role_tasks=sum(r["roles"]>1 for r in part),
                       wrong_domain_tasks=sum(r["wrong_role_domain"]>0 for r in part),
                       mcnemar_exact=min(1,2*sum(comb(w+l,i) for i in range(min(w,l)+1))/2**(w+l)))
        result[dom]=summary
    return result


if __name__=="__main__":
    rows=audit()
    stats=summarize(rows)
    with (OUT/"paired.csv").open("w",encoding="utf8",newline="") as f:
        writer=csv.DictWriter(f,fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    (OUT/"paired.json").write_text(json.dumps(stats,indent=2),encoding="utf8")
    print(stats["all"])
