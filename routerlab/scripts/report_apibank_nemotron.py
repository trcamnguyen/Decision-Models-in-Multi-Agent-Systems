"""Read-only replay and paired Train-100 diagnostics. Never send requests."""
import argparse
import csv
import json
import math
import os
import re
from collections import Counter
from pathlib import Path
from unittest.mock import patch

import run_apibank_nemotron as n
from routerlab.apibank.data import digest, read, save

METHODS = n.train.METHODS
REPORT = Path(__file__).resolve().parents[1] / "reports/apibank/nemotron_train100"
METRICS = ("reference_covered", "finish", "covered_and_finished")
COSTS = ("expert_usd", "review_usd", "decision_usd", "usd")


def exact(w, l):
    k = w+l
    return min(1., 2*sum(math.comb(k, i) for i in range(min(w,l)+1))/2**k)


def compare(rows):
    by = {(r["uid"], r["method"]): r for r in rows}
    ids = sorted({r["uid"] for r in rows})
    for i,j in [(0,1),(1,2),(0,2)]:
        a,b = METHODS[i],METHODS[j]
        for metric in METRICS:
            pairs = [(uid,by[uid,a][metric],by[uid,b][metric]) for uid in ids]
            wins = [u for u,x,y in pairs if y>x]
            losses = [u for u,x,y in pairs if y<x]
            yield dict(base=a, variant=b, metric=metric, wins=len(wins), losses=len(losses),
                       ties=len(ids)-len(wins)-len(losses), delta_pp=100*(len(wins)-len(losses))/len(ids),
                       exact_p=exact(len(wins),len(losses)), gained=" ".join(wins), lost=" ".join(losses))


def adjust(pairs):
    """Holm correction across three contrasts, separately for each diagnostic."""
    for metric in METRICS:
        values = sorted((r for r in pairs if r["metric"]==metric), key=lambda r:r["exact_p"])
        upper = 0
        for i,r in enumerate(values):
            upper = max(upper, (len(values)-i)*r["exact_p"])
            r["holm_within_metric"] = min(1.,upper)


def diagnostics(events, steps):
    """Classify literal tool names before scoring. Keep draft and execution rates distinct."""
    counts = dict(drafts=0, draft_placeholder=0, draft_unavailable_search=0,
                  draft_visible_api=0, draft_finish=0, draft_other=0,
                  executed_placeholder=0, executed_unavailable_search=0,
                  executed_visible_api=0, passed_bad_name=0, escalated_bad_name=0)

    def category(text, state):
        names = {t["name"] for t in state["task"]["tools"]}
        match = re.match(r"\s*\[\s*(\w+)\s*\(", text or "")
        name = match.group(1) if match else None
        if name == "ToolName" and name not in names:
            return "placeholder"
        if name == "ToolSearcher":
            return "other" if name in names else "unavailable_search"
        if name == "Finish":
            return "finish"
        return "visible_api" if name in names else "other"

    for i,e in enumerate(events):
        if e["requested"] != n.backend.EXPERT:
            continue
        kind = category(e["raw"],e["state"])
        counts["drafts"] += 1
        counts["draft_"+kind] += 1
        screen = events[i+1]
        assert screen["kind"]=="screen"
        if kind in ("placeholder","unavailable_search"):
            counts["passed_bad_name" if screen["choice"]=="PASS" else "escalated_bad_name"] += 1
    for step in steps:
        event = events[step["event_range"][0]]
        key = "executed_"+category(step["prediction"]["call"],event["state"])
        if key in counts:
            counts[key] += 1
    return counts


