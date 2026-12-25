"""Six scheduled cells, same ts-review-1 transport, shared SQLite meter and native limits."""
import argparse
from concurrent.futures import ProcessPoolExecutor, wait, FIRST_COMPLETED
import multiprocessing
import os
from pathlib import Path
import socket
import sys
from types import SimpleNamespace
from unittest.mock import patch

import run_ts_review1 as base
from run_ts_review1 import ROOT, p, f
from rq2_m1_v1 import endpoints

RUN = "ts_complete_s42"
OUT = ROOT/"runs/litemas_v2_1"/RUN
SEAL = ROOT/"configs/litemas/ts_complete_s42.json"
REPORT = ROOT/"reports/ts_complete_s42"
CAP = 1.65
N = 8
ORDER = ("M1", "Fixed", "Random", "M3")
ARMS = {("M1","jev"), ("M1","gemini"), ("Fixed",""), ("Random",""),
        ("M3","jev"), ("M3","nemotron")}


def protocol():
    if not __debug__ or p.FLOOR != .16:
        raise RuntimeError("Requires assertions and original balance floor")
    original = base.verify()
    ids = p.splits()["test"]
    jobs = [dict(run=RUN, benchmark="toolsandbox", method=m, router=r, task=u,
                 seed=42, phase="main", split="test")
            for method in ORDER for u,m,r in f.schedule("toolsandbox",ids)
            if m == method and (m,r) in ARMS]
    assert len(jobs) == len(set((x["task"],x["method"],x["router"]) for x in jobs)) == 438
    assert {x["task"] for x in jobs} == ids
    files = {q.name:p.sha(q.read_bytes()) for q in
             (Path(__file__),ROOT/"scripts/rq2_m1_v1.py",ROOT/"scripts/rq2_m1.py")}
    return dict(queue=jobs, parent=p.sha(base.SEAL.read_bytes()), base=original["files"],
                files=files, workers=N, floor=p.FLOOR, reserve=p.RESERVE, limit=CAP,
                endpoint="https://openrouter.ai/api/v1/decisions")


def unit(ctx,task,send,*,scenarios,gates=None):
    m,r = ctx["method"],ctx["router"]
    if ((m,r) not in ARMS or ctx["seed"]!=42 or ctx["run"]!=RUN or ctx["split"]!="test"
            or ctx["task"]!=task["task_id"] or ctx["phase"] not in ("main","offline")):
        raise ValueError("Unexpected cell")
    with patch.object(f.controller,"REVIEW",f.REVIEW if m=="M3" else f.BASE):
        result, ledger, replies = f.turns._with_turns(ctx,task,send,scenarios=scenarios,
                                                     gates=gates,runner=f._base)
    t=result[0]
    assert t["dialogue_adapter"]==f.turns.VERSION
    t["dialogue_adapter"]="ts-user-turn-1"
    fw=t["framework"]
    fw["reviewer_version"]=f.VERSION if m=="M3" else None
    assert not fw.get("sr") and not fw.get("sr_requests")
    if m!="M3":
        assert not fw.get("reviews") and not fw.get("checks")
    if m in ("M1","M3"):
        assert all(bool(d.get("progress"))==(m=="M3") for d in fw["decisions"])
    assert len(t["simulator_turns"])<=4
    assert all(len(s.get("executor",{}).get("tool_calls",[]))<=7 for s in t["trajectory"])
    f.journal.events(t)
    return result, ledger, replies


def init(gates):
    endpoints()
    base.OUT=OUT
    base.f=SimpleNamespace(systems=f.systems, TEST=f.TEST, unit=unit)
    base.init(gates)
    def denied(response, *args, **kwargs):
        if response.status_code==403:
            try:
                msg=str(response.json()["error"]["message"])
                print("403", "regional unavailability" if "region" in msg.lower() else "denied", flush=True)
            except Exception:
                print("403 denied",flush=True)
    base.billing.SESSION.hooks["response"].append(denied)


def preflight(plan):
    from check_ts_review1 import Fixture, assess
    class Driver(Fixture):
        def __call__(self,url,body,headers,timeout):
            resp=super().__call__(url,body,headers,timeout)
            if "screen" in body.get("questions",{}) and not self.reviews:
                resp["answers"]["screen"]["choice"]="ESCALATE"
            return resp
    real=socket.socket.connect
    def guard(sock,address):
        if not isinstance(address,tuple) or address[0] not in ("127.0.0.1","::1"):
            raise RuntimeError("Network disabled")
        return real(sock,address)
    endpoints()
    with patch.dict(os.environ,OPENROUTER_API_KEY="fixture"),patch.object(socket.socket,"connect",guard), \
            patch.object(p.ChatCompletion,"model_validate",classmethod(p.compatible)):
        scenarios,specs=p._prepare(f.systems.native_config(),f.TEST,None,offline=True)
        tasks={t["task_id"]:t for t in specs}
        seen=set()
        for c in plan["queue"]:
            if c["task"]!=min(tasks):
                continue
            ctx=dict(c,phase="offline")
            fixture=Driver(ctx)
            (t,e),ledger,replies=unit(ctx,tasks[c["task"]],fixture,scenarios=scenarios)
            assert len(ledger.attempts)==len(replies)==fixture.count and not ledger.failed
            assert t["termination_reason"] not in ("executor_error","invalid_router_output","simulator_error")
            assert fixture.reviews==int(c["method"]=="M3")
            assert sum(1 for b in fixture.bodies if b.get("messages") and
                       b["messages"][0]["content"]==f.REVIEW)==fixture.reviews
            assess(t,e["metrics"])
            seen.add((c["method"],c["router"]))
            print(c["method"],c["router"],t["termination_reason"],fixture.count,flush=True)
        assert seen==ARMS


