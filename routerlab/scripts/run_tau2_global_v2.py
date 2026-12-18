"""Run shared V2 and matched controls. Offline checks by default."""
import argparse
from concurrent.futures import ProcessPoolExecutor, wait, FIRST_COMPLETED
from dataclasses import asdict
from datetime import datetime, timezone
import json
import os
from pathlib import Path
from unittest.mock import patch

import run_tau2_global_dynamic as v1
from run_tau2_global_dynamic import s, d
from routerlab import tau2_dynamic_v2 as v2, tau2_evidence as ev

OUT=s.OUT.parent/"jev-v2-qwen35-2b-pilot54-s42"
WIDE={"airline-024","retail-036","retail-092","retail-104",
      *("telecom-"+n for n in "006 010 012 016 018 021 046 050".split())}


def play(arm,job):
    original,save=s.g.attach,s.save
    root=OUT/arm
    actor=None
    def attach(obj,dom,mode,bundle):
        nonlocal actor
        obj=v2.attach(original(obj,dom,mode,bundle),bundle,arm)
        actor=obj.agent
        return obj

    def persist(path,record):
        if not path.is_relative_to(root):
            raise RuntimeError("Path outside V2")
        record["arm"]=arm
        if actor is not None and path.name!="result.json":
            record["routes"]=actor.routes
        save(path,record)

    with patch.object(s,"OUT",root),patch.object(s.g,"attach",attach),patch.object(s,"save",persist):
        return s.play(job)


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--run",action="store_true")
    p.add_argument("--jobs",type=int,choices=range(1,6),default=5)
    p.add_argument("--arm",choices=(*v2.ARMS,"all"),default="all")
    args=p.parse_args()
    for path in (s.ROOT/".env",s.ROOT.parent/".env"):
        s.load_dotenv(path,override=False)
    lock=v1.frozen()
    protocol,plan=s.prepare()
    old=s.read(v1.OUT/"protocol.json")
    if protocol!=s.read(s.OUT/"protocol_context_handling.json") or protocol!=old["paired"]:
        raise ValueError("Pilot mismatch")
    pool=v2.profiles(s.bundles("dual"))
    profiles={r:[p,[t.name for t in tools]] for r,(p,tools) in pool.items()}
    if {r:profiles[r] for r in d.ROLES}!=old["profiles"] or not WIDE<=set(lock["scores"]):
        raise ValueError("Pool or stratum mismatch")
    files=[__file__,v1.__file__,v2.__file__,ev.__file__,d.__file__,v1.decision_models.__file__,
           v1.contracts.__file__,v1.state.__file__]
    refs=[v1.OUT/"protocol.json"]+[v1.OUT/"dual"/eid/f for eid in protocol["order"] for f in ("trajectory.json","result.json")]
    run=dict(baseline_sha256=v1.LOCK_HASH,paired=protocol,mode="dual",router=asdict(d.ROUTER),
             decision=asdict(v2.CONTRACT),continuation=asdict(v2.CONTINUE),profiles=profiles,wide=sorted(WIDE),
             sources={Path(f).name:s.digest(Path(f)) for f in files},
             v1={f.relative_to(v1.OUT).as_posix():s.digest(f) for f in refs})
    run=json.loads(json.dumps(run))
    target=OUT/"protocol.json"
    if target.exists() and s.read(target)!=run:
        raise ValueError("Refusing to mix protocols")
    pending=[]
    # Interleave arms on the preselected subset. Each simulation has its own
    # environment and model state. Control IDs are never passed to an agent.
    idx=0
    for job in plan["dual"]:
        arms=["shared"]
        if job[1] in WIDE:
            arms=list(v2.ARMS)
            arms=arms[idx%3:]+arms[:idx%3]
            idx+=1
        for arm in arms:
            if args.arm in (arm,"all") and not (OUT/arm/"dual"/job[1]/"result.json").exists():
                pending.append((arm,job))
    print("matched",len(lock["scores"]),len(WIDE),"pending",len(pending),flush=True)
    if not args.run:
        return 0
    if not all(os.getenv(k) for k in ("MODAL_PROXY_TOKEN","OPENROUTER_API_KEY")):
        raise ValueError("Missing credentials")
    if not target.exists():
        s.save(target,run)
    active={}
    failures=0
    with ProcessPoolExecutor(max_workers=args.jobs) as executor:
        while active or pending:
            while pending and len(active)<args.jobs and failures<3:
                arm,job=pending.pop(0)
                active[executor.submit(play,arm,job)]=arm
            if not active:
                break
            for f in wait(active,return_when=FIRST_COMPLETED).done:
                arm=active.pop(f)
                values=f.result()
                print(datetime.now(timezone.utc).isoformat(),arm,*values,flush=True)
                failures+=values[1] is None
    v1.frozen()
    for arm in v2.ARMS:
        rows=[s.read(f) for f in (OUT/arm/"dual").glob("*/result.json")]
        print(arm,len(rows),sum(r["reward"] for r in rows))
    return int(bool(failures or pending))


if __name__=="__main__":
    raise SystemExit(main())
