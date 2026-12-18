"""Paired off-policy diagnostics on all 55 historical draft states. No Modal calls."""
import argparse,os,time
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
from run_tau2_jev_litemas import OUT,s,core,balance
BASE=OUT.parent/"mammoth-v32-qwen35-2b-pilot54-s42"
DEST=OUT/"probe55"

def prepare():
    cfg=s.read(OUT/"protocol.json")
    assert s.read(BASE/"protocol.json")["paired"]==cfg["paired"]
    policy=s.bundles("dual")[0]
    for eid in cfg["paired"]["order"]:
        t=s.read(BASE/"dual"/eid/"trajectory.json")
        results={m["id"]:m for m in t["simulation"]["messages"] if m["role"]=="tool"}
        for i,r in enumerate(t["routes"]):
            if "proposal" not in r:continue
            calls=r["proposal"]["tool_calls"]
            actor=r["choice"]
            dom=actor.split("_")[0]
            raw=r["state"]
            assert all(int(e["ref"][1:])<r["at"] for e in raw["public_events"])
            event=dict(author=actor,calls=[dict(name=c["name"],args=c["arguments"]) for c in calls])
            evidence=dict(remaining_native_steps=raw["remaining_native_steps"],previous_specialist=actor,
                          public_events=raw["public_events"],policy=policy.split(f"<{dom}>\n",1)[1].split(f"\n</{dom}>",1)[0],
                          unexecuted_proposal=event)
            errors=[results[c["id"]]["content"] for c in calls if results[c["id"]].get("error")]
            yield f"{eid}-{i+1}",evidence,errors

def process(j):
    key,evidence,_=j
    path=DEST/(key+".json")
    data=s.read(path) if path.exists() else {}
    if "screen" not in data:
        _,adapter=core.base.build_decision_adapter(core.d.ROUTER,contract=core.SCREEN)
        data["screen"]=core.decision(adapter,evidence)
        s.save(path,data)
    assert evidence==data["screen"]["state"]
    if "review" not in data:
        reply=core.review(evidence)
        data["review"]=core.parse(reply.content)
        data["raw"]=reply.model_dump(mode="json")
        s.save(path,data)
    return data["screen"]["usage"]["cost_usd"]+data["raw"]["raw_data"]["usage"]["cost"]

def main():
    arg=argparse.ArgumentParser()
    arg.add_argument("--run",action="store_true")
    run=arg.parse_args().run
    for env in (s.ROOT/".env",s.ROOT.parent/".env"):s.load_dotenv(env,override=False)
    jobs=list(prepare())
    assert len(jobs)==55 and sum(bool(e) for _,_,e in jobs)==3
    print("historical candidates",len(jobs),flush=True)
    if not run:return
    if balance()<0.32:raise RuntimeError("Reserve for native run")
    DEST.mkdir(parents=True,exist_ok=True)
    ledger=[]
    cost=0
    with ThreadPoolExecutor(max_workers=2) as pool:
        for i in range(0,len(jobs),4):
            if cost>0.075:break
            batch=jobs[i:i+4]
            cost+=sum(pool.map(process,batch))
            for key,_,errors in batch:
                data=s.read(DEST/(key+".json"))
                ledger.append(dict(key=key,tool_errors=errors,screen=data["screen"]["choice"],**data["review"]))
            print(len(ledger),round(cost,6),flush=True)
            s.save(OUT/"probe55_summary.json",dict(n=len(ledger),usd=cost,rows=ledger))
if __name__=="__main__":main()
