"""Offline paired native scores and write-level evidence. Run with Python -B."""
import csv,hashlib,json,math,statistics
from collections import Counter
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
BASE=ROOT/"runs/tau2_global"
OUT=BASE/"jev-litemas-core-qwen35-2b-pilot54-s42"
ARMS=dict(single=BASE/"single-qwen35-2b-pilot54-s42",v31=BASE/"mammoth-v31-qwen35-2b-pilot54-s42",
          v32=BASE/"mammoth-v32-qwen35-2b-pilot54-s42",core=OUT)

def read(p):
    return json.loads(p.read_text(encoding="utf8"))

def digest(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()

def save(name,data):
    (OUT/name).write_text(json.dumps(data,indent=2,ensure_ascii=False),encoding="utf8")

def stat(task,arm,config,details):
    folder=ARMS[arm]/"dual"/task
    t=read(folder/"trajectory.json")
    r=read(folder/"result.json")
    assert r["id"]==task==t["id"] and r["mode"]==t["mode"]=="dual"
    sim=t["simulation"]
    assert sim["seed"]==42
    domain=task.split("-")[0]
    lookup=config["paired"]["domains"][domain]["manifest"]["episodes"]
    assert sim["task_id"]==next(e["canonical_task_id"] for e in lookup if e["episode_id"]==task)
    msgs=sim["messages"]
    tools=[m for m in msgs if m["role"]=="tool" and m["requestor"]=="assistant"]
    errors=sum(bool(m.get("error")) for m in tools)
    routes=t.get("routes",[])
    normal=[x for x in routes if "usage" in x]
    checks=[x["screen"] for x in routes if "screen" in x]
    reviews=[x["review_raw"]["raw_data"] for x in routes if "review_raw" in x]
    drafts=[x for x in routes if "proposal" in x]
    res=dict(score=int(r["reward"]),agent_errors=errors,with_error=int(errors>0),tools=len(tools),
             wrong_domain=r["wrong_domain"],invalid=r["invalid"],worker_calls=r["worker"]["calls"],
             worker_tokens=r["worker"]["tokens"],user_tokens=r["caller"]["tokens"],
             caller_usd=r["caller"]["usd"],judge_usd=sum(v["usd"] or 0 for v in r["judge"]),
             routing=len(normal),screens=len(checks),drafts=len(drafts),reviews=len(reviews),
             repairs=sum("repair_of" in x for x in routes),stops=sum(x["choice"]=="STOP" for x in routes),
             elapsed=r["elapsed"])
    for k,seq in (("router",normal),("screen",checks)):
        res[k+"_usd"]=sum(x["usage"]["cost_usd"] for x in seq)
        res[k+"_tokens"]=sum(x["usage"]["input_tokens"]+x["usage"]["output_tokens"] for x in seq)
    res["review_usd"]=sum(x["usage"]["cost"] for x in reviews)
    res["review_tokens"]=sum(x["usage"]["total_tokens"] for x in reviews)
    res["service_tokens"]=sum(res[k+"_tokens"] for k in ("router","worker","screen","review"))
    res["transferred"]=int(any("transfer_to_human" in c["name"] for c in t["dispatches"]))
    ids={c["id"] for m in msgs if m["role"]=="user" for c in m.get("tool_calls") or [] if c["name"]=="can_send_mms"}
    observed=[m["content"] for m in msgs if m["role"]=="tool" and m["id"] in ids]
    res["mms_checked"]=int(bool(observed))
    res["mms_success"]=int(bool(observed) and "can send MMS messages" in observed[-1])
    res["max_steps"]=int(r["reason"]=="max_steps")
    res["non_domain_errors"]=errors-r["wrong_domain"]
    res["api_usd"]=sum(res[k+"_usd"] for k in ("router","screen","review","caller","judge"))
    if arm!="core":return res
    assert r["caller"]["providers"]==["Together"]
    assert len(drafts)==len(checks)
    assert all(x["model"]==config["reviewer"] and x["provider"]=="Together" for x in reviews)
    assert all(x["choice"] in ("airline_executor","retail_executor","telecom_executor","STOP") for x in routes)
    assert res["worker_calls"]==len(routes)-res["stops"]
    executed={x["id"] for x in t["dispatches"]}
    raw_calls=[c for m in msgs if m["role"]=="assistant" for c in m.get("tool_calls") or []]
    for x in normal+checks:
        assert not x["metadata"].get("refusal") and not x["metadata"].get("input_truncated")
        assert not set(x["state"]).intersection({"reward","task_id","evaluation_criteria","user_scenario"})
    for i,x in enumerate(routes,1):
        if "repair_of" in x:
            before=routes[x["repair_of"]-1]
            assert before["outcome"]=="returned" and before["choice"]==x["choice"]
            assert before["review"]["feedback"]==x["received"]["feedback"]
        if "proposal" not in x:continue
        a=x["proposal"]["tool_calls"]
        gate=x["screen"]["choice"]
        calls=[dict(name=c["name"],args=c["arguments"]) for c in a]
        assert calls==x["screen"]["state"]["unexecuted_proposal"]["calls"]
        verdict=x.get("review",{}).get("verdict")
        status=x["outcome"]
        if status!="pending":
            assert (gate=="ESCALATE")==bool(verdict)
            assert (status=="executed")==bool(gate=="PASS" or verdict=="ACCEPT")
        if status=="executed":
            assert all(c["id"] in executed and any(p["id"]==c["id"] and p["arguments"]==c["arguments"] for p in raw_calls) for c in a)
        else:
            assert all(c["id"] not in executed for c in a)
        doc=dict(task=task,route=i,proposal=calls,screen=gate,review=x.get("review"),status=status,
                 errors=[m["content"][:480] for m in tools if m["id"] in {c["id"] for c in a} and m["error"]])
        if status=="returned" and i<len(routes):
            after=routes[i]
            assert after["repair_of"]==i
            doc["next"]=after.get("screen",{}).get("state",{}).get("unexecuted_proposal",{}).get("calls")
            if doc["next"] is None:
                doc["next"]="non-write"
        details.append(doc)
    return res

def paired(rows,k):
    wins=[r["id"] for r in rows if r["core"]>r[k]]
    losses=[r["id"] for r in rows if r["core"]<r[k]]
    m=len(wins)+len(losses)
    return dict(wins=wins,losses=losses,exact_p=min(1.,2*sum(math.comb(m,i) for i in range(min(len(wins),len(losses))+1))/2**m))

def check_probe():
    probe=read(OUT/"probe55_summary.json")
    seen=set()
    totals=Counter()
    cost=0
    for row in probe["rows"]:
        key=row["key"]
        assert key not in seen
        seen.add(key)
        name,i=key.rsplit("-",1)
        source=read(ARMS["v32"]/"dual"/name/"trajectory.json")
        draft=source["routes"][int(i)-1]
        test=read(OUT/"probe55"/(key+".json"))
        evidence=test["screen"]["state"]
        assert evidence["public_events"]==draft["state"]["public_events"]
        assert evidence["unexecuted_proposal"]["calls"]==[dict(name=c["name"],args=c["arguments"])
                       for c in draft["proposal"]["tool_calls"]]
        assert row["screen"]==test["screen"]["choice"] and row["verdict"]==test["review"]["verdict"]
        ids={c["id"] for c in draft["proposal"]["tool_calls"]}
        assert row["tool_errors"]==[m["content"] for m in source["simulation"]["messages"]
                       if m["role"]=="tool" and m["id"] in ids and m.get("error")]
        totals[("error" if row["tool_errors"] else "no_error")+"_"+row["screen"]+"_"+row["verdict"]]+=1
        cost+=test["screen"]["usage"]["cost_usd"]+test["raw"]["raw_data"]["usage"]["cost"]
    assert len(seen)==probe["n"]==55 and abs(cost-probe["usd"])<1e-7
    return dict(counts=dict(totals),api_usd=cost)

def main():
    cfg=read(OUT/"protocol.json")
    lock=ROOT/"manifests/tau2_global_single_dual_frozen_s42.json"
    assert digest(lock)==cfg["baseline_sha256"]
    for group in [cfg["sources"],cfg["references"],read(lock)["sha256"]]:
        for f,h in group.items():assert digest(ROOT/f)==h,f
    order=cfg["paired"]["order"]
    assert len(set(order))==len(order)==54 and list(read(lock)["scores"])==order
    assert {f.parent.name for f in OUT.glob("dual/*/result.json")}==set(order)
    stats={};rows=[];details=[]
    for arm in ARMS:
        stats[arm]={eid:stat(eid,arm,cfg,details) for eid in order}
    for eid in order:
        row=dict(id=eid,domain=eid.split("-")[0])
        for k in ARMS:
            row[k]=stats[k][eid]["score"]
            row.update({k+"_"+key:v for key,v in stats[k][eid].items() if key!="score"})
        rows.append(row)
    sums={}
    for k,values in stats.items():
        sums[k]={m:sum(v[m] for v in values.values()) for m in next(iter(values.values()))}
        sums[k]["median_seconds"]=statistics.median(v["elapsed"] for v in values.values())
        sums[k]["domains"]={dom:sum(r[k] for r in rows if r["domain"]==dom) for dom in ("airline","retail","telecom")}
    summary=dict(n=len(order),totals=sums,paired={k:paired(rows,k) for k in ARMS if k!="core"},
                 gates=dict(Counter(x["screen"] for x in details)),
                 verdicts=dict(Counter(x["review"]["verdict"] for x in details if x["review"])),
                 outcomes=dict(Counter(x["status"] for x in details)))
    summary["tool_error_free"]=paired([dict(id=r["id"],core=1-r["core_with_error"],
                single=1-r["single_with_error"]) for r in rows],"single")
    summary["unique_proposals"]=len({(x["task"],json.dumps(x["proposal"],sort_keys=True)) for x in details})
    summary["reviewed_tasks"]=sum(r["core_reviews"]>0 for r in rows)
    summary["probe55"]=check_probe()
    for f in OUT.glob("dual/*/rescore.json"):
        assert read(f)["trajectory_sha256"]==digest(f.with_name("trajectory.json"))
    summary["transport_retries"]=len(list(OUT.glob("dual/*/transport-*.json")))
    summary["errors"]=[dict(id=f.parent.name,stage=read(f)["stage"],kind=read(f)["kind"])
                       for f in sorted(OUT.glob("dual/*/error-*.json"))]
    save("summary.json",summary)
    save("draft_audit.json",details)
    group={}
    for x in details:
        if not x["review"] or x["review"]["verdict"]!="REVISE":continue
        v=group.setdefault(x["task"],Counter())
        v["requests"]+=1
        if x["status"]!="returned":v[x["status"]]+=1
        elif x.get("next")=="non-write":v["non_write"]+=1
        elif x.get("next")==x["proposal"]:v["identical"]+=1
        elif x.get("next"):v["changed_write"]+=1
        else:v["unresolved"]+=1
    save("repair_audit.json",group)
    with (OUT/"paired.csv").open("w",encoding="utf8",newline="") as f:
        w=csv.DictWriter(f,fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    print(json.dumps(summary,indent=2))
if __name__=="__main__":main()
