"""Count private generation, screen and reviewer calls in addition to native logged costs."""
import json
from collections import Counter
from unittest.mock import patch
from audit_tau2_visibility import read, audit, FIRST, RUN as COMPARE

ROOT = FIRST.parent/"jev-quote-s42"
OUT = ROOT/"native"


def main():
    cfg=read(OUT/"protocol.json")
    ids=cfg["selection"]
    probe=read(ROOT/"summary.json")
    assert set(ids)=={r["key"].rsplit("-",1)[0] for r in probe} and len(ids)==6
    totals={}
    rows=[]
    for eid in ids:
        folder=OUT/"dual"/eid
        if not (folder/"result.json").exists():
            continue
        row=dict(id=eid)
        for arm,root in (("single",audit.ARMS["single"]),("core",audit.OUT),("first",FIRST),
                         ("repeat",COMPARE/"repeat"),("delivery",COMPARE/"delivery"),("quote",OUT)):
            tag="single" if arm=="single" else "core"
            with patch.dict(audit.ARMS,{tag:root}):
                stat=audit.stat(eid,tag,cfg,[])
            row[arm]=stat["score"]
            metrics=totals.setdefault(arm,Counter())
            for key in ("score","agent_errors","tools","reviews","service_tokens","api_usd","max_steps"):
                metrics[key]+=stat[key]
        trace=read(folder/"trajectory.json")
        events=[]
        before_write=True
        history=trace["simulation"]["messages"]
        assert not any("[PRIVATE REVISION" in (m.get("content") or "") for m in history)
        for i,r in enumerate(trace["routes"],1):
            if "proposal" in r:
                before_write=False
            if "quote" not in r:
                continue
            assert before_write
            quote=r["quote"]
            gate=quote["gate"]
            assert all(int(e["ref"][1:])<r["at"] for e in gate["state"]["public_events"])
            metrics["gates"]+=1
            usage=gate["usage"]
            metrics["service_tokens"]+=usage["input_tokens"]+usage["output_tokens"]
            metrics["api_usd"]+=usage["cost_usd"]
            event=dict(route=i,at=r["at"],choice=gate["choice"])
            if "raw" in quote:
                assert gate["choice"]=="ESCALATE"
                raw=quote["raw"]["raw_data"]
                assert raw["provider"]=="Together" and raw["model"]==cfg["reviewer"]
                metrics["quote_reviews"]+=1
                event["verdict"]=quote["review"]["verdict"]
                metrics["api_usd"]+=raw["usage"]["cost"]
                metrics["service_tokens"]+=raw["usage"]["total_tokens"]
            if "replacement" in quote:
                assert event["verdict"]=="REVISE"
                final=quote["replacement"]
                assert final["raw_data"]["model"]==cfg["paired"]["worker"]
                # Native log already includes the replacement. Add the private draft only.
                metrics["extra_worker_tokens"]+=quote["draft"]["raw_data"]["usage"]["total_tokens"]
                metrics["service_tokens"]+=quote["draft"]["raw_data"]["usage"]["total_tokens"]
                metrics["replaced"]+=1
                assert any(m.get("content")==final["content"] for m in history if m["role"]=="assistant")
                assert not any((m.get("raw_data") or {}).get("id")==quote["draft"]["raw_data"]["id"]
                               for m in history if m["role"]=="assistant")
            events.append(event)
        row["events"]=events
        rows.append(row)
    print(len(rows),"episodes")
    for arm,total in totals.items():
        print(arm,dict(total))
    if len(rows)==len(ids):
        (OUT/"audit.json").write_text(json.dumps(dict(rows=rows,totals=totals),indent=2),encoding="utf8")


if __name__=="__main__":
    main()
