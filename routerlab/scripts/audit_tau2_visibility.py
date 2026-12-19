"""Check model inputs, feedback, costs, matched outcomes and closure across all scored runs."""
import csv
import json
from collections import Counter
from pathlib import Path
from unittest.mock import patch

import audit_tau2_action_feedback as check
from audit_tau2_action_feedback import audit, read

FIRST = check.OUT
ROOT = FIRST.parent/"jev-visibility-s42"
RUN = ROOT/"paired"
ARMS = ("single","core","first","repeat","delivery")


def summarize():
    ids = read(FIRST/"protocol.json")["selection"]
    assert len(ids)==len(set(ids))==13
    results = {eid: {} for eid in ids}
    for name, folder in (("first",FIRST),("repeat",RUN/"repeat"),("delivery",RUN/"delivery")):
        if not (folder/"protocol.json").exists():
            continue
        with patch.object(check,"OUT",folder):
            check.main()
        if not (folder/"audit.json").exists():
            continue
        details = read(folder/"audit.json")["details"]
        for eid, arms in details.items():
            if name=="first":
                results[eid].update(single=arms["single"],core=arms["core"])
            results[eid][name]=arms["action"]
    summary={}
    for arm in ARMS:
        entries=[x[arm] for x in results.values() if arm in x]
        if not entries:
            continue
        metrics = ["score","agent_errors","wrong_domain","invalid","non_domain_errors","tools","with_error",
                   "reviews","worker_tokens","service_tokens","elapsed",
                   "api_usd","max_steps","worker_calls","routing","screens","stops","review_usd","router_usd","screen_usd"]
        total={m:sum(x["stat"][m] for x in entries) for m in metrics}
        total["n"]=len(entries)
        total["clean_pass"]=sum(x["stat"]["score"] and not x["stat"]["with_error"] for x in entries)
        total["reviewed"]=sum(x["stat"]["reviews"]>0 for x in entries)
        total["reviewed_pass"]=sum(x["stat"]["reviews"]>0 and x["stat"]["score"] for x in entries)
        if arm!="single":
            total.update(after_write=0, immediate_stop=0, single_expert=0, revise=0, acted_on_review=0,
                         direct_identical=0, reopened_identical=0, delivered=0, revised_tasks=0, revised_pass=0,
                         reappeared=0, new_history=0, eventually_executed=0, passed_screen=0,
                         passed_with_error=0, accepted=0, accepted_with_error=0)
            reactions=Counter()
            directory={"core":check.BASE,"first":FIRST}.get(arm,RUN/arm)
            for eid,data in results.items():
                if arm not in data:
                    continue
                trace=read(directory/"dual"/eid/"trajectory.json")
                routes=trace["routes"]
                total["single_expert"]+=len({r["choice"] for r in routes if r["choice"]!="STOP"})==1
                responses=data[arm]["events"]
                total["revised_tasks"]+=bool(responses)
                total["revised_pass"]+=bool(responses) and data[arm]["stat"]["score"]
                total["acted_on_review"]+=len(responses)
                total["delivered"]+=sum(r["received"] for r in responses)
                total["direct_identical"]+=sum(r["kind"]=="returned" and r["action"]=="identical" for r in responses)
                total["reopened_identical"]+=sum(r["kind"]=="withdrawn" and r["action"]=="identical" for r in responses)
                reactions.update(r["action"] for r in responses)
                def calls(r):
                    return r.get("screen",{}).get("state",{}).get("unexecuted_proposal",{}).get("calls")
                for event in responses:
                    before = routes[event["source"]-1]
                    later = [x for x in routes[event["source"]:] if calls(x)==calls(before)]
                    if later:
                        total["reappeared"]+=1
                        total["new_history"]+=later[0]["at"]!=before["at"]
                        total["eventually_executed"]+=any(x["outcome"]=="executed" for x in later)
                writes = set(read(directory/"protocol.json")["writes"])
                failed = {m["id"] for m in trace["simulation"]["messages"]
                          if m["role"]=="tool" and m["requestor"]=="assistant" and m.get("error")}
                for r in routes:
                    total["revise"]+=r.get("review",{}).get("verdict")=="REVISE"
                    if "screen" in r:
                        assert "delivery" not in r["screen"]["state"]
                        if r["outcome"]=="executed":
                            passed = r["screen"]["choice"]=="PASS"
                            total["passed_screen" if passed else "accepted"]+=1
                            if any(c["id"] in failed for c in r["proposal"]["tool_calls"]):
                                total["passed_with_error" if passed else "accepted_with_error"]+=1
                    if "state" not in r:
                        continue
                    view = r["state"]
                    ev = view["public_events"]
                    after = len(ev)>=2 and ev[-1]["source"]=="tool" and any(
                        c["name"] in writes for c in ev[-2].get("calls",[]))
                    assert ("delivery" in view)==(arm=="delivery" and after)
                    total["after_write"]+=after
                    total["immediate_stop"]+=after and r["choice"]=="STOP"
            total["reactions"]=dict(reactions)
        summary[arm]=total
    if not all(len(data)==len(ARMS) for data in results.values()):
        print("Partial data only")
        return
    matched=[]
    for eid,entries in results.items():
        row={"id":eid}
        for a in ARMS:
            row[a]=entries[a]["stat"]["score"]
            row[a+"_errors"]=entries[a]["stat"]["agent_errors"]
            row[a+"_review"]=entries[a]["stat"]["reviews"]
            row[a+"_reason"]=entries[a]["reason"]
        matched.append(row)
    paired={}
    for arm in ("first","repeat","delivery"):
        for ref in ("single","core","first","repeat"):
            if ref==arm or ARMS.index(ref)>ARMS.index(arm):
                continue
            paired[arm+"_vs_"+ref]=audit.paired([dict(id=r["id"],core=r[arm],control=r[ref]) for r in matched],"control")
    with (RUN/"matched.csv").open("w",encoding="utf8",newline="") as f:
        writer=csv.DictWriter(f,list(matched[0]))
        writer.writeheader()
        writer.writerows(matched)
    (RUN/"summary.json").write_text(json.dumps(dict(totals=summary,paired=paired),indent=2),encoding="utf8")
    print("Full matched table",len(matched))


if __name__=="__main__":
    summarize()
