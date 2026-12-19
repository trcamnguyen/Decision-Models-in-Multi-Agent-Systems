"""Read-only by default. Use --export to save de-identified matched CSVs after all 54 scores."""
import argparse
import csv
import json
from collections import Counter
from math import comb

import audit_tau2_jev_litemas as audit
from audit_tau2_feedback import events

ROOT, BASE, read = audit.ROOT, audit.BASE, audit.read
PROBES = BASE / "v4-probe55-s42"
REF = audit.OUT / "probe55"
ARMS = dict(single="single", v1="jev", v3="jev-v3", v31="mammoth-v31",
            v32="mammoth-v32", core="jev-litemas-core", v4="v4-jev-qwen2b-review4b")
FOLDERS = {k: BASE / (v + ("" if k=="v4" else "-qwen35-2b") + "-pilot54-s42")
           for k,v in ARMS.items()}
ERRORS = {"airline-041-7","airline-021-19","retail-011-9"}
CONTROLS = {"airline-041-11","retail-074-7","retail-035-13","retail-114-10",
            "retail-114-13","telecom-018-9"}


def export(name, rows):
    with (ROOT / "docs" / ("TAU2_V4_" + name + ".csv")).open("w",encoding="utf8",newline="") as f:
        w=csv.DictWriter(f,fieldnames=list(rows[0]),lineterminator="\n")
        w.writeheader()
        w.writerows(rows)


def probes():
    protocol=read(PROBES / "protocol.json")
    assert audit.digest(ROOT/"scripts/probe_tau2_v4.py")==protocol["source"]
    rows=[]
    cost=0
    for key,sha in sorted(protocol["states"].items()):
        path=REF/(key+".json")
        assert sha==audit.digest(path)
        past=read(path)
        folder=PROBES/key
        screen=past["screen"]
        state=screen["state"]
        task,idx=key.rsplit("-",1)
        old=read(FOLDERS["v32"]/"dual"/task/"trajectory.json")
        draft=old["routes"][int(idx)-1]["proposal"]["tool_calls"]
        assert state["unexecuted_proposal"]["calls"]==[dict(name=c["name"],args=c["arguments"]) for c in draft]
        outputs=[m for m in old["simulation"]["messages"] if m["role"]=="tool"
                 and m.get("id") in {c["id"] for c in draft}]
        assert len(outputs)==len(draft) and any(m["error"] for m in outputs)==(key in ERRORS)
        row=dict(id=key,group="error" if key in ERRORS else "control" if key in CONTROLS else "unlabelled",
                 deepseek=past["review"]["verdict"],binary=screen["choice"])
        for name in ("2B","4B","evidence4B"):
            x=read(folder/(name+".json"))
            assert x["raw"]["model"]=="Qwen/Qwen3.5-"+name[-2:]
            row[name]=x["review"]["verdict"]
            row[name+"_refs_valid"]=int(x["valid_refs"])
        for name in ("pre","mask","meta","post2B","post4B"):
            x=read(folder/(name+".json"))
            assert not x["metadata"].get("refusal") and not x["metadata"].get("input_truncated")
            expected=state
            if name=="meta":
                expected=dict(state,review={"status":"received"})
            elif name.startswith("post"):
                rv=read(folder/(name[4:]+".json"))["review"]
                expected=dict(state,review={k:rv[k] for k in ("verdict","issue","evidence")})
            assert x["state"]==expected
            row[name]=x["choice"]
            cost+=x["usage"]["cost_usd"]
        row["v4"]="EXECUTE" if row["binary"]=="PASS" else row["post4B"]
        row["original_tool_error"]=int(any(m["error"] for m in outputs))
        for name in ("fixdirect","fix2B","fix4B"):
            file=folder/(name+".json")
            row[name]=read(file)["action"] if file.exists() else ""
        rows.append(row)
    assert len(rows)==55 and len({r["id"].rsplit("-",1)[0] for r in rows})==36
    assert ERRORS|CONTROLS <= {r["id"] for r in rows}
    for k in ("2B","4B","evidence4B","deepseek","pre","mask","meta","post2B","post4B","binary","v4"):
        print(k,*(dict(Counter(r[k] for r in rows if m is None or r["group"]==m)) for m in (None,"error","control")))
    print("Probe API",round(cost,6))
    return rows


