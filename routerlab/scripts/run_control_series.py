"""Metered native controls. No network unless --paid-cap-usd is supplied."""
import argparse
from concurrent.futures import ProcessPoolExecutor, wait, FIRST_COMPLETED
from contextlib import closing, contextmanager
from dataclasses import asdict
import json
import multiprocessing as mp
from pathlib import Path
import time
from unittest.mock import patch

import control_toolsandbox as ts
import control_ts_learning as train
import run_ts_review1 as base
from run_ts_review1 import p,billing,read,save
from audit_sandbox_v2 import N
from routerlab.litemas_v2.metrics import final_attempt,prices

OUT=ts.ROOT/"runs/litemas_v2_1"/ts.RUN
CAP=1.50
WORKERS=5
PARITY=ts.ROOT/"reports/controls_ds_v1/parity.json"


def protocol():
    if not __debug__:
        raise RuntimeError("Assertions required")
    ts.check()
    cfg=ts.splits()
    source=json.loads(PARITY.read_text(encoding="utf-8-sig"))
    for name,digest in source["files"].items():
        assert p.sha((ts.ROOT/name).read_bytes())==digest,name
    base.verify()
    assert p.FLOOR==.16 and p.RESERVE==.025
    return dict(series=ts.RUN,cap=CAP,workers=WORKERS,reserve=p.RESERVE,floor=p.FLOOR,
                splits={k:sorted(v) for k,v in cfg.items()},source=p.sha(PARITY.read_bytes()),
                runner=p.sha(Path(__file__).read_bytes()),api=ts.bank.CONFIG)


def usage():
    with closing(billing.db()) as db:
        cap,available,updated,halt=db.execute("select * from guard").fetchone()
        assert cap==CAP
        return dict(billing.totals(db),halt=halt,available=available,updated=updated)


@contextmanager
def writer(cap):
    import msvcrt
    if not cap or cap!=CAP:
        raise ValueError("Wrong cumulative limit")
    protocol_data=protocol()
    billing.OUT=OUT
    OUT.mkdir(parents=True,exist_ok=True)
    with (OUT/"writer.lock").open("a+b") as f:
        f.seek(0)
        msvcrt.locking(f.fileno(),msvcrt.LK_NBLCK,1)
        if not (OUT/"protocol.json").exists():
            if (OUT/"billing.sqlite").exists():
                raise RuntimeError("Unexpected meter")
            base.initialize(cap)
            save(OUT/"protocol.json",protocol_data)
        if read(OUT/"protocol.json")!=protocol_data:
            raise RuntimeError("Protocol changed")
        status=usage()
        if status["halt"] or status["pending"]:
            raise RuntimeError("Unreconciled charges")
        p.load_dotenv(ts.ROOT/".env")
        billing.SESSION=p.requests.Session()
        yield protocol_data


def lock(path):
    files={x.relative_to(path).as_posix():p.sha(x.read_bytes()) for x in path.rglob("*.json*")
           if x.is_file() and x.name!="locked.json"}
    save(path/"locked.json",files)


def verify(path):
    files=read(path/"locked.json")
    if not files or any(p.sha((path/k).read_bytes())!=v for k,v in files.items()):
        raise ValueError("Invalid evidence: "+path.name)
    return files


def persist(folder,result):
    (t,e),ledger,replies=result
    assert t["task_id"]==e["task_id"]==ledger.context["task"] and not ledger.failed
    assert sum(a["used"] for a in ledger.attempts)==len(replies)
    assert t["executor_steps"]<=12 and t["tool_calls"]<=16
    save(folder/"trace.json",t)
    save(folder/"evaluation.json",e)
    save(folder/"attempt.json",dict(ledger=asdict(ledger),responses=replies))
    save(folder/"metrics.json",final_attempt([ledger],prices()))


def init(gates):
    global SCENARIOS,GATES
    billing.OUT=OUT
    p.load_dotenv(ts.ROOT/".env")
    billing.SESSION=p.requests.Session()
    GATES=gates
    SCENARIOS,tasks=p._prepare(ts.config(),N/"manifests/test.json",None,offline=False)
    assert set(t["task_id"] for t in tasks)==ts.splits()["test"]
    assert set.union(*ts.splits().values())<=set(SCENARIOS)


