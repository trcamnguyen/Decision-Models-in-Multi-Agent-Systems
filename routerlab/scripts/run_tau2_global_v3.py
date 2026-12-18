"""Run only V3 Dual Pilot54. No API calls without --run."""
import argparse
from concurrent.futures import ProcessPoolExecutor, wait, FIRST_COMPLETED
from dataclasses import asdict
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import time
from unittest.mock import patch

import run_tau2_global_dynamic as v1
from run_tau2_global_dynamic import s,d
from routerlab import tau2_dynamic_v3 as v3
from litellm.exceptions import RateLimitError, ServiceUnavailableError, APIConnectionError, InternalServerError
from tau2.utils import llm_utils

V2=s.OUT.parent/"jev-v2-qwen35-2b-pilot54-s42"
OUT=s.OUT.parent/"jev-v3-qwen35-2b-pilot54-s42"


def play(job):
    mode,eid,*_=job
    if mode!="dual" or (OUT/mode/eid/"result.json").exists():
        raise ValueError("Only unscored Dual episodes")
    original,save,summarize=s.g.attach,s.save,s.summarize
    generate=llm_utils.completion
    actor=None

    def attach(obj,dom,mode,bundle):
        nonlocal actor
        obj=v3.attach(original(obj,dom,mode,bundle),bundle)
        actor=obj.agent
        return obj

    def persist(path,record):
        if not path.is_relative_to(OUT/mode/eid):
            raise RuntimeError("Unexpected V3 path")
        if actor is not None and path.name!="result.json":
            record["routes"]=actor.routes
        save(path,record)

    def completion(*args,**kwargs):
        for attempt in range(6):
            try:
                return generate(*args,**kwargs)
            except (RateLimitError,ServiceUnavailableError,APIConnectionError,InternalServerError) as exc:
                if attempt==5:
                    raise
                pause=min(40,5*2**attempt)+os.getpid()%4
                event=dict(id=eid,attempt=attempt+1,model=kwargs.get("model"),wait=pause,kind=type(exc).__name__)
                save(OUT/mode/eid/f"transport-{time.time_ns()}.json",event)
                print("transport",eid,event["kind"],pause,flush=True)
                time.sleep(pause)

    def measure(sim,dispatches,grading,mode):
        # Cost accounting only, after native scoring. The judge never sees notes.
        trace=s.read(OUT/mode/eid/"trajectory.json")
        private=[r["private_reply"] for r in trace["routes"] if "private_reply" in r]
        combined=sim["messages"]+private
        if any(m["role"]=="assistant" and m.get("raw_data") for m in combined):
            result=summarize(dict(sim,messages=combined),dispatches,grading,mode)
        else:
            # JEV can exercise STOP before the first worker.
            calls=[m["raw_data"] for m in combined if m["role"]=="user" and m.get("raw_data")]
            if dispatches or not calls or any(x["provider"]!="Together" or x["model"]!=s.CALLER for x in calls):
                raise ValueError("Unexpected empty trajectory")
            caller=dict(calls=len(calls),models=[s.CALLER],providers=["Together"],
                        tokens=sum(c["usage"]["total_tokens"] for c in calls),
                        usd=sum(c["usage"]["cost"] for c in calls))
            result=dict(reward=sim["reward_info"]["reward"],reason=sim["termination_reason"],judge=grading,
                        worker=dict(calls=0,models=[],providers=[],tokens=0,usd=None),caller=caller,
                        wrong_domain=0,invalid=0,tool_errors=sum(bool(m.get("error")) for m in combined))
        result["internal_calls"]=len(private)
        return result

    with patch.object(s,"OUT",OUT),patch.object(s.g,"attach",attach),patch.object(s,"save",persist), \
         patch.object(s,"summarize",measure),patch.object(llm_utils,"completion",completion):
        return s.play(job)


def protocol_and_jobs():
    lock=v1.frozen()
    protocol,plan=s.prepare()
    jobs=plan["dual"]
    ids=[j[1] for j in jobs]
    if len(set(ids))!=54 or ids!=list(lock["scores"]) or ids!=protocol["order"]:
        raise ValueError("Wrong cohort or order")
    if protocol!=s.read(s.OUT/"protocol_context_handling.json"):
        raise ValueError("Single mismatch")
    refs={}
    for root,sub in ((v1.OUT,"dual"),(V2,"shared/dual")):
        if s.read(root/"protocol.json")["paired"]!=protocol:
            raise ValueError("Unpaired reference")
        for f in [root/"protocol.json"]+[root/sub/e/n for e in ids for n in ("result.json","trajectory.json")]:
            refs[f.relative_to(s.ROOT).as_posix()]=s.digest(f)
    profiles=v3.profiles(s.bundles("dual"))
    files=[__file__,v1.__file__,v3.__file__,d.__file__,v1.decision_models.__file__,
           v1.contracts.__file__,v1.state.__file__]
    frozen=dict(baseline_sha256=v1.LOCK_HASH,paired=protocol,mode="dual",router=asdict(d.ROUTER),
                decision=asdict(v3.CONTRACT),references=refs,
                profiles={r:[p,[t.name for t in ts]] for r,(p,ts) in profiles.items()},
                sources={Path(f).resolve().relative_to(s.ROOT).as_posix():s.digest(Path(f)) for f in files},
                budget=dict(max_steps=150,max_errors=10,timeout=900,internal_step_cost=1))
    return json.loads(json.dumps(frozen)),jobs


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--run",action="store_true")
    p.add_argument("--jobs",type=int,choices=range(1,6),default=5)
    args=p.parse_args()
    for path in (s.ROOT/".env",s.ROOT.parent/".env"):
        s.load_dotenv(path,override=False)
    run,jobs=protocol_and_jobs()
    target=OUT/"protocol.json"
    if target.exists() and s.read(target)!=run:
        raise ValueError("Incompatible V3 protocol")
    pending=[j for j in jobs if not (OUT/"dual"/j[1]/"result.json").exists()]
    print("V3 only, 54 matched,",len(pending),"unscored",flush=True)
    if not args.run:
        return 0
    if not all(os.getenv(k) for k in ("MODAL_PROXY_TOKEN","OPENROUTER_API_KEY")):
        raise ValueError("Missing credentials")
    if not target.exists():
        s.save(target,run)
    active={}
    failures=0
    with ProcessPoolExecutor(max_workers=args.jobs) as pool:
        while active or pending:
            while pending and len(active)<args.jobs and failures<3:
                job=pending.pop(0)
                active[pool.submit(play,job)]=job[1]
            if not active:
                break
            for f in wait(active,return_when=FIRST_COMPLETED).done:
                active.pop(f)
                values=f.result()
                print(datetime.now(timezone.utc).isoformat(),*values,flush=True)
                failures+=values[1] is None
    v1.frozen()
    rows=[s.read(f) for f in (OUT/"dual").glob("*/result.json")]
    print("scored",len(rows),"pass",sum(r["reward"] for r in rows))
    return int(len(rows)!=54 or failures>0)


if __name__=="__main__":
    raise SystemExit(main())
