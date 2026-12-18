"""Offline, matched Pilot54 audit. Never calls an inference endpoint."""
from collections import Counter
import csv
import json
import math
from summarize_tau2_v3 import ROOT, BASE, V1, V2, OUT as V3, LOCK, read, digest, inspect

V31 = BASE/"mammoth-v31-qwen35-2b-pilot54-s42"


def audit_state(record, run):
    public = [m for m in record["simulation"]["messages"]
              if not (m["role"]=="user" and m.get("tool_calls") or
                      m["role"]=="tool" and m["requestor"] != "assistant")]
    budget = run["budget"]["max_steps"]+1
    for r in record["routes"]:
        state = r["state"]
        assert 0 < state["remaining_native_steps"] < budget
        budget = state["remaining_native_steps"]
        assert "mammoth" in r["metadata"]["resolved_model"].lower()
        assert not r["metadata"]["refusal"] and not r["metadata"]["input_truncated"]
        events = state["public_events"]
        assert [e["ref"] for e in events] == [f"e{i}" for i,m in enumerate(public[:r["at"]])
            if m["role"] != "assistant" or m.get("tool_calls") or i>=r["at"]-10]
        for e in events:
            m = public[int(e["ref"][1:])]
            assert e["source"] == m["role"]
            if m.get("tool_calls"):
                assert "text" not in e
                assert [c["args"] for c in e["calls"]] == [c["arguments"] for c in m["tool_calls"]]
            elif not e.get("clipped"):
                assert e["text"] == (m["content"] or "")
            else:
                assert m["role"] == "tool"


def audit31(record,result,run):
    audit_state(record,run)
    # The original audit expects V3 recent_events. Richer events checked above.
    for r in record["routes"]:
        r["state"]["recent_events"] = r["state"]["public_events"]
        for e in r["state"]["public_events"]:
            if e.get("calls"):
                e["text"] = ""
    return inspect(record,result,run)


def paired(rows,arm,other):
    wins = [r["id"] for r in rows if r[arm]>r[other]]
    losses = [r["id"] for r in rows if r[arm]<r[other]]
    k = len(wins)+len(losses)
    return dict(n=len(rows),passed=sum(r[arm] for r in rows),other=sum(r[other] for r in rows),
                wins=wins,losses=losses,both=sum(r[arm]==r[other]==1 for r in rows),
                neither=sum(r[arm]==r[other]==0 for r in rows),
                p=min(1,2*sum(math.comb(k,i) for i in range(min(len(wins),len(losses))+1))/2**k))


def summarize(out,arm,check,other_versions):
    run,lock = read(out/"protocol.json"), read(LOCK)
    assert digest(LOCK)==run["baseline_sha256"]
    for group in (run["sources"],run["references"],lock["sha256"]):
        for f,h in group.items():
            assert digest(ROOT/f)==h, f
    p = run["paired"]
    ids = p["order"]
    assert p==read(V3/"protocol.json")["paired"]
    assert len(ids)==len(set(ids))==54 and ids==list(lock["scores"])
    tasks = {r["episode_id"]:r["canonical_task_id"] for src in p["domains"].values()
             for r in src["manifest"]["episodes"]}
    for name in ("trajectory.json","result.json"):
        assert sorted(f.parent.name for f in out.glob("*/*/"+name))==sorted(ids)
    rows, notes = [], []
    refs = dict(v1=V1/"dual",v2=V2/"shared"/"dual",v3=V3/"dual",**other_versions)
    for eid in ids:
        root = out/"dual"/eid
        tr,res = read(root/"trajectory.json"),read(root/"result.json")
        assert tr["id"]==res["id"]==eid and tr["mode"]==res["mode"]=="dual"
        assert tr["domain"]==res["domain"]==eid.split("-")[0]
        assert tr["simulation"]["task_id"]==tasks[eid] and tr["simulation"]["seed"]==42
        detail,support = check(tr,res,run)
        notes.extend(support)
        scores = {k:int(read(v/eid/"result.json")["reward"]) for k,v in refs.items()}
        scores[arm]=int(res["reward"])
        rows.append(dict(id=eid,domain=res["domain"],single=int(lock["scores"][eid]),
                         **scores,reason=res["reason"],**detail))
    summary = {}
    for dom in ("airline","retail","telecom","all"):
        sub = [r for r in rows if dom in (r["domain"],"all")]
        summary[dom] = {k:paired(sub,arm,k) for k in ("single",*refs)}
    summary["totals"] = {k:sum(r[k] for r in rows) for k,x in rows[0].items() if isinstance(x,(int,float))}
    summary["termination"] = dict(Counter(r["reason"] for r in rows))
    summary["tasks_with_consultation"] = sum(r["analyst"]+r["reviewer"]>0 for r in rows)
    summary["tasks_with_delivery"] = sum(r["delivered_notes"]>0 for r in rows)
    summary["status"] = dict(Counter(n["status"] for n in notes))
    with (out/"paired.csv").open("w",encoding="utf8",newline="") as f:
        w=csv.DictWriter(f,fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    for name,data in (("summary.json",summary),("findings.json",notes)):
        (out/name).write_text(json.dumps(data,indent=2,ensure_ascii=False),encoding="utf8")
    print(summary["all"]["single"],summary["totals"],summary["status"])


if __name__=="__main__":
    summarize(V31,"v31",audit31,{})