def audit(folder, uid, method, task, bank, fixture):
    path = folder/method/(uid+".json")
    original = read(path)
    assert (original["episode"],original["mode"]) == (uid,method)
    transport = n.Transport(folder,method,uid,None,None)
    client = n.Client(transport)
    with patch.object(n.backend,"post_json",transport):
        result = n.dev.run(task,bank,fixture,client,method)
    assert not transport.records
    for e in original["events"] + client.events:
        e.pop("seconds")
    original.pop("seconds")
    replay = dict(episode=uid, mode=method, events=client.events, **result)
    assert original == json.loads(json.dumps(replay)), (uid,method,"replay mismatch")
    events = client.events
    counts = n.train.scores([original])
    assert not counts["unknown_usage"] and counts["generations"]<=30 and counts["steps"]<=10
    assert counts["decisions"]+counts["generations"] == len(events) == len(transport.entries)
    assert counts["masked"] == 0 or method == METHODS[2]
    proxy = original["proxy"]
    totals = Counter()
    for e in events:
        requested = e["requested"]
        if e["kind"] in ("screen","next_action"):
            assert requested in (n.FREE,n.MODEL)
            if requested==n.FREE:
                assert e["usd"] == 0
            totals["decision_usd"]+=e["usd"]
        elif e["kind"]=="review":
            assert requested==n.backend.REVIEWER
            totals["review_usd"]+=e["usd"]
        else:
            assert requested==n.backend.EXPERT
            totals["expert_usd"]+=e["usd"]
    row = dict(uid=uid, level=task["level"], method=method, stop=original["stop"],
               reference_covered=int(proxy["reference_covered"]),finish=int(proxy["finish"]),
               covered_and_finished=int(proxy["reference_covered"] and proxy["finish"]),
               repeat_success=proxy["repeat_success"],unmatched=proxy["unmatched"],
               repeated_task=int(proxy["repeat_success"]>0),masked_task=int(counts["masked"]>0),
               free=transport.entries.count(n.FREE),paid=transport.entries.count(n.MODEL),
               input_tokens=sum(e["input"] or 0 for e in events),output_tokens=sum(e["output"] or 0 for e in events))
    for key in ("steps","generations","reviews","decisions","masked","generation_limit","usd"):
        row[key]=counts[key]
    for key in COSTS[:-1]:
        row[key]=totals[key]
    row.update(diagnostics(events,original["steps"]))
    row["escalate"] = sum(e.get("choice")=="ESCALATE" for e in events)
    for option in ("binder","proposer","verifier","STOP"):
        row["masked_"+option] = sum(d["masked"] and d["choice"]==option
                                     for d in result.get("decisions",[]))
    row["free_input"] = sum(e["input"] for e in events if e["requested"]==n.FREE)
    row["paid_input"] = sum(e["input"] for e in events if e["requested"]==n.MODEL)
    return row, events


def aggregate(rows):
    for level in ("all",1,2,3):
        for method in METHODS:
            group = [r for r in rows if r["method"]==method and level in ("all",r["level"])]
            if not group:
                continue
            total = dict(method=method,level=level,tasks=len(group))
            for key in group[0]:
                if key not in ("uid","level","method","stop"):
                    total[key] = sum(r[key] for r in group)
            yield total


def table(path, rows):
    with path.open("w",encoding="utf8",newline="") as f:
        out = csv.DictWriter(f,fieldnames=list(rows[0]))
        out.writeheader()
        for row in rows:
            out.writerow({k:round(v,11) if type(v)==float else v for k,v in row.items()})


