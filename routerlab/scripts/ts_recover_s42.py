"""Journal verification, then isolated recovery for interrupted ToolSandbox collection.

No new inference in 'replay'. The extra postcondition on user turns in the first
collector was not part of the frozen ToolSandbox budget. Keep original journals.
"""
import argparse
from contextlib import closing
from dataclasses import asdict
import json
import msvcrt
from pathlib import Path
import sys
import threading
from types import SimpleNamespace
from unittest.mock import patch
import ts_complete_s42 as task
from ts_complete_s42 import OUT, CAP, SEAL, REPORT, p, f, base


def target(original):
    for path in (OUT/"recovered"/original.name, OUT/(original.name+"_retry"), original):
        if (path/"locked.json").exists():
            return path
    return original


def unit(ctx,spec,send,*,scenarios,gates):
    with patch.object(f.controller,"REVIEW",f.REVIEW if ctx["method"]=="M3" else f.BASE):
        result,ledger,replies=f.turns._with_turns(ctx,spec,send,scenarios=scenarios,gates=gates,runner=f._base)
    trace=result[0]
    assert trace["dialogue_adapter"]==f.turns.VERSION
    trace["dialogue_adapter"]="ts-user-turn-1"
    trace["framework"]["reviewer_version"]=f.VERSION if ctx["method"]=="M3" else None
    assert trace["task_id"]==ctx["task"] and trace["executor_steps"]<=12
    assert len(f.journal.events(trace))<=16 and not trace["framework"].get("sr")
    assert all(len((s.get("executor") or {}).get("tool_calls",[]))<=7 for s in trace["trajectory"])
    return result,ledger,replies


def tape(d):
    journal=d/"responses.jsonl"
    raw=[json.loads(s) for s in journal.read_text(encoding="utf-8").splitlines()] if journal.exists() else []
    with closing(base.billing.db()) as db:
        expected=db.execute("select request,rid from calls where folder=? and status=200 order by id",
                            (d.name,)).fetchall()
    assert [(x["request"],x["reply"]["id"]) for x in raw]==expected
    return raw


def recover(d,ctx,action):
    assert ctx==base.read(d/"context.json") and (d/"pending.json").is_file()
    assert not (d/"locked.json").exists() and target(d)==d
    old=base.read(d/"pending.json")
    raw=tape(d)
    is_assertion=old["errors"]==[["AssertionError",""]] and old["ledger"] is None and raw
    interrupted=old["errors"]==[["Interrupted","Missing final trace"]]
    if not is_assertion and not interrupted and not any("HTTP 429" in text or "HTTP 5" in text for _,text in old["errors"]):
        raise RuntimeError("Needs inspection")
    retry=action=="retry"
    audit_path=OUT/"replay_audit"/(d.name+".json")
    if retry:
        assert base.read(audit_path)["outcome"]=="request_drift"
    destination=OUT/(d.name+"_retry") if retry else OUT/"recovered"/d.name
    assert not destination.exists()
    index=0
    drift=False
    def send(url,body,auth,timeout):
        nonlocal index,drift
        key=p.sha(json.dumps([url,body],sort_keys=True,ensure_ascii=False).encode())
        if not retry and index<len(raw):
            if key!=raw[index]["request"]:
                drift=True
                raise ValueError("Saved request changed")
            index+=1
            return raw[index-1]["reply"]
        if action=="replay" or (is_assertion and not retry):
            drift=True
            raise ValueError("Unrecorded request")
        if not destination.exists():
            destination.mkdir(parents=True)
            if not retry and raw:
                (destination/"responses.jsonl").write_bytes((d/"responses.jsonl").read_bytes())
        return base.billing.sender(dict(ctx,router=ctx["router"] or "deepseek"),destination)(url,body,auth,timeout)
    info=dict(case=d.name,runner=p.sha(Path(__file__).read_bytes()),original=len(raw),
              source=p.sha((d/"pending.json").read_bytes()),action=action)
    try:
        with patch.object(p.ChatCompletion,"model_validate",classmethod(p.compatible)):
            (t,e),ledger,answers=unit(ctx,base.TASKS[ctx["task"]],send,scenarios=base.SCENARIOS,gates=base.GATES)
        assert not drift and not ledger.failed and len(answers)==sum(x["used"] for x in ledger.attempts)
        if not retry:
            assert index==len(raw) and [r["id"] for r in answers[:index]]==[x["reply"]["id"] for x in raw]
    except Exception:
        if drift and action=="replay":
            audit_path.parent.mkdir(parents=True,exist_ok=True)
            outcome="prefix" if interrupted and index==len(raw) else "request_drift"
            base.save(audit_path,dict(info,matched=index,outcome=outcome))
            print(d.name,"diverged after",index,"of",len(raw),flush=True)
            return
        raise
    destination.mkdir(parents=True,exist_ok=True)
    if not retry and not (destination/"responses.jsonl").exists():
        (destination/"responses.jsonl").write_bytes((d/"responses.jsonl").read_bytes())
    base.save(destination/"context.json",ctx)
    base.save(destination/"recovery.json",dict(info,matched=index,latency_valid=retry,
        simulator_turns=len(t["simulator_turns"])))
    base.save(destination/"attempt.json",dict(ledger=asdict(ledger),responses=answers))
    base.save(destination/"trace.json",t)
    base.save(destination/"evaluation.json",e)
    base.save(destination/"metrics.json",base.final_attempt([ledger],base.prices()))
    base.save(destination/"locked.json",{x.name:p.sha(x.read_bytes()) for x in destination.glob("*.json*")})
    print(d.name,action,index,len(answers),len(t["simulator_turns"]),flush=True)


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("action",choices=["replay","continue","retry","score"])
    parser.add_argument("--only",nargs="*")
    args=parser.parse_args()
    plan=task.protocol()
    assert plan==base.read(SEAL) and base.read(OUT/"protocol.json")==dict(plan,cap=CAP,seal=p.sha(SEAL.read_bytes()))
    base.OUT=base.billing.OUT=OUT
    jobs=[(base.folder(i,c),c) for i,c in enumerate(plan["queue"],1)]
    if args.action=="score":
        import score_ts_review1 as score
        orig=base.folder
        with patch.multiple(base,verify=lambda:plan,SEAL=SEAL,folder=lambda i,c:target(orig(i,c))), \
                patch.object(score,"REPORT",REPORT),patch.object(sys,"argv",[sys.argv[0],"--partial"]):
            score.main()
        return
    waiting=[(d,c) for d,c in jobs if (d/"pending.json").exists() and target(d)==d
             and (not args.only or d.name in args.only)]
    if not waiting:
        raise ValueError("No pending job")
    if args.action=="replay":
        assert all(base.read(d/"pending.json")["errors"][0][0] in ("AssertionError","Interrupted") for d,_ in waiting)
    else:
        assert args.only and (OUT/"summary.json").exists()
    guardfile="offline_replay.lock" if args.action=="replay" else "run.lock"
    with (OUT/guardfile).open("a+b") as guard:
        guard.seek(0)
        msvcrt.locking(guard.fileno(),msvcrt.LK_NBLCK,1)
        task.init((threading.Lock(),SimpleNamespace(value=0.),threading.Lock()))
        assert base.usage()["cap"]==CAP and not base.usage()["halt"]
        for d,c in waiting:
            recover(d,c,args.action)
        if args.action!="replay":
            base.save(OUT/"closing_recovery.json",dict(balance=p.balance()))


if __name__=="__main__":
    main()
