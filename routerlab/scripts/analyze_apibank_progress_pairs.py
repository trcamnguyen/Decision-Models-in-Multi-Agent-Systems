"""Offline matched-prefix audit of Nemotron LiteMAS vs Progress on frozen Train-100."""
import csv
import hashlib
import json
from collections import Counter
from pathlib import Path

from routerlab.apibank.progress import features, _inspect

ROOT = Path(__file__).resolve().parents[1]
RUN = ROOT / "runs/apibank/dev100_nemotron_v1"
REPORT = ROOT / "reports/apibank/nemotron_train100"
DEST = REPORT / "behavior"
METHODS = ("jev", "jev_progress")


def load(uid, method, expected):
    raw = (RUN / method / (uid + ".json")).read_bytes()
    assert hashlib.sha256(raw).hexdigest() == expected
    t = json.loads(raw)
    assert (t["episode"], t["mode"]) == (uid, method)
    records = (RUN / "journals" / method / (uid + ".jsonl")).read_bytes().splitlines()
    assert len(records) == len(t["events"])
    for e, line in zip(t["events"],records):
        rec = json.loads(line)
        assert rec["response"]["id"] == e["request_id"] and rec["requested"] == e["requested"]
        if "raw" in e:
            assert (rec["response"]["choices"][0]["message"].get("content") or "") == e["raw"]
        e["payload_hash"] = rec["key"]
    return t


def split(a, b):
    """Ignore differences in confidence or timing that never reach downstream agents."""
    assert a["initial"] == b["initial"]
    for i, (x, y) in enumerate(zip(a["events"], b["events"])):
        assert x["kind"] == y["kind"]
        assert x["state"] == {k:v for k,v in y["state"].items() if k!="progress"}
        assert x.get("prompt") == y.get("prompt")
        if "raw" in x:
            assert x["payload_hash"] == y["payload_hash"]
        if x.get("choice", x.get("raw")) != y.get("choice", y.get("raw")):
            p = y["state"].get("progress", {})
            return dict(event=i, first=x["kind"], base_choice=x.get("choice",""),
                        progress_choice=y.get("choice",""), same_provider=int(x["provider"]==y["provider"]),
                        same_endpoint_model=int(x["requested"]==y["requested"]),
                        error=p.get("error_type"), streak=p.get("consecutive_same_drafts"),
                        previous_failure=p.get("previous_execution_failed"))
    assert len(a["events"]) == len(b["events"]) and a["steps"] == b["steps"]
    return dict(event=None, first="identical", base_choice="", progress_choice="",
                same_provider=None, same_endpoint_model=None, error=None, streak=None, previous_failure=None)


def behavior(t):
    events=t["events"]
    c=Counter()
    for e in events:
        if "raw" in e:
            c["generations"] += 1
            c["reviews"] += int(e["kind"]=="review")
            assert "progress" not in e["state"]
        else:
            p = features(e["state"], 30-c["generations"], c["reviews"])
            if t["mode"] == "jev_progress":
                assert e["state"]["progress"] == p
            if e["kind"]=="screen":
                repeat=p["consecutive_same_drafts"]>=2
                c["drafts"]+=1
                c["repeat_drafts"]+=repeat
                c["repeat_escalations"]+=int(repeat and e["choice"]=="ESCALATE")
                c["escalations"]+=int(e["choice"]=="ESCALATE")
                c["retries_of_failed_action"]+=p["previous_execution_failed"]
                c["failed_escalations"]+=int(p["previous_execution_failed"] and e["choice"]=="ESCALATE")
            elif e["choice"]=="STOP" and not p["schema_valid"]:
                c["invalid_stop"]+=1
    actions=[]
    for step in t["steps"]:
        pred=step["prediction"]
        action=step["action"]
        actions.append((action["name"] or "-")+("!" if action.get("exception") else ""))
        c["budget_end"]+=int(pred["termination"] in ("budget","budget_before_review"))
        tools={tool["name"]: tool["input_parameters"]
               for tool in events[step["event_range"][0]]["state"]["task"]["tools"]}
        ds=pred["drafts"]
        for i,d in enumerate(ds):
            if d.get("verdict")!="REVISE":
                continue
            c["revise"]+=1
            if i+1==len(ds):
                c["revise_no_next"]+=1
                continue
            nxt=ds[i+1]
            assert d["author"]==nxt["author"]
            first,_,err=_inspect(d["call"],tools)
            second,_,err2=_inspect(nxt["call"],tools)
            c["revise_next"]+=1
            c["revise_repeat"]+=int(first==second)
            c["revise_invalid"]+=int(bool(err))
            c["revise_repaired_schema"]+=int(bool(err) and not err2)
    c["actions"]=len(t["steps"])
    c["exceptions"]=sum(bool(s["action"].get("exception")) for s in t["steps"])
    c["repeat_stop"]=int(t["stop"]=="repeat")
    c["covered"]=int(t["proxy"]["reference_covered"])
    c["finish"]=int(t["proxy"]["finish"])
    return c," ".join(actions)


def main():
    lock=json.loads((REPORT/"locked.json").read_bytes())["traces"]
    assert len(lock["jev"])==100 and lock["jev"].keys()==lock["jev_progress"].keys()
    rows=[]
    totals={m:Counter() for m in METHODS}
    for uid in sorted(lock["jev"]):
        a,b=[load(uid,m,lock[m][uid]) for m in METHODS]
        delta=int(b["proxy"]["reference_covered"])-int(a["proxy"]["reference_covered"])
        row=dict(uid=uid,delta=delta,**split(a,b))
        for t,prefix in ((a,"base"),(b,"progress")):
            c,actions=behavior(t)
            totals[t["mode"]].update(c)
            row[prefix+"_stop"]=t["stop"]
            row[prefix+"_actions"]=actions
            row.update({prefix+"_"+key:value for key,value in c.items()})
        rows.append(row)
    DEST.mkdir(parents=True,exist_ok=True)
    fields=list(dict.fromkeys(k for r in rows for k in r))
    with (DEST/"pairs.csv").open("w",encoding="utf8",newline="") as f:
        w=csv.DictWriter(f,fieldnames=fields,restval=0)
        w.writeheader()
        w.writerows(rows)
    (DEST/"totals.json").write_text(json.dumps(totals,indent=2)+"\n",encoding="utf8")
    print(totals)
    print(Counter((r["first"],r["delta"]) for r in rows))
    print(Counter((r["first"],r["same_provider"],r["same_endpoint_model"]) for r in rows))


if __name__=="__main__":
    if not __debug__:
        raise RuntimeError("Assertions required")
    main()
