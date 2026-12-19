"""Offline matched audit of native Global200 traces. No API calls."""
import csv
import json
import math
import random
from collections import Counter
from statistics import median
from unittest.mock import patch
import audit_tau2_jev_litemas as old
from audit_tau2_feedback import events

ROOT = old.BASE/"global200-l4-s42"
ARMS = ("single","prerequisite")
read = old.read


def episode(a, e, config):
    folder = ROOT/a/"dual"/e
    t = read(folder/"trajectory.json")
    r = read(folder/"result.json")
    sim = t["simulation"]
    assert sim["termination_reason"] == r["reason"]
    assert r["reward"] in (0,1)
    assert t["domain"] == e.partition("-")[0]
    assert r["caller"]["providers"] == ["Together"]
    assert r["caller"]["models"] == [config["paired"]["caller"]]
    if r["worker"]["calls"]:
        assert r["worker"]["models"] == [config["paired"]["worker"]]
    assert ("routes" in t)==(a=="prerequisite")
    key = "single" if a=="single" else "core"
    with patch.dict(old.ARMS,{key:ROOT/a}):
        x = old.stat(e,key,config,[])
    tool = [bool(m.get("error")) for m in sim["messages"] if m["role"]=="tool" and m["requestor"]=="assistant"]
    consecutive = sum(i and j for i,j in zip(tool,tool[1:]))
    routes = t.get("routes",[])
    roles = {z["choice"] for z in routes if z["choice"]!="STOP"}
    repair = events(t,True) if routes else []
    x.update(elapsed=sim["duration"],clean_pass=int(x["score"] and not x["with_error"]),
             consecutive=consecutive,chain=int(consecutive>0),multiple_experts=int(len(roles)>1),
             reviewed=int(x["reviews"]>0),revised=int(any(z.get("review",{}).get("verdict")=="REVISE" for z in routes)),
             revise=sum(z.get("review",{}).get("verdict")=="REVISE" for z in routes),
             delivered=sum(z["received"] for z in repair),identical=sum(z["action"]=="identical" for z in repair),
             service_calls=x["worker_calls"]+x["routing"]+x["screens"]+x["reviews"],
             caller_calls=r["caller"]["calls"],judge_missing=sum(j["usd"] is None for j in r["judge"]))
    return x,r["reason"]


def compare(rows,metric):
    diffs=[r["prerequisite_"+metric]-r["single_"+metric] for r in rows]
    up=sum(x>0 for x in diffs)
    down=sum(x<0 for x in diffs)
    n=up+down
    result=dict(up=up,down=down,delta=sum(diffs)/len(rows))
    if metric in ("score","clean_pass","with_error","chain","max_steps"):
        result["p_exact"]=min(1,2*sum(math.comb(n,j) for j in range(min(up,down)+1))/(2**n))
    if len(rows)==200:
        rng=random.Random(42)
        samples=sorted(sum(rng.choices(diffs,k=len(rows)))/len(rows) for _ in range(5000))
        result["ci95"]=[samples[125],samples[-126]]
    return result


def main():
    protocol=read(ROOT/"protocol.json")
    manifest=protocol["manifest"]
    assert manifest==read(old.ROOT/"manifests/tau2_global200_s42.json")
    entries=manifest["episodes"]
    assert len(entries)==len({(x["domain"],x["canonical_task_id"]) for x in entries})==200
    config=dict(protocol["mas"],paired={**protocol["paired"],"domains":{
        dom:dict(manifest=dict(episodes=[x for x in entries if x["domain"]==dom])) for dom in manifest["counts"]}})
    allrows=[]
    paired=[]
    for item in entries:
        e=item["episode_id"]
        row={"id":e,"domain":item["domain"]}
        for arm in ARMS:
            if not (ROOT/arm/"dual"/e/"result.json").exists():
                continue
            x,reason=episode(arm,e,config)
            row[arm+"_reason"]=reason
            row.update({arm+"_"+k:v for k,v in x.items()})
            allrows.append((arm,e,x))
        if all(a+"_score" in row for a in ARMS):
            paired.append(row)
    print("scored",Counter(a for a,_,_ in allrows),"pairs",len(paired))
    if not paired:
        return
    result={}
    for dom in ["all",*manifest["counts"],"both_pass"]:
        rows=[r for r in paired if r["domain"]==dom or dom=="all" or
              (dom=="both_pass" and all(r[a+"_score"] for a in ARMS))]
        if not rows:
            continue
        group=result[dom]={"n":len(rows)}
        for a in ARMS:
            totals={k:sum(r[a+"_"+k] for r in rows) for k in allrows[0][2]}
            totals["median_seconds"]=median(r[a+"_elapsed"] for r in rows)
            totals["reason"]=dict(Counter(r[a+"_reason"] for r in rows))
            group[a]=totals
            print(dom,a,len(rows),"pass",totals["score"],"clean",totals["clean_pass"],"errors",totals["agent_errors"],"/",totals["tools"],"USD",round(totals["api_usd"],5))
        group["differences"]={k:compare(rows,k) for k in
          ("score","clean_pass","with_error","chain","max_steps","agent_errors","non_domain_errors","tools","service_tokens","service_calls","api_usd","elapsed")}
    if len(paired)==200:
        assert len(allrows)==400
        (ROOT/"summary.json").write_text(json.dumps(result,indent=2),encoding="utf8")
        with (ROOT/"matched.csv").open("w",encoding="utf8",newline="") as f:
            writer=csv.DictWriter(f,list(paired[0]))
            writer.writeheader()
            writer.writerows(paired)


if __name__=="__main__":
    main()
