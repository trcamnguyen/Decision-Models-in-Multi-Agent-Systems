"""Approved exception for HTTP 429 only. Reuse the two exact validation prefixes."""
import argparse
from concurrent.futures import ProcessPoolExecutor
from contextlib import closing
from pathlib import Path
import json
import multiprocessing as mp
import time
from unittest.mock import patch
import finish_control_series as finish
from finish_control_series import run,ts,p,OUT,read,save,train

class Throttled(ts.ControlWire):
    def __call__(self,*args,**kwargs):
        before=self.logical
        offset=0
        for block in range(6):
            start=len(self.ledger.attempts)
            try:
                return super().__call__(*args,**kwargs)
            except RuntimeError as err:
                cause=err.__cause__
                if (not isinstance(cause,p.Temporary) or not str(cause).startswith("HTTP 429 on ")
                        or block==5 or self.logical!=before+1):
                    raise
                now=time.monotonic()
                delay=min(60,10*(2**block))
                if kwargs.get("deadline") and now+delay>=kwargs["deadline"]:
                    raise
                self.logical=before
                self.ledger.failed=False
                time.sleep(delay)
                self.ledger.waits.append((now,time.monotonic()))
            finally:
                new=self.ledger.attempts[start:]
                for a in new:
                    a["attempt"]+=offset
                offset+=len(new)

def init(gates):
    run.init(gates)
    ts.ControlWire=Throttled

def digest(url,body):
    return p.sha(json.dumps([url,body],sort_keys=True,ensure_ascii=False).encode())

def prefix(folder):
    pending=read(folder/"pending.json")
    ledger=pending["ledger"]
    with closing(run.billing.db()) as db:
        rows=db.execute("select request,status,rid,cost from calls where folder=? order by id",(folder.name,)).fetchall()
    raw=[json.loads(x) for x in (folder/"responses.jsonl").read_text(encoding="utf-8").splitlines()]
    assert len(raw)==1 and [x[1] for x in rows]==[200,429,429]
    assert len(ledger["attempts"])==3 and not ledger["tools"] and not ledger["simulation_events"]
    assert rows[1][0]==rows[2][0] and rows[0][0]==raw[0]["request"]
    assert raw[0]["reply"]["id"]==rows[0][2]==ledger["attempts"][0]["request_id"]
    assert ledger["attempts"][0]["role"]=="orchestrator"
    assert all(a["role"]=="expert" and not a["used"] for a in ledger["attempts"][1:])
    post=run.sender(folder)
    n=0
    def send(url,body,auth,timeout):
        nonlocal n
        n+=1
        if n<=2 and digest(url,body)!=rows[n-1][0]:
            raise ValueError("Validation prefix mismatch")
        if n==1:
            return raw[0]["reply"]
        return post(url,body,auth,timeout)
    return ledger,send

def recover(item):
    stage,i,uid,bookpath=item
    assert stage=="val0" and i in (1,2)
    folder=OUT/f"{stage}_{i:03d}"
    old,send=prefix(folder)
    ctx=ts.context(ts.SKILL,uid,"select",stage)
    assert old["context"]==ctx
    assert read(folder/"identity.json")==dict(stage=stage,task=uid,book=bookpath)
    book=train.learn.SkillHandbook.load(OUT/bookpath)
    with patch.object(p.ChatCompletion,"model_validate",classmethod(p.compatible)):
        result=ts.execute(ctx,run.SCENARIOS,send,gates=run.GATES,book=book)
    (_,ev),ledger,replies=result
    assert ledger.attempts[0]["request_id"]==old["attempts"][0]["request_id"]
    assert ledger.attempts[1]["logical"]==2 and ledger.attempts[1]["role"]=="expert"
    for a in ledger.attempts[1:]:
        if a["logical"]==2:
            a["attempt"]+=2
    for a in old["attempts"][1:]:
        a["billed"]=0.
    ledger.start=old["start"]
    ledger.waits=old["waits"]+[(old["end"],ledger.attempts[1]["start"])]+ledger.waits
    ledger.attempts=old["attempts"]+ledger.attempts[1:]
    run.persist(folder,result)
    save(folder/"recovered.json",dict(reused=replies[0]["id"],prior="pending.json",
         reason="two HTTP 429 responses; replayed only the identical first decision without resending it"))
    run.lock(folder)
    return folder.name,ev["metrics"]["similarity"]

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--paid-cap-usd",type=float)
    args=parser.parse_args()
    if args.paid_cap_usd is None:
        run.billing.OUT=OUT
        for i in (1,2):
            folder=OUT/f"val0_{i:03d}"
            if not (folder/"locked.json").exists():
                prefix(folder)
        print("offline prefixes ok")
        return
    with run.writer(args.paid_cap_usd) as plan:
        assert read(OUT/"fit_protocol.json")==dict(script=p.sha(Path(finish.__file__).read_bytes()),
            series=p.sha((OUT/"protocol.json").read_bytes()))
        note=OUT/"exception_429.json"
        expected=dict(script=p.sha(Path(__file__).read_bytes()),workers=2,reason="approved 429 continuation",
                      prefixes=["val0_001","val0_002"])
        if not note.exists():
            save(note,expected)
        assert read(note)==expected
        rows=finish.dataset(plan)
        book=finish.fit(rows)
        opts=finish.options(book)
        items=finish.validation(plan,opts)
        spawn=mp.get_context("spawn")
        with spawn.Manager() as manager,patch.object(run,"WORKERS",2):
            gates=manager.Lock(),manager.Value("d",0.),manager.Lock()
            with ProcessPoolExecutor(max_workers=2,mp_context=spawn,initializer=init,initargs=(gates,)) as pool:
                for item in items[:2]:
                    if not (OUT/f"val0_{item[1]:03d}"/"locked.json").exists():
                        print("recovered",pool.submit(recover,item).result(),flush=True)
                run.batch(pool,items)
                finish.select(book,plan,opts)
                run.batch(pool,run.jobs("skill",plan["splits"]["test"],"selected/book.json"))
        save(OUT/"complete.json",run.usage())
        print("Complete",run.usage(),flush=True)

if __name__=="__main__":
    main()
