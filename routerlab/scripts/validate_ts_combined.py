"""Run only the 52 paired ToolSandbox M4 validation episodes. No network by default."""
import argparse
from concurrent.futures import ProcessPoolExecutor, wait, FIRST_COMPLETED
from contextlib import closing
from dataclasses import asdict
import json
import math
import multiprocessing
from pathlib import Path
import sqlite3
import time
from unittest.mock import patch

import pilot_ts_sr_adapter as p
from routerlab import ts_combined as adapter, ts_user_turn, ts_sr_flat, ts_sr_journal
from routerlab.litemas_v2 import ROOT, SPEC, systems

OUT = p.OUT.parent / adapter.RUN
OFFLINE = ROOT / "reports/toolsandbox_sr_v21/combined/offline.json"
N = 4


def db():
    return sqlite3.connect(OUT/"billing.sqlite", timeout=35)


def initialize(cap):
    if not 0 < cap <= .50:
        raise ValueError("Invalid validation cap")
    with closing(db()) as conn, conn:
        conn.execute("create table guard(cap,available,updated,halt)")
        conn.execute("insert into guard values(?,0,0,0)", (cap,))
        conn.execute("create table calls(id integer primary key,folder,model,request,reserve,status,cost,rid)")


def totals(conn):
    n,cost,held,pending = conn.execute(
        "select count(*),coalesce(sum(cost),0),coalesce(sum(coalesce(cost,reserve)),0),"
        "count(*)-count(cost) from calls").fetchone()
    return dict(attempts=n,paid_usd=cost,committed=held,pending=pending)


def book(name, model, key):
    with closing(db()) as conn, conn:
        conn.execute("begin immediate")
        cap, available, updated, halt = conn.execute("select * from guard").fetchone()
        if halt:
            raise RuntimeError("Charge reconciliation needed")
        usage = totals(conn)
        if time.time() - updated > 60:
            # Conservative even when the balance already includes in-flight charges.
            available = p.balance() - usage["pending"]*p.RESERVE
            updated = time.time()
        if (not math.isfinite(available) or available < p.FLOOR+p.RESERVE
                or usage["committed"]+p.RESERVE > cap):
            raise RuntimeError("Validation budget guard")
        conn.execute("update guard set available=?,updated=?", (available-p.RESERVE,updated))
        return conn.execute("insert into calls(folder,model,request,reserve) values(?,?,?,?)",
                            (name,model,key,p.RESERVE)).lastrowid


def settle(idx, status, raw):
    usage = raw.get("usage") or {}
    cost = usage.get("cost",usage.get("cost_usd"))
    if status in (400,401,402,403,404,405,422,429) and cost is None:
        cost = 0.
    with closing(db()) as conn, conn:
        if type(cost) in (float,int) and math.isfinite(cost) and 0 <= cost <= p.RESERVE:
            updated = conn.execute("update calls set cost=?,status=?,rid=? where id=? and cost is null",
                                   (cost,status,raw.get("id"),idx))
            if updated.rowcount != 1:
                raise RuntimeError("Unknown or already settled request")
            conn.execute("update guard set available=available+?",(p.RESERVE-cost,))
            return
        conn.execute("update guard set halt=1")
    raise RuntimeError("Unverified charge")


def sender(ctx, folder):
    def send(url,body,auth,timeout):
        model = body["model"]
        router,endpoint = SPEC["routers"][ctx["router"]][:2]
        allowed = [(SPEC["routers"]["deepseek"][1],SPEC[k]) for k in ("expert","reviewer")]
        if (url,model) not in allowed + [(endpoint,router)]:
            raise ValueError("Unexpected endpoint or model")
        start = time.monotonic()
        key = p.sha(json.dumps([url,body],sort_keys=True,ensure_ascii=False).encode())
        idx = book(folder.name,model,key)
        remaining = timeout-(time.monotonic()-start)
        if remaining <= 0:
            settle(idx,0,{"usage":{"cost":0}})
            raise RuntimeError("Deadline before POST")
        try:
            response = SESSION.post(url,json=body,headers=p.headers(),timeout=remaining,allow_redirects=False)
            raw = response.json()
            status = int(raw["error"].get("code",500)) if raw.get("error") else response.status_code
            settle(idx,status,raw)
        except Exception:
            with closing(db()) as conn, conn:
                conn.execute("update guard set halt=1")
            raise RuntimeError("Charge reconciliation needed") from None
        if status != 200:
            error = p.Temporary if status in (408,425,429,500,502,503,504) else RuntimeError
            raise error(f"HTTP {status} on {model}")
        with (folder/"responses.jsonl").open("a",encoding="utf-8") as f:
            f.write(json.dumps(dict(request=key,reply=raw))+"\n")
        return raw
    return send