def stats(task,arm,cfg,details):
    folder=FOLDERS[arm]/"dual"/task
    t=read(folder/"trajectory.json")
    r=read(folder/"result.json")
    assert r["reward"] in (0,1) and r["worker"]["models"]==["Qwen/Qwen3.5-2B"]
    assert r["caller"]["providers"]==["Together"]
    original=read(folder.parents[1]/"protocol.json") if arm=="core" else cfg
    s=audit.stat(task,arm,original,[])
    if arm=="core":
        assert t["simulation"]["task_id"]==read(FOLDERS["v4"]/"dual"/task/"trajectory.json")["simulation"]["task_id"]
    s["clean"]=int(s["score"] and not s["agent_errors"])
    s["timeouts"]=int(r["reason"]=="timeout")
    if arm!="v4":
        return s
    dispatched={c["id"] for c in t["dispatches"]}
    public={c["id"]:c["arguments"] for m in t["simulation"]["messages"]
            if m["role"]=="assistant" for c in m.get("tool_calls") or []}
    changes={v["source"]:v["action"] for v in events(t,True)}
    assert s["drafts"]==s["screens"]
    seen=set()
    for i,z in enumerate(t["routes"],1):
        for item in (z,z.get("screen",{}),z.get("post",{})):
            md=item.get("metadata",{})
            assert not md.get("refusal") and not md.get("input_truncated")
        if "proposal" not in z:
            continue
        screen=z["screen"]
        calls=z["proposal"]["tool_calls"]
        assert [dict(name=c["name"],args=c["arguments"]) for c in calls]==screen["state"]["unexecuted_proposal"]["calls"]
        ran=z["outcome"]=="executed"
        for c in calls:
            assert (c["id"] in dispatched)==(c["id"] in public)==ran
            if ran:
                assert public[c["id"]]==c["arguments"]
        key=(z["at"],json.dumps(screen["state"]["unexecuted_proposal"],sort_keys=True))
        row=dict(task=task,route=i,tool=calls[0]["name"],gate=screen["choice"],
                 repeated_at_same_history=int(key in seen),
                 verdict="",issue="",valid_refs="",final="",outcome=z["outcome"],
                 next_same_author=changes.get(i,""),score=s["score"])
        seen.add(key)
        if "slm_review" in z:
            assert screen["choice"]=="ESCALATE"
            rv=z["slm_review"]
            assert rv["raw"]["model"]==cfg["reviewer"]
            post=z["post"]
            signal={k:rv["review"][k] for k in ("verdict","issue","evidence")}
            assert post["state"]==dict(screen["state"],review=signal)
            assert ran==(post["choice"]=="EXECUTE")
            if post["choice"]=="REVISE":
                assert z["review"]["feedback"]==rv["review"]["finding"]
            row.update(verdict=signal["verdict"],issue=signal["issue"],
                       valid_refs=int(rv["valid_refs"]),final=post["choice"])
            s["reviews"]+=1
            s["review_tokens"]+=rv["raw"]["usage"]["total_tokens"]
            u=post["usage"]
            s["router_tokens"]+=u["input_tokens"]+u["output_tokens"]
            s["api_usd"]+=u["cost_usd"]
        else:
            assert z["outcome"]=="pending" or (ran and screen["choice"]=="PASS")
        details.append(row)
    s["service_tokens"]=sum(s[k+"_tokens"] for k in ("worker","screen","router","review"))
    return s


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--export",action="store_true")
    args=parser.parse_args()
    replay=probes()
    cfg=read(FOLDERS["v4"]/"protocol.json")
    ids={p.parent.name for p in (FOLDERS["v4"]/"dual").glob("*/result.json")}
    assert len(ids)<=54
    if args.export:
        assert len(ids)==54
    audit.ARMS.update(FOLDERS)
    paired=[dict(id=k) for k in sorted(ids)]
    details=[]
    for arm,d in FOLDERS.items():
        if arm!="v4":
            assert len(list((d/"dual").glob("*/result.json")))==54
        total=Counter()
        domains=Counter()
        for row in paired:
            s=stats(row["id"],arm,cfg,details)
            total.update(s)
            domains[row["id"].split("-")[0]]+=s["score"]
            row[arm]=s["score"]
            row[arm+"_errors"]=s["agent_errors"]
            if arm=="v4":
                for k in ("screens","reviews","repairs","service_tokens","api_usd","max_steps","timeouts"):
                    row[k]=s[k]
        print(arm,dict(domains),*(round(total[k],5) for k in ("score","clean","agent_errors","tools",
              "worker_calls","service_tokens","api_usd","screens","reviews","max_steps","wrong_domain","timeouts")))
    for arm in list(ARMS)[:-1]:
        win=[r["id"] for r in paired if r["v4"]>r[arm]]
        loss=[r["id"] for r in paired if r["v4"]<r[arm]]
        n=len(win)+len(loss)
        p=min(1,2*sum(comb(n,i) for i in range(min(len(win),len(loss))+1))/2**n)
        print(arm,len(win),len(loss),round(p,4),win+loss if arm=="single" else "")
    print("Scored",len(ids),"Drafts",len(details),Counter((r["verdict"],r["final"]) for r in details))
    print(Counter((r["outcome"],r["next_same_author"]) for r in details))
    print("By review exposure (win=1, loss=-1)",Counter((bool(r["reviews"]),r["v4"]-r["single"]) for r in paired))
    print("Review counts",Counter(r["task"] for r in details if r["verdict"]))
    print("Repeated drafts reviewed",sum(r["repeated_at_same_history"] for r in details if r["verdict"]))
    print("Same-author responses",Counter((r["repeated_at_same_history"],r["next_same_author"])
                                          for r in details if r["next_same_author"]))
    prior=ROOT/"docs/TAU2_JEV_ACTION_MATCHED.csv"
    if prior.exists() and len(ids)==54:
        with prior.open(encoding="utf-8-sig",newline="") as f:
            subset=list(csv.DictReader(f))
        matched=[r for r in paired if r["id"] in {x["id"] for x in subset}]
        assert len(matched)==len(subset)==13
        print("Prior subset: score, errors, reviews")
        for arm in ("first","repeat"):
            print(arm,[sum(int(r[arm+k]) for r in subset) for k in ("","_errors","_review")])
        print("v4",[sum(r[k] for r in matched) for k in ("v4","v4_errors","reviews")])
    if args.export:
        export("PROBE55",replay)
        export("MATCHED54",paired)
        export("DRAFTS",details)


if __name__=="__main__":
    main()