def report(folder=n.OUT,partial=False):
    protocol = read(folder/"protocol.json")
    expected = dict(n.train.protocol(protocol["max_usd"]),router=n.MODEL,free=n.FREE,
                    endpoint=n.ENDPOINT,runner_sha=digest(Path(n.__file__).read_bytes()))
    assert protocol==expected
    tasks,banks,fixtures = n.dev.load()
    rows,hashes,providers,ids = [],{},{},set()
    for method in METHODS:
        files = sorted((folder/method).glob("T*.json"))
        if not partial:
            assert {p.stem for p in files}==set(tasks)
            hashes[method]={p.stem:digest(p.read_bytes()) for p in files}
            assert read(folder/method/"locked.json")==hashes[method]
        for path in files:
            uid = path.stem
            task=tasks[uid]
            row,events=audit(folder,uid,method,task,banks.get(str(task["level"]),{}),fixtures[uid])
            rows.append(row)
            for e in events:
                key=(e["requested"],e["model"],e["provider"])
                v=providers.setdefault(key,Counter())
                v["requests"]+=1
                v["usd"]+=e["usd"]
                if e["request_id"]:
                    assert e["request_id"] not in ids
                    ids.add(e["request_id"])
    if not partial:
        # Estimate only the extra cost of the free requests at this run's observed token rate.
        rate=sum(r["decision_usd"] for r in rows)/sum(r["paid_input"] for r in rows)
        for row in rows:
            assert math.isclose(row["decision_usd"],rate*row["paid_input"],abs_tol=1e-8)
            row["estimated_all_paid_usd"]=row["usd"]+rate*row["free_input"]
    groups = list(aggregate(rows))
    print("Replayed",len(rows))
    for r in groups[:3]:
        print(r)
    if partial:
        return
    assert len(rows)==300
    meter=read(folder/"meter.json")
    assert meter["inflight"]==meter["unknown"]==0
    for field in ("free","paid","generations"):
        assert sum(r[field] for r in rows)==meter["gen" if field=="generations" else field]
    assert math.isclose(sum(r["usd"] for r in rows),meter["cost"],abs_tol=1e-8)
    assert meter["free"]+meter["paid"]+meter["gen"]+meter["errors"]==meter["requests"]
    quota=[json.loads(s) for s in (folder/"quota.jsonl").read_bytes().splitlines()]
    cutoff = next((q["time"] for q in quota if q["remaining"]==0),None)
    decisions = {n.MODEL:set(),n.FREE:set()}
    for path in (folder/"journals").glob("*/*.jsonl"):
        for line in path.read_bytes().splitlines():
            rec=json.loads(line)
            if rec["requested"] in decisions:
                decisions[rec["requested"]].add(rec["response"]["model"])
                if rec["requested"]==n.MODEL:
                    assert cutoff and rec["time"]>=cutoff
    pairs=list(compare(rows))
    adjust(pairs)
    free_tasks = {r["uid"] for r in rows if r["free"]}
    paid_tasks = {r["uid"] for r in rows if r["paid"]}
    tiers = []
    for name, selected in [("all_free", free_tasks - paid_tasks),
                           ("mixed", free_tasks & paid_tasks), ("all_paid", paid_tasks - free_tasks)]:
        if not selected:
            continue
        subset = [r for r in rows if r["uid"] in selected]
        for pair in compare(subset):
            tiers.append(dict(tier=name, tasks=len(selected), **pair))
    REPORT.mkdir(parents=True, exist_ok=True)
    table(REPORT/"summary.csv",groups)
    table(REPORT/"episodes.csv",rows)
    table(REPORT/"paired.csv",pairs)
    table(REPORT/"by_tier.csv",tiers)
    table(REPORT/"providers.csv",[dict(requested=k[0],returned=k[1],provider=k[2],**v)
                                 for k,v in sorted(providers.items())])
    save(REPORT/"locked.json",dict(protocol_sha=digest((folder/"protocol.json").read_bytes()),
         manifest_sha=protocol["manifest"],traces=hashes,models={k:sorted(v) for k,v in decisions.items()},
         free_exhausted_utc=cutoff,requests=meter["requests"],errors=meter["errors"],
         tables={p.name:digest(p.read_bytes()) for p in REPORT.glob("*.csv")}))
    print("Paired",[(p["metric"],p["wins"],p["losses"]) for p in pairs])
    print("Cost",meter["cost"],"Models",decisions)


if __name__=="__main__":
    if not __debug__:
        raise RuntimeError("Assertions required")
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--partial",action="store_true",help="Replay completed traces only, write nothing")
    args=parser.parse_args()
    with patch.dict(os.environ,OPENROUTER_API_KEY="offline"), patch.object(
        n.requests.Session,"request",side_effect=AssertionError("Offline only")):
        report(partial=args.partial)
