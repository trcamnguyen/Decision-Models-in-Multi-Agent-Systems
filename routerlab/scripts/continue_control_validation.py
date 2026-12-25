"""Reconcile two missing replies with account balance. Retain their full reservations and NULL costs."""
import argparse
from contextlib import closing
import json
import multiprocessing as mp
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from unittest.mock import patch
import resume_control_series as resume
from resume_control_series import run,ts,p,OUT,read,save,finish,train,digest

LOST={"val1_008":2478,"val1_012":2477}
BEFORE=3.327766
TOTALS=run.billing.totals
BALANCE=p.balance

def totals(db):
    data=TOTALS(db)
    n=db.execute("select count(*) from calls where id in (2477,2478) and cost is null and status is null").fetchone()[0]
    assert n==2
    data["unpriced_reserved"]=n*p.RESERVE
    data["pending"]-=n
    assert data["committed"]+1e-9>=data["paid_usd"]+data["unpriced_reserved"]
    return data

def setup():
    run.billing.OUT=OUT
    run.billing.totals=totals
    p.balance=lambda:BALANCE()-2*p.RESERVE

def reconcile():
    p.load_dotenv(ts.ROOT/".env")
    marker=OUT/"reconciliation.json"
    with closing(run.billing.db()) as db,db:
        db.execute("begin immediate")
        cap,_,_,halt=db.execute("select * from guard").fetchone()
        assert cap==run.CAP
        if marker.exists():
            assert read(marker)["source"]==p.sha(Path(__file__).read_bytes()) and not halt
            return
        assert halt and dict(db.execute("select folder,id from calls where cost is null"))==LOST
        assert db.execute("select max(id) from calls").fetchone()[0]==2478
        state=totals(db)
        assert not state["pending"] and state["committed"]<cap
        actual=BALANCE()
        delta=BEFORE-actual-state["paid_usd"]
        assert -0.000001<=delta<=2*p.RESERVE and actual>p.FLOOR+3*p.RESERVE
        save(marker,dict(source=p.sha(Path(__file__).read_bytes()),before_rounded=BEFORE,
             current=actual,unexplained=delta,held_ids=LOST,prior=state,
             note="Two first-attempt missing responses; individual costs unknown. Keep full reservation against cap and balance."))
        db.execute("update guard set available=?, updated=?, halt=0",(actual-2*p.RESERVE,time.time()))

class Matched(Exception):
    pass

def replay(name,scenarios,gates,live):
    folder=OUT/name
    assert not (folder/"locked.json").exists()
    ident=read(folder/"identity.json")
    ctx=ts.context(ts.SKILL,ident["task"],"select","val1")
    prior=read(folder/"pending.json")
    old=prior["ledger"]
    assert ctx==old["context"] and ident["book"]=="candidates/val1.json"
    run.verify(OUT/"candidates")
    book=train.learn.SkillHandbook.load(OUT/ident["book"])
    with closing(run.billing.db()) as db:
        rows=db.execute("select id,request,status,rid from calls where folder=? order by id",(name,)).fetchall()
    assert rows[-1][0]==LOST[name] and rows[-1][2] is None
    assert old["attempts"][-1]["attempt"]==1 and not old["attempts"][-1]["used"]
    assert [a["request_id"] for a in old["attempts"][:-1]]==[x[3] for x in rows[:-1]]
    assert [v["id"] for v in prior["responses"]]==[x[3] for x in rows[:-1]]
    assert all(x[2]==200 for x in rows[:-1])
    safe={"ask_user","get_cellular_service_status","get_low_battery_mode_status",
          "set_cellular_service_status","set_low_battery_mode_status"}
    assert all(tc["function"]["name"] in safe for raw in prior["responses"]
        for tc in (raw["choices"][0]["message"].get("tool_calls") or []))
    count=0
    post=run.sender(folder) if live else None
    matched=False
    def send(url,body,auth,timeout):
        nonlocal count,matched
        idx=count
        count+=1
        if idx<=len(rows) and digest(url,body)!=rows[min(idx,len(rows)-1)][1]:
            raise ValueError(f"Prefix mismatch at {idx}")
        if idx<len(rows)-1:
            return prior["responses"][idx]
        if idx==len(rows)-1:
            matched=True
            if not live:
                raise Matched()
            raise p.Temporary("Initial response missing")
        assert live and matched
        return post(url,body,auth,timeout)
    with patch.object(p.ChatCompletion,"model_validate",classmethod(p.compatible)):
        try:
            result=ts.execute(ctx,scenarios,send,gates=gates,offline=not live,book=book)
        except Exception as error:
            if not live and matched and count==len(rows):
                print("offline prefix verified",name,count-1,"responses",flush=True)
                return
            raise
    assert live and count>len(rows)
    (_,ev),ledger,replies=result
    assert [v["id"] for v in replies[:len(rows)-1]]==[v["id"] for v in prior["responses"]]
    assert ledger.attempts[len(rows)]["logical"]==old["attempts"][-1]["logical"]
    ledger.start=old["start"]
    ledger.waits=old["waits"]+[(old["end"],ledger.attempts[len(rows)]["start"])]+[
        interval for interval in ledger.waits if interval[0]>=ledger.attempts[len(rows)]["start"]]
    ledger.attempts=old["attempts"]+ledger.attempts[len(rows):]
    run.persist(folder,result)
    save(folder/"recovered.json",dict(reused=[v["id"] for v in prior["responses"]],
         prior="pending.json",unpriced_id=LOST[name],reason="Retry after first call lost; all prior request hashes checked"))
    run.lock(folder)
    return name,ev["metrics"]["similarity"]

def init(gates):
    setup()
    resume.init(gates)

def recover(name):
    return replay(name,run.SCENARIOS,run.GATES,True)

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--paid-cap-usd",type=float)
    args=parser.parse_args()
    setup()
    if args.paid_cap_usd is None:
        import os
        os.environ["OPENROUTER_API_KEY"]="offline-placeholder"
        scenarios,_=p._prepare(ts.config(),run.N/"manifests/test.json",None,offline=True)
        for name in LOST:
            if not (OUT/name/"locked.json").exists():
                replay(name,scenarios,None,False)
        return
    assert args.paid_cap_usd==run.CAP and run.protocol()==read(OUT/"protocol.json")
    assert read(OUT/"exception_429.json")["script"]==p.sha(Path(resume.__file__).read_bytes())
    assert read(OUT/"fit_protocol.json")["script"]==p.sha(Path(finish.__file__).read_bytes())
    reconcile()
    with run.writer(args.paid_cap_usd) as plan:
        rows=finish.dataset(plan)
        book=finish.fit(rows)
        opts=finish.options(book)
        items=finish.validation(plan,opts)
        spawn=mp.get_context("spawn")
        with spawn.Manager() as manager,patch.object(run,"WORKERS",2):
            gates=manager.Lock(),manager.Value("d",0.),manager.Lock()
            with ProcessPoolExecutor(max_workers=2,mp_context=spawn,initializer=init,initargs=(gates,)) as pool:
                for name in LOST:
                    if not (OUT/name/"locked.json").exists():
                        print("recovered",pool.submit(recover,name).result(),flush=True)
                run.batch(pool,items)
                finish.select(book,plan,opts)
                run.batch(pool,run.jobs("skill",plan["splits"]["test"],"selected/book.json"))
        save(OUT/"complete.json",run.usage())
        print("Complete",run.usage(),flush=True)

if __name__=="__main__":
    main()
