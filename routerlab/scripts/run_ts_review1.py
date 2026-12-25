"""ToolSandbox matched test. Default validates the seal, never calls a service."""
import argparse
from concurrent.futures import ProcessPoolExecutor, wait, FIRST_COMPLETED
from contextlib import closing
from dataclasses import asdict
import json
import multiprocessing
from pathlib import Path
from unittest.mock import patch

import validate_ts_combined as billing
from validate_ts_combined import p, ROOT, SPEC
from routerlab import ts_frozen as f, ts_sr_journal
from routerlab.litemas_v2.metrics import prices, final_attempt

OUT=ROOT/"runs/litemas_v2_1"/f.RUN
SEAL=ROOT/"configs/litemas/ts_review1.lock.json"
N=8
LIMIT=3.0
save,read=p.data.save,p.data.read


def snapshot():
    if not __debug__:
        raise RuntimeError("Enable assertions")
    inputs=[f.TEST, Path(__file__).resolve(), *ROOT.glob("src/routerlab/ts_*.py"),
            *ROOT.glob("configs/litemas/v2*.json"), ROOT/"configs/litemas/v1.lock.json",
            ROOT/"configs/toolsandbox/official_single_cap7.yaml",
            *[ROOT/"scripts"/(name+".py") for name in (
                "ts_etp11","score_ts_review1","score_ts_sr_pilot_etp","score_litemas_v2",
                "validate_ts_combined","pilot_ts_sr_adapter","check_ts_review1","check_ts_sr_adapter","audit_sandbox_v2")],
            *[ROOT/name for name in (
                "docs/TOOLSANDBOX_ETP_1_1_VI.md","docs/TOOL_SANDBOX_END_TASK_PASS_RUBRIC_V1_VI.md",
                "runs/toolsandbox/operation-audit/report_full_observe_repeats.py",
                "runs/toolsandbox/operation-audit/report_calendar_v1_routers.py",
                "runs/freeze-ts-reply-fill-20261215/analysis/audit_reply_study.py",
                "runs/freeze-ts-v2-20261215/analysis/compare_runs.py",
                "runs/freeze-ts-v2-20261215/analysis/gold.json")]]
    return dict(version=f.VERSION,review=f.REVIEW,locked=p.locks(),queue=f.queue(p.splits()["test"]),
                files={x.relative_to(ROOT).as_posix():p.sha(x.read_bytes()) for x in sorted(inputs)},
                workers=N,limit=LIMIT,floor=p.FLOOR,reserve=p.RESERVE)


def verify():
    current=snapshot()
    if read(SEAL)!=current:
        raise ValueError("Protocol drift")
    return current


def initialize(cap):
    if not 0<cap<=LIMIT:
        raise ValueError("Invalid test cap")
    with closing(billing.db()) as conn,conn:
        conn.execute("create table guard(cap,available,updated,halt)")
        conn.execute("insert into guard values(?,0,0,0)",(cap,))
        conn.execute("create table calls(id integer primary key,folder,model,request,reserve,status,cost,rid)")


def usage():
    with closing(billing.db()) as conn:
        cap,available,updated,halt=conn.execute("select * from guard").fetchone()
        return dict(billing.totals(conn),cap=cap,halt=halt,available=available,updated=updated)


def folder(i,c):
    return OUT/f"{i:03d}_{c['method']}_{c['router'] or 'base'}"


def init(gates):
    global SCENARIOS,TASKS,GATES
    billing.OUT=OUT
    p.load_dotenv(ROOT/".env")
    GATES,billing.SESSION=gates,p.requests.Session()
    SCENARIOS,tasks=p._prepare(f.systems.native_config(),f.TEST,None,offline=False)
    TASKS={t["task_id"]:t for t in tasks}
    assert set(TASKS)==p.splits()["test"]