def run(plan, resume):
    import msvcrt
    base.OUT=base.billing.OUT=OUT
    base.LIMIT=CAP
    p.load_dotenv(ROOT/".env")
    available=p.balance()
    if available < p.FLOOR+p.RESERVE:
        raise RuntimeError("Insufficient balance")
    print("Opening USD",available,flush=True)
    OUT.mkdir(parents=True,exist_ok=resume)
    with (OUT/"run.lock").open("a+b") as guard:
        guard.seek(0)
        msvcrt.locking(guard.fileno(),msvcrt.LK_NBLCK,1)
        sealed=dict(plan,cap=CAP,seal=p.sha(SEAL.read_bytes()))
        if not resume:
            base.save(OUT/"protocol.json",sealed)
            base.save(OUT/"opening.json",dict(balance=available))
            base.initialize(CAP)
        assert base.read(OUT/"protocol.json")==sealed
        state=base.usage()
        assert state["cap"]==CAP and not state["halt"] and not state["pending"]
        jobs=list(enumerate(plan["queue"],1))
        previous=OUT/"status.json"
        blocked=set(base.read(previous)["blocked"]) if previous.exists() else set()
        ready=set()
        halt=False
        mp=multiprocessing.get_context("spawn")
        with mp.Manager() as manager:
            gates=manager.Lock(),manager.Value("d",0.),manager.Lock()
            with ProcessPoolExecutor(max_workers=N,mp_context=mp,initializer=init,initargs=(gates,)) as pool:
                for method in ORDER:
                    queue=[(i,c) for i,c in jobs if c["method"]==method and not base.folder(i,c).exists()]
                    active={}
                    while True:
                        while not halt and len(active)<N:
                            info=base.usage()
                            if info["halt"] or info["committed"]+p.RESERVE>CAP:
                                break
                            job=next(((i,c) for i,c in queue if c["router"] not in blocked and
                                     (not c["router"] or c["router"] in ready or
                                      c["router"] not in active.values())),None)
                            if job is None:
                                break
                            queue.remove(job)
                            active[pool.submit(base.episode,*job)]=job[1]["router"]
                        if not active:
                            break
                        for future in wait(active,return_when=FIRST_COMPLETED)[0]:
                            router=active.pop(future)
                            name,reason,fatal=future.result()
                            if fatal and router and any(msg.startswith("HTTP 403 on "+base.SPEC["routers"][router][0])
                                                        for _,msg in reason):
                                blocked.add(router)
                            elif fatal:
                                halt=True
                            elif not isinstance(reason,list):
                                ready.add(router)
                            print(name,reason,round(base.usage()["paid_usd"],6),flush=True)
                        base.save(previous,dict(base.usage(),stage=method,blocked=sorted(blocked),
                                                active=len(active),remaining=len(queue)))
        final=dict(base.usage(),blocked=sorted(blocked),complete=len(list(OUT.glob("*/locked.json"))),
                   failed=len(list(OUT.glob("*/pending.json"))))
        base.save(OUT/"summary.json",final)
        print(final,flush=True)
        assert final["paid_usd"]<=CAP and not final["pending"] and not final["halt"]
        base.save(OUT/"closing.json",dict(balance=p.balance()))


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("action",choices=["freeze","live","resume","score","check"])
    args,rest=parser.parse_known_args()
    plan=protocol()
    if args.action=="freeze":
        if SEAL.exists():
            raise ValueError("Already frozen")
        preflight(plan)
        assert protocol()==plan
        base.save(SEAL,plan)
    assert plan==base.read(SEAL)
    print("Verified",len(plan["queue"]),p.sha(SEAL.read_bytes()),flush=True)
    if args.action in ("live","resume"):
        assert not rest
        run(plan,args.action=="resume")
    if args.action=="score":
        import score_ts_review1 as score
        with patch.multiple(base,OUT=OUT,SEAL=SEAL,verify=lambda:plan),patch.object(score,"REPORT",REPORT), \
                patch.object(sys,"argv",[sys.argv[0],*rest]):
            score.main()


if __name__=="__main__":
    main()