def sender(folder):
    post=billing.sender({"router":"deepseek"},folder)
    def send(url,body,auth,timeout):
        if url!=ts.CHAT or body["model"] not in (ts.MODEL,ts.WORKER):
            raise ValueError("Control endpoint mismatch")
        with (folder/"requests.jsonl").open("a",encoding="utf-8") as log:
            log.write(json.dumps(body,ensure_ascii=False)+"\n")
        return post(url,body,auth,timeout)
    return send


def job(stage,i,uid,bookpath=None):
    folder=OUT/f"{stage}_{i:03d}"
    folder.mkdir()
    save(folder/"identity.json",dict(stage=stage,task=uid,book=bookpath))
    send=sender(folder)
    try:
        with patch.object(p.ChatCompletion,"model_validate",classmethod(p.compatible)):
            if stage=="exp":
                bundle,results=train.explore(uid,SCENARIOS,send,gates=GATES)
                save(folder/"bundle.json",bundle.to_dict())
                for name,res in results.items():
                    persist(folder/name,res)
                info=list(results)
            else:
                book=None
                if bookpath:
                    path=OUT/bookpath
                    verify(path.parent)
                    book=train.learn.SkillHandbook.load(path)
                if stage=="mag":
                    assert book is None
                    ctx=ts.context(ts.MAG,uid)
                elif stage=="skill":
                    assert bookpath=="selected/book.json"
                    ctx=ts.context(ts.SKILL,uid)
                else:
                    assert stage.startswith("val") and bookpath=="candidates/"+stage+".json"
                    ctx=ts.context(ts.SKILL,uid,"select",stage)
                res=ts.execute(ctx,SCENARIOS,send,gates=GATES,book=book)
                persist(folder,res)
                info=res[0][0]["termination_reason"]
        lock(folder)
        return folder.name,info,True
    except Exception as exc:
        errors=[]
        curr=exc
        while curr and len(errors)<5:
            msg=str(curr)
            errors.append([type(curr).__name__,msg[:170] if not any(k in msg.lower() for k in
                ("bearer","sk-or-","api_key","authorization")) else "redacted"])
            curr=curr.__cause__
        save(folder/"pending.json",dict(errors=errors,ledger=asdict(exc.ledger)
             if hasattr(exc,"ledger") else None,responses=getattr(exc,"responses",[])))
        return folder.name,errors,False


def jobs(stage,ids,bookpath=None):
    return [(stage,i,uid,bookpath) for i,uid in enumerate(ids,1)]


def todo(items):
    remaining=[]
    for stage,i,uid,book in items:
        folder=OUT/f"{stage}_{i:03d}"
        if folder.exists():
            verify(folder)
            assert read(folder/"identity.json")==dict(stage=stage,task=uid,book=book)
        else:
            remaining.append((stage,i,uid,book))
    return remaining


def batch(pool,items):
    remaining=todo(items)
    done=len(items)-len(remaining)
    gen=iter(remaining)
    active=set()
    stop=False
    print("batch",items[0][0],"done",done,"remaining",len(remaining),flush=True)
    while True:
        status=usage()
        if status["halt"] or status["committed"]+p.RESERVE>CAP:
            stop=True
        while not stop and len(active)<WORKERS and (item:=next(gen,None)):
            active.add(pool.submit(job,*item))
        if not active:
            break
        ready,active=wait(active,return_when=FIRST_COMPLETED)
        for future in ready:
            name,info,ok=future.result()
            done+=int(ok)
            if not ok:
                stop=True
            print(done,name,info,round(usage()["paid_usd"],6),flush=True)
        save(OUT/"status.json",dict(usage(),stage=items[0][0],done=done,total=len(items)))
    if done!=len(items) or usage()["pending"] or todo(items):
        raise RuntimeError("Incomplete stage")


@contextmanager
def workers():
    spawn=mp.get_context("spawn")
    with spawn.Manager() as manager:
        gates=manager.Lock(),manager.Value("d",0.),manager.Lock()
        with ProcessPoolExecutor(max_workers=WORKERS,mp_context=spawn,initializer=init,initargs=(gates,)) as pool:
            yield pool


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--paid-cap-usd",type=float)
    args=parser.parse_args()
    if args.paid_cap_usd is None:
        print(protocol()["series"],"offline")
    else:
        with writer(args.paid_cap_usd) as plan,workers() as pool:
            batch(pool,jobs("mag",plan["splits"]["test"]))
            batch(pool,jobs("exp",plan["splits"]["train"]))
            print("READY TO FIT",usage(),flush=True)
