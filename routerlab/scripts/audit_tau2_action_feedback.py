"""Offline, matched, no selection by the new outcome or presence of review."""
import csv
import json
from collections import Counter
from pathlib import Path
from unittest.mock import patch

import audit_tau2_jev_litemas as audit
from audit_tau2_feedback import events

BASE = audit.OUT
OUT = BASE.parent/"jev-action-feedback-s42"
read = audit.read
ARMS = ("single","core","action")


def reactions(rows):
    return dict(n=len(rows), delivered=sum(r["received"] for r in rows),
                actions=dict(Counter(r["action"] for r in rows)),
                tokens=sum(r["tokens"] for r in rows))


def main():
    config = read(OUT/"protocol.json")
    assert audit.digest(BASE/"protocol.json") == config["reference"]
    ids = config["selection"]
    reference = list(csv.DictReader((BASE/"paired.csv").read_text(encoding="utf-8-sig").splitlines()))
    assert len(ids) == len(set(ids)) == 13
    assert set(ids) == {r["id"] for r in reference if int(r["core_reviews"])}
    summaries = {}
    rows = []
    for eid in ids:
        if not (OUT/"dual"/eid/"result.json").exists():
            continue
        row = dict(id=eid)
        data = summaries[eid] = {}
        for arm in ARMS:
            root = OUT if arm == "action" else audit.ARMS[arm]
            tag = "single" if arm == "single" else "core"
            with patch.dict(audit.ARMS, {tag:root}):
                stat = audit.stat(eid,tag,config,[])
            t = read(root/"dual"/eid/"trajectory.json")
            data[arm] = dict(stat=stat,reason=t["simulation"]["termination_reason"])
            row[arm] = stat["score"]
            for key in ("agent_errors","tools","reviews","worker_tokens","service_tokens","api_usd","max_steps"):
                row[arm+"_"+key] = stat[key]
            if arm=="single":
                continue
            repairs = events(t,arm=="action")
            first = {}
            for event in repairs:
                r = t["routes"][event["source"]-1]
                calls = r["screen"]["state"]["unexecuted_proposal"]["calls"]
                first.setdefault((r["at"],json.dumps(calls,sort_keys=True)),event)
            assert all("[PRIVATE REVISION" not in (m.get("content") or "") for m in t["simulation"]["messages"])
            data[arm].update(events=repairs,first=reactions(first.values()),
                             direct=reactions([r for r in repairs if r["kind"]=="returned"]),
                             reopened=reactions([r for r in repairs if r["kind"]=="withdrawn"]))
            row[arm+"_responses"] = len(repairs)
            row[arm+"_identical"] = sum(e["action"]=="identical" for e in repairs)
        rows.append(row)
    if not rows:
        return
    totals = {k:sum(r[k] for r in rows) for k in rows[0] if k!="id"}
    result = dict(n=len(rows),total=totals,details=summaries)
    if len(rows) == len(ids):
        result["paired"] = {arm:audit.paired([dict(id=r["id"],core=r["action"],ref=r[arm]) for r in rows],"ref")
                            for arm in ("single","core")}
    for arm in ARMS:
        print(arm, totals[arm], "of",len(rows), "errors", totals[arm+"_agent_errors"],
              "tokens", totals[arm+"_service_tokens"], "USD",round(totals[arm+"_api_usd"],5))
    print(result.get("paired", "pending"))
    (OUT/"audit.json").write_text(json.dumps(result,indent=2),encoding="utf8")
    with (OUT/"paired.csv").open("w",encoding="utf8",newline="") as f:
        writer=csv.DictWriter(f,list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


if __name__=="__main__":
    main()
