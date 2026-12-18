"""Frozen Dual pilot. No paid calls unless --run. Keep a reserve for in-flight work."""
import argparse,json,os,time,urllib.request
from concurrent.futures import ProcessPoolExecutor,wait,FIRST_COMPLETED
from dataclasses import asdict
from pathlib import Path
from unittest.mock import patch
import run_tau2_global_v3 as ref
from run_tau2_global_v3 import s,v3
from routerlab import tau2_jev_litemas as core

OUT=s.OUT.parent/"jev-litemas-core-qwen35-2b-pilot54-s42"
LIMIT=0.52
RESERVE=0.16
SECONDS=3450

def play(job):
    summarize=s.summarize
    def account(sim,dispatches,grading,mode):
        trace=s.read(OUT/mode/job[1]/"trajectory.json")
        extra=[r["proposal"] for r in trace["routes"] if "proposal" in r and r["outcome"]!="executed"]
        return summarize(dict(sim,messages=sim["messages"]+extra),dispatches,grading,mode)
    with patch.object(ref,"OUT",OUT),patch.object(v3,"attach",core.attach),patch.object(s,"summarize",account):
        return ref.play(job)

def prepare():
    p,jobs=ref.protocol_and_jobs()
    if p!=s.read(ref.OUT/"protocol.json") or len(jobs)!=54:
        raise ValueError("V3 protocol drift")
    if not core.WRITES<={t.name for t in s.bundles("dual")[1]}:
        raise ValueError("Write catalog")
    p.update(version="Jev-LiteMAS-Core-1",decision=asdict(core.ROUTE),screen=asdict(core.SCREEN),
             writes=sorted(core.WRITES),reviewer=core.REVIEWER,review_prompt=core.REVIEW,
             max_revisions=core.MAX_REVISIONS,review_provider="Together")
    p["profiles"]={k:p["profiles"][k] for k,_ in core.ROLES}
    for file in (__file__,core.__file__,core.old.__file__,core.rich.__file__):
        path=Path(file).resolve()
        p["sources"][path.relative_to(s.ROOT).as_posix()]=s.digest(path)
    return json.loads(json.dumps(p)),jobs

def balance():
    req=urllib.request.Request("https://openrouter.ai/api/v1/credits",
            headers={"Authorization":"Bearer "+os.environ["OPENROUTER_API_KEY"]})
    with urllib.request.urlopen(req,timeout=12) as response:
        data=json.load(response)["data"]
    return data["total_credits"]-data["total_usage"]

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--run",action="store_true")
    parser.add_argument("--jobs",type=int,choices=range(1,6),default=5)
    args=parser.parse_args()
    for p in (s.ROOT/".env",s.ROOT.parent/".env"):
        s.load_dotenv(p,override=False)
    config,jobs=prepare()
    target=OUT/"protocol.json"
    if target.exists() and s.read(target)!=config:
        raise ValueError("Incompatible protocol")
    pending=[j for j in jobs if not (OUT/"dual"/j[1]/"result.json").exists()]
    print("Core",len(pending),"pending",flush=True)
    if not pending or not args.run:return 0
    if not all(os.getenv(k) for k in ("MODAL_PROXY_TOKEN","OPENROUTER_API_KEY")):
        raise ValueError("Missing credentials")
    bpath=OUT/"budget.json"
    start=balance()
    guard=s.read(bpath) if bpath.exists() else dict(initial=start,charged_seconds=0,measurements=[])
    floor=max(RESERVE,guard["initial"]-LIMIT)
    if start<=floor or guard["charged_seconds"]>=SECONDS:raise RuntimeError("Budget reserve")
    if not target.exists():s.save(target,config)
    begin=time.monotonic()
    initial=guard["charged_seconds"]
    active={}
    failures=0
    last=-100
    available=start
    with ProcessPoolExecutor(max_workers=args.jobs) as pool:
        while active or pending:
            elapsed=time.monotonic()-begin
            guard["charged_seconds"]=initial+elapsed
            if elapsed-last>=30:
                try:available=balance()
                except OSError:
                    print("credit check failed, pause",flush=True)
                    available=0
                last=elapsed
                guard["measurements"].append([round(time.time()),available])
                print("balance",round(available,5),"seconds",round(guard["charged_seconds"]),flush=True)
            s.save(bpath,guard)
            while (pending and len(active)<args.jobs and failures<3 and
                   available>floor and guard["charged_seconds"]<SECONDS):
                job=pending.pop(0)
                active[pool.submit(play,job)]=job[1]
            if not active:break
            for future in wait(active,timeout=15,return_when=FIRST_COMPLETED).done:
                active.pop(future)
                values=future.result()
                print(*values,flush=True)
                failures+=values[1] is None
    guard["charged_seconds"]=initial+time.monotonic()-begin
    guard["measurements"].append([round(time.time()),balance()])
    s.save(bpath,guard)
    ref.v1.frozen()
    rows=[s.read(f) for f in (OUT/"dual").glob("*/result.json")]
    print("scored",len(rows),"pass",sum(r["reward"] for r in rows),"credit delta",
          guard["initial"]-guard["measurements"][-1][1],flush=True)
    return int(len(rows)!=54)
if __name__=="__main__":raise SystemExit(main())