def init(gates):
    global SCENARIOS, TASKS, GATES, SESSION
    p.load_dotenv(ROOT/".env")
    GATES, SESSION = gates, p.requests.Session()
    SCENARIOS, tasks = p._prepare(systems.native_config(),adapter.MANIFEST,None,offline=False)
    TASKS = {t["task_id"]:t for t in tasks}
    assert set(TASKS) == p.splits()["validation"]


def episode(i,ctx):
    folder = OUT/f"{i:02d}_{ctx['router']}"
    folder.mkdir()
    p.data.save(folder/"context.json",ctx)
    try:
        with patch.object(p.ChatCompletion,"model_validate",classmethod(p.compatible)):
            (t,e), ledger, replies = adapter.unit(ctx,TASKS[ctx["task"]],sender(ctx,folder),
                                                 scenarios=SCENARIOS,gates=GATES)
        p.data.save(folder/"attempt.json",dict(ledger=asdict(ledger),responses=replies))
        p.data.save(folder/"trace.json",t)
        p.data.save(folder/"evaluation.json",e)
        assert not ledger.failed and sum(a["used"] for a in ledger.attempts) == len(replies)
        assert t["task_id"] == ctx["task"] == e["task_id"]
        assert t["executor_steps"] <= 12 and len(ts_sr_journal.events(t)) <= 16
        assert t["framework"]["sr_adapter"] == adapter.VERSION
        p.data.save(folder/"locked.json",{x.name:p.sha(x.read_bytes()) for x in folder.glob("*.json*")})
        return folder.name,t["termination_reason"],len(t["simulator_turns"]),t["framework"]["sr_requests"]
    except Exception as exc:
        causes = []
        curr = exc
        while curr:
            causes.append([type(curr).__name__,str(curr)[:110] if str(curr).startswith(
                ("HTTP ","Charge reconciliation","Validation budget","Unverified","Checkpoint")) else ""])
            curr = curr.__cause__
        p.data.save(folder/"pending.json",dict(errors=causes,ledger=asdict(exc.ledger)
                    if hasattr(exc,"ledger") else None,responses=getattr(exc,"responses",[])))
        return folder.name,"pending",causes,0


def run(cap):
    if not __debug__:
        raise RuntimeError("Enable assertions")
    jobs = [dict(c,run=adapter.RUN) for c in p.queue()]
    assert len(jobs)==len({(c["task"],c["router"]) for c in jobs})==52
    assert all(dict(c,run=p.OUT.name)==json.loads((p.OUT/f"{i:02d}_{c['router']}"/"context.json").read_bytes())
               for i,c in enumerate(jobs,1))
    locks = p.locks()
    print(adapter.VERSION,len(jobs),locks,flush=True)
    if cap is None:
        return
    if not 0 < cap <= .50:
        raise ValueError("Invalid cap")
    offline = json.loads(OFFLINE.read_bytes())
    assert offline["version"]==adapter.VERSION and offline["locked"]==locks
    assert offline["fixtures"]==dict.fromkeys(SPEC["routers"],13) and len(offline["paired"])==8
    files = [Path(__file__),adapter.MANIFEST,OFFLINE,ROOT/"configs/litemas/v2.offline.lock.json",
             *(Path(m.__file__) for m in (p,p.adapter,adapter,ts_user_turn,ts_sr_flat,ts_sr_journal))]
    OUT.mkdir(parents=True,exist_ok=False)
    p.data.save(OUT/"protocol.json",dict(queue=jobs,version=adapter.VERSION,locked=locks,
                files={f.name:p.sha(f.read_bytes()) for f in files},workers=N,cap=cap,floor=p.FLOOR))
    initialize(cap)
    mp = multiprocessing.get_context("spawn")
    todo = iter(enumerate(jobs,1))
    done = pending = 0
    with mp.Manager() as manager:
        gates = manager.Lock(),manager.Value("d",0.),manager.Lock()
        with ProcessPoolExecutor(max_workers=N,mp_context=mp,initializer=init,initargs=(gates,)) as pool:
            active = {pool.submit(episode,*next(todo)) for _ in range(N)}
            while active:
                ready,active = wait(active,return_when=FIRST_COMPLETED)
                for future in ready:
                    row = future.result()
                    done += 1
                    pending += row[1]=="pending"
                    with closing(db()) as conn:
                        usage = totals(conn)
                        halted = conn.execute("select halt from guard").fetchone()[0]
                    print(done,row,round(usage["paid_usd"],6),flush=True)
                    if not halted and usage["committed"]+p.RESERVE <= cap and (item:=next(todo,None)):
                        active.add(pool.submit(episode,*item))
    with closing(db()) as conn:
        usage = totals(conn)
    p.data.save(OUT/"summary.json",dict(usage,episodes=done-pending,incomplete=52-done+pending))
    print(usage,done,pending,flush=True)
    assert done==52 and pending==usage["pending"]==0 and usage["paid_usd"]<=cap


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--paid-cap-usd",type=float)
    run(parser.parse_args().paid_cap_usd)
