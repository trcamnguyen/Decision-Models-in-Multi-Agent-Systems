"""Read only completed native control outputs. Keep review notes separate from hard rules."""
import csv
import hashlib
import json
import math
from pathlib import Path
import sqlite3
from statistics import mean
from collections import Counter
from ts_etp11 import assess,ref,VERSION

ROOT=Path(__file__).resolve().parents[1]
SRC=ROOT/"runs/litemas_v2_1/ts_controls_ds_v1"
DEST=ROOT/"reports/controls_ds_v1"
read=lambda p:json.loads(p.read_bytes())
sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()


def locked(d):
    files=read(d/"locked.json")
    assert all(sha(d/name)==v for name,v in files.items())
    return files


def csvout(filename,rows):
    with (DEST/filename).open("w",encoding="utf-8-sig",newline="") as stream:
        w=csv.DictWriter(stream,list(rows[0]))
        w.writeheader()
        w.writerows(rows)


def main():
    if not __debug__:
        raise RuntimeError("Enable assertions")
    plan=read(SRC/"protocol.json")
    assert plan["source"]==sha(DEST/"parity.json")
    ids=plan["splits"]["test"]
    assert len(set(ids))==len(ids)==73
    scores={}
    if (DEST/"screen.csv").exists():
        with (DEST/"screen.csv").open(encoding="utf-8-sig") as f:
            for r in csv.DictReader(f):
                assert r["sha"] not in scores and r["pass"] in ("0","1") and r["reason"].strip()
                scores[r["sha"]]=r
    rows=[]
    cards={}
    summaries=[]
    with sqlite3.connect((SRC/"billing.sqlite").as_uri()+"?mode=ro",uri=True) as db:
        for key in ("mag","skill"):
            method="Magentic-One" if key=="mag" else "SkillOrchestra"
            part=[]
            for i,task in enumerate(ids,1):
                path=SRC/f"{key}_{i:03d}"
                if not (path/"locked.json").exists():
                    continue
                h=locked(path)["trace.json"]
                assert h not in cards
                t=read(path/"trace.json")
                ev=read(path/"evaluation.json")
                a=read(path/"attempt.json")
                ctx=a["ledger"]["context"]
                assert ctx==t["control_context"] and ctx["method"]==method and ctx["phase"]=="main"
                assert t["task_id"]==task==ev["task_id"]==ctx["task"]
                bill=db.execute("select rid,cost from calls where folder=? and status=200 order by id",
                                (path.name,)).fetchall()
                assert [(x["request_id"],x["billed"]) for x in a["ledger"]["attempts"] if x["used"]]==bill
                assert [x["id"] for x in a["responses"]]==[rid for rid,_ in bill]
                metrics=read(path/"metrics.json")
                m=ev["metrics"]
                verdict=assess(t,m)
                label=scores.get(h)
                provisional=int(label["pass"]) if label else (None if verdict["review"] else verdict["automatic"])
                if verdict["route"] in ("minefield_fail","no_delivery_fail"):
                    assert not provisional
                cards[h]=dict(sha=h,task=task,group=verdict["group"],request=t["dialogue"][:1],
                    available_tools=sorted({n for tools in t["available_tools"].values() for n in tools}),
                    gold=ref.GOLD[task],minefield=m["minefield_similarity"],
                    delivered=[{k:x[k] for k in ("text","reply")} for x in verdict["delivered"]],
                    events=[{k:v.get(k) for k in ("event_id","tool","arguments","result","error","mutation","cached_from")}
                            for v in t["tool_events"]])
                row=dict(episode=path.name,task=task,method=method,sha=h,group=verdict["group"],
                         termination=t["termination_reason"],route=verdict["route"],automatic=verdict["automatic"],
                         review=verdict["review"],reason=label["reason"] if label else verdict["reason"],
                         candidate=provisional,etp=None,similarity=m["similarity"],milestone=m["milestone_similarity"],
                         minefield=m["minefield_similarity"],tokens=metrics["tokens"],seconds=metrics["seconds"],
                         usd=metrics["usd"],paid_usd=math.fsum(c for _,c in bill))
                rows.append(row)
                part.append(row)
            if part:
                n=len(part)
                missing=sum(x["candidate"] is None for x in part)
                passed=sum(x["candidate"] for x in part) if n==73 and missing==0 else None
                summary=dict(method=method,n=n,missing_labels=missing,passed=passed,
                    etp_provisional=passed/n if passed is not None else None,etp_official=None)
                for k in ("similarity","milestone","minefield","tokens","seconds","usd","paid_usd"):
                    values=[x[k] for x in part if x[k] is not None]
                    summary[k+"_n"]=len(values)
                    summary[k]=(math.fsum(values) if k in ("usd","paid_usd") else mean(values)) if len(values)==n else None
                summaries.append(summary)
                print(method,n,"missing",missing,"pass",passed,"paid",round(summary["paid_usd"],6))
    assert scores.keys()<=cards.keys()
    if rows:
        csvout("episodes.csv",rows)
        csvout("summary.csv",summaries)
        csvout("template.csv",[dict(sha=h,**{"pass":"","reason":""}) for h in sorted(cards)])
        with (DEST/"evidence.jsonl").open("w",encoding="utf-8") as f:
            for h in sorted(cards):
                f.write(json.dumps(cards[h],ensure_ascii=False)+"\n")


if __name__=="__main__":
    main()