def episode(i,ctx):
    path=folder(i,ctx)
    path.mkdir()
    save(path/"context.json",ctx)
    # Wire checks the actual endpoint and role. Single has no decision endpoint.
    post=billing.sender(dict(ctx,router=ctx["router"] or "deepseek"),path)
    def send(url,body,auth,timeout):
        if not ctx["router"] and body["model"]!=SPEC["expert"]:
            raise ValueError("Single only allows its executor and simulator")
        return post(url,body,auth,timeout)
    try:
        with patch.object(p.ChatCompletion,"model_validate",classmethod(p.compatible)):
            (t,e),ledger,replies=f.unit(ctx,TASKS[ctx["task"]],send,scenarios=SCENARIOS,gates=GATES)
        save(path/"attempt.json",dict(ledger=asdict(ledger),responses=replies))
        save(path/"trace.json",t)
        save(path/"evaluation.json",e)
        assert not ledger.failed and sum(a["used"] for a in ledger.attempts)==len(replies)
        assert t["task_id"]==ctx["task"]==e["task_id"]
        assert t["executor_steps"]<=12 and len(ts_sr_journal.events(t))<=16
        save(path/"metrics.json",final_attempt([ledger],prices()))
        save(path/"locked.json",{x.name:p.sha(x.read_bytes()) for x in path.glob("*.json*")})
        return path.name,t["termination_reason"],False
    except Exception as exc:
        errors=[]
        curr=exc
        while curr:
            msg=str(curr)
            errors.append([type(curr).__name__,msg[:110] if msg.startswith(
                ("HTTP ","Charge reconciliation","Validation budget","Unverified","Checkpoint","Deadline")) else ""])
            curr=curr.__cause__
        save(path/"pending.json",dict(errors=errors,ledger=asdict(exc.ledger)
             if hasattr(exc,"ledger") else None,responses=getattr(exc,"responses",[])))
        fatal=any(msg.startswith(("HTTP 401","HTTP 402","HTTP 403","HTTP 404","HTTP 400",
                  "Validation budget","Checkpoint","Charge reconciliation")) for _,msg in errors)
        return path.name,errors,fatal


def run(protocol,cap,resume):
    import msvcrt
    if not 0<cap<=LIMIT:
        raise ValueError("Invalid cap")
    billing.OUT=OUT
    OUT.mkdir(parents=True,exist_ok=resume)
    with (OUT/"run.lock").open("a+b") as guard:
        guard.seek(0)
        msvcrt.locking(guard.fileno(),msvcrt.LK_NBLCK,1)
        plan=dict(protocol,cap=cap,seal=p.sha(SEAL.read_bytes()))
        if not resume:
            save(OUT/"protocol.json",plan)
            initialize(cap)
        if read(OUT/"protocol.json")!=plan:
            raise ValueError("Resume drift")
        info=usage()
        if info["cap"]!=cap or info["halt"] or info["pending"]:
            raise RuntimeError("Reconcile ledger first")
        jobs=list(enumerate(plan["queue"],1))
        remaining=[(i,c) for i,c in jobs if not folder(i,c).exists()]
        todo=iter(remaining)
        done=sum((folder(i,c)/"locked.json").exists() for i,c in jobs)
        failed=len(jobs)-len(remaining)-done
        print("start",done,failed,len(remaining),flush=True)
        mp=multiprocessing.get_context("spawn")
        stop=False
        with mp.Manager() as manager:
            gates=manager.Lock(),manager.Value("d",0.),manager.Lock()
            with ProcessPoolExecutor(max_workers=N,mp_context=mp,initializer=init,initargs=(gates,)) as pool:
                active=set()
                while True:
                    info=usage()
                    while (not stop and not info["halt"] and len(active)<N
                           and info["committed"]+p.RESERVE<=cap and (item:=next(todo,None))):
                        active.add(pool.submit(episode,*item))
                    if not active:
                        break
                    ready,active=wait(active,return_when=FIRST_COMPLETED)
                    for future in ready:
                        name,reason,fatal=future.result()
                        bad=isinstance(reason,list)
                        failed+=bad
                        done+=not bad
                        stop=stop or fatal or (failed>=3 and done==0)
                        print(done,failed,name,reason,round(usage()["paid_usd"],6),flush=True)
                    save(OUT/"status.json",dict(usage(),complete=done,failed=failed))
        info=usage()
        save(OUT/"summary.json",dict(info,complete=done,failed=failed,unstarted=len(jobs)-done-failed))
        print(done,failed,info,flush=True)
        if done!=len(jobs) or info["pending"] or info["paid_usd"]>cap:
            raise RuntimeError("Incomplete, inspect summary before resuming")


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    group=parser.add_mutually_exclusive_group()
    group.add_argument("--freeze",action="store_true")
    group.add_argument("--paid-cap-usd",type=float)
    parser.add_argument("--resume",action="store_true")
    args=parser.parse_args()
    if args.freeze:
        import check_ts_review1
        before=snapshot()
        check_ts_review1.main()
        if SEAL.exists() or snapshot()!=before:
            raise RuntimeError("Already sealed or modified during preflight")
        save(SEAL,before)
    protocol=verify()
    print(f.VERSION,p.sha(SEAL.read_bytes()),len(protocol["queue"]),flush=True)
    if args.paid_cap_usd is not None:
        run(protocol,args.paid_cap_usd,args.resume)
