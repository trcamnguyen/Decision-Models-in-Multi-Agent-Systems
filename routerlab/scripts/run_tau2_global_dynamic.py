"""Global Dynamic MAS, paired with frozen Single Dual. Defaults to offline preflight."""
import argparse
from concurrent.futures import ProcessPoolExecutor, wait, FIRST_COMPLETED
from dataclasses import asdict
from datetime import datetime, timezone
import json
import os
from pathlib import Path
from unittest.mock import patch

import run_tau2_global_single as s
from routerlab import tau2_dynamic as d, decision_models
from routerlab.telecom import state, contracts

LOCK=s.ROOT/"manifests/tau2_global_single_dual_frozen_s42.json"
LOCK_HASH="3bb897f4d18e838f602dbd7f5de815a8f8411caf696533f7fe012d6b631c3efe"
OUT=s.OUT.parent/"jev-qwen35-2b-pilot54-s42"


def frozen():
    if s.digest(LOCK)!=LOCK_HASH:
        raise ValueError("Changed baseline lock")
    lock=s.read(LOCK)
    for path,sha in lock["sha256"].items():
        if s.digest(s.ROOT/path)!=sha:
            raise ValueError(f"Changed baseline file {path}")
    return lock


def play(job):
    # Run the exact frozen Single I/O, retry and scoring path in an isolated
    # process. Bind only the actor, output root and checkpoint telemetry.
    original_attach,save=s.g.attach,s.save
    agent=None
    def attach(obj,dom,mode,bundle):
        nonlocal agent
        obj=d.attach(original_attach(obj,dom,mode,bundle),bundle)
        agent=obj.agent
        return obj

    def persist(path,record):
        if not path.is_relative_to(OUT):
            raise RuntimeError("Output outside MAS run")
        if agent and path.name!="result.json":
            record["routes"]=agent.routes
        save(path,record)

    with patch.object(s,"OUT",OUT), patch.object(s.g,"attach",attach), patch.object(s,"save",persist):
        return s.play(job)


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--run",action="store_true")
    p.add_argument("--jobs",type=int,choices=range(1,6),default=5)
    args=p.parse_args()
    for path in (s.ROOT/".env",s.ROOT.parent/".env"):
        s.load_dotenv(path,override=False)
    lock=frozen()
    protocol,plan=s.prepare()
    if protocol!=s.read(s.OUT/"protocol_context_handling.json") or list(lock["scores"])!=protocol["order"]:
        raise ValueError("Mismatched pilot protocol")
    profiles=d.pool(s.bundles("dual"))
    run=dict(baseline_sha256=LOCK_HASH,paired=protocol,mode="dual",router=asdict(d.ROUTER),
             decision=asdict(d.CONTRACT),profiles={r:[p,[t.name for t in tools]] for r,(p,tools) in profiles.items()},
             sources={Path(f).name:s.digest(Path(f)) for f in [__file__,d.__file__,decision_models.__file__,contracts.__file__,state.__file__]})
    run=json.loads(json.dumps(run))
    target=OUT/"protocol.json"
    if target.exists() and s.read(target)!=run:
        raise ValueError("Refusing to mix protocols")
    pending=[j for j in plan["dual"] if not (OUT/"dual"/j[1]/"result.json").exists()]
    print("verified",len(lock["sha256"]),"frozen files,",len(profiles),"roles, pending",len(pending),flush=True)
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
            for future in wait(active,return_when=FIRST_COMPLETED).done:
                active.pop(future)
                values=future.result()
                print(datetime.now(timezone.utc).isoformat(),*values,flush=True)
                failures+=values[1] is None
    frozen()
    rows=[s.read(f) for f in (OUT/"dual").glob("*/result.json")]
    print("scored",len(rows),"pass",sum(r["reward"] for r in rows))
    return int(len(rows)!=54)


if __name__=="__main__":
    raise SystemExit(main())
