"""Offline ETP 1.1. Separately publish native metrics, screening and independent ratings."""
import argparse
import csv
from collections import defaultdict
from contextlib import closing
from pathlib import Path
from statistics import mean

import run_ts_review1 as run
from score_litemas_v2 import locked,resolve
from ts_etp11 import assess,ref,VERSION,events
from routerlab.litemas_v2.metrics import Ledger,prices,final_attempt

REPORT=run.ROOT/"reports/toolsandbox_sr_v21/test_review1"


def write(name,rows):
    if not rows:
        return
    with (REPORT/name).open("w",encoding="utf-8-sig",newline="") as stream:
        writer=csv.DictWriter(stream,fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def ratings(path,allowed):
    labels={}
    if path:
        with path.open(encoding="utf-8-sig") as stream:
            for item in csv.DictReader(stream):
                key=item["sha"]
                if (key not in allowed or key in labels or item["pass"] not in ("0","1")
                        or not item["reason"].strip()):
                    raise ValueError("Invalid evidence label")
                labels[key]=int(item["pass"])
    return labels


def collect(partial):
    protocol=run.verify()
    plan=run.read(run.OUT/"protocol.json")
    if plan!=dict(protocol,cap=plan["cap"],seal=run.p.sha(run.SEAL.read_bytes())):
        raise ValueError("Wrong run")
    run.billing.OUT=run.OUT
    rows=[]
    packets={}
    calls=defaultdict(list)
    hashes=set()
    rates=prices()
    with closing(run.billing.db()) as db:
        for name,rid,cost in db.execute("select folder,rid,cost from calls where status=200 order by id"):
            calls[name].append((rid,cost))
    for i,c in enumerate(plan["queue"],1):
        directory=run.folder(i,c)
        if partial and not (directory/"locked.json").exists():
            continue
        ctx,t,files=locked(directory)
        assert {"metrics.json","context.json","evaluation.json","responses.jsonl"}<=files.keys()
        assert run.read(directory/"context.json")==ctx==c
        evaluation=run.read(directory/"evaluation.json")
        assert t["task_id"]==c["task"]==evaluation["task_id"]
        attempt=run.read(directory/"attempt.json")
        ledger=Ledger(**attempt["ledger"])
        used=[(a["request_id"],a["billed"]) for a in ledger.attempts if a["used"]]
        assert len(used)==len(attempt["responses"]) and used==calls[directory.name]
        assert all(rid and rid not in hashes for rid,_ in used)
        hashes.update(rid for rid,_ in used)
        metrics=final_attempt([ledger],rates)
        assert metrics==run.read(directory/"metrics.json")
        m=evaluation["metrics"]
        result=assess(t,m)
        uid=ctx["task"]
        sha=files["trace.json"]
        assert sha not in packets
        packets[sha]=dict(sha=sha,task=uid,group=result["group"],gold=ref.GOLD[uid],
                          delivered=result["delivered"],events=events(t),minefield=m["minefield_similarity"])
        rows.append(dict(sha=sha,episode=directory.name,method=c["method"],router=c["router"],
            task=uid,termination=t["termination_reason"],group=result["group"],route=result["route"],
            messages=len(result["delivered"]),automatic=result["automatic"],review=result["review"],
            reason=result["reason"],similarity=m["similarity"],milestone=m["milestone_similarity"],
            minefield=m["minefield_similarity"],sr=t["framework"].get("sr_requests",0),**metrics))
    return rows,packets


def summarize(rows):
    grouped=defaultdict(list)
    for r in rows:
        grouped[(r["method"],r["router"])].append(r)
    for (method,router),rr in sorted(grouped.items()):
        summary=dict(method=method,router=router,n=len(rr),review=sum(bool(r["review"]) for r in rr))
        for k in ("candidate","etp","similarity","tokens","seconds","usd","paid_usd"):
            values=[r[k] for r in rr if r[k] is not None]
            summary[k+"_n"]=len(values)
            summary[k]=(sum(values) if k in ("candidate","etp","paid_usd","usd") else mean(values)) if len(values)==len(rr) else None
        yield summary


def main():
    if not __debug__:
        raise RuntimeError("Enable assertions")
    parser=argparse.ArgumentParser()
    parser.add_argument("--partial",action="store_true")
    parser.add_argument("--screen",type=Path)
    parser.add_argument("--independent",type=Path,nargs=3,metavar=("A","B","ADJUDICATION"))
    args=parser.parse_args()
    rows,packets=collect(args.partial)
    if not rows:
        raise ValueError("No locked results")
    suggested=ratings(args.screen,packets)
    official={}
    if args.independent:
        if args.partial or len({x.resolve() for x in args.independent})!=3:
            raise ValueError("Need full run and separate ballots")
        official=resolve(*(ratings(x,packets) for x in args.independent))
        if official.keys()!=packets.keys():
            raise ValueError("Missing scores")
    for row in rows:
        key=row["sha"]
        row["candidate"]=suggested.get(key,None if row["review"] else row["automatic"])
        row["etp"]=official.get(key)
        if row["minefield"]>0 or row["route"]=="no_delivery_fail":
            if row["candidate"] or row["etp"]:
                raise ValueError("Cannot override hard failure")
    REPORT.mkdir(parents=True,exist_ok=True)
    prefix="partial_" if args.partial else ""
    write(prefix+"episodes.csv",rows)
    write(prefix+"summary.csv",list(summarize(rows)))
    run.save(REPORT/(prefix+"blind.json"),[packets[k] for k in sorted(packets)])
    write(prefix+"template.csv",[dict(sha=k,**{"pass":"","reason":""}) for k in sorted(packets)])
    print(VERSION,len(rows),"candidate pending",sum(r["candidate"] is None for r in rows),
          "independent",len(official))


if __name__=="__main__":
    main()
