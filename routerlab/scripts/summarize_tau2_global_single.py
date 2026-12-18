"""Validate and summarize a complete paired Global Single run without model calls."""
from collections import Counter
from pathlib import Path
import csv
import json
import hashlib
import math

ROOT = Path(__file__).resolve().parents[1]
BASE = ROOT / "runs/tau2_global/single-qwen35-2b-pilot54-s42"
MODES = ("dual","no_user","no_user_auto")


def read(path):
    return json.loads(path.read_text(encoding="utf8"))


def audit(base=BASE):
    protocol=read(base/"protocol.json")
    expected={row["episode_id"]:(dom,row["canonical_task_id"])
              for dom,ds in protocol["domains"].items() for row in ds["manifest"]["episodes"]}
    assert len(expected)==54 and sorted(protocol["order"])==sorted(expected)
    rows=[]
    for mode in MODES:
        policies=set()
        for eid in protocol["order"]:
            domain,task_id=expected[eid]
            path=base/mode/eid
            result=read(path/"result.json")
            record=read(path/"trajectory.json")
            sim=record["simulation"]
            assert sim["task_id"]==task_id and sim["seed"]==42
            assert result["id"]==eid==record["id"] and result["mode"]==mode.removesuffix("_auto")==record["mode"]
            assert result["domain"]==domain==record["domain"]
            assert result["reward"]==result["reward_info"]["reward"] in (0,1)
            assert result["reason"]==sim["termination_reason"]
            policies.add(hashlib.sha256(sim["policy"].encode()).hexdigest())
            assert result["worker"]["models"]==[protocol["worker"]]
            expected_judge="openai/gpt-5.5" if domain=="airline" else "openai/gpt-5.4-mini"
            assert all(r["model"]==expected_judge and r["provider"]=="OpenAI"
                       for r in result["judge"])
            if mode=="dual":
                assert result["caller"]["models"]==[protocol["caller"]]
                assert result["caller"]["providers"]==["Together"]
            else:
                assert not result["caller"]["calls"]
                assert not any(m["role"]=="user" for m in sim["messages"])
            calls=record["dispatches"]
            raw_calls=[(c["function"]["name"],c["id"]) for m in sim["messages"]
                       if m["role"]=="assistant" and m.get("raw_data")
                       for c in m["raw_data"]["choices"][0]["message"].get("tool_calls") or []
                       if c["function"]["name"]!="done"]
            assert raw_calls==[(c["name"],c["id"]) for c in calls],eid
            failed=[x for x in calls if x["status"]!="ok"]
            errors={m["id"] for m in sim["messages"] if m["role"]=="tool" and m.get("error")}
            unexpected=sum(m["role"]=="tool" and "unexpected keyword argument" in str(m.get("content"))
                           for m in sim["messages"])
            assert all(x["id"] in errors for x in failed),eid
            row=dict(mode=mode,domain=domain,episode_id=eid,task_id=task_id,
                     passed=int(result["reward"]),reason=result["reason"],
                     first_tool=calls[0]["name"] if calls else "",
                     first_wrong=int(bool(calls) and calls[0]["status"]=="wrong_domain"),
                     wrong_domain=result["wrong_domain"],invalid_tool=result["invalid"],
                     tool_calls=len(calls),tool_errors=result["tool_errors"],unexpected_arguments=unexpected,
                     transfer=int(any(x["status"]=="ok" and x["name"].endswith("__transfer_to_human_agents") for x in calls)),
                     worker_calls=result["worker"]["calls"],worker_tokens=result["worker"]["tokens"],
                     caller_calls=result["caller"]["calls"],caller_tokens=result["caller"]["tokens"],
                     caller_usd=result["caller"]["usd"],judge_calls=len(result["judge"]),
                     judge_usd=sum(r["usd"]for r in result["judge"]),
                     runtime_s=round(result["elapsed"],2))
            rows.append(row)
        assert len(policies)==1,mode
    return rows


def summarize(rows):
    overview={}
    for mode in MODES:
        summary=overview[mode]={}
        for dom in ("airline","retail","telecom","all"):
            part=[r for r in rows if r["mode"]==mode and dom in (r["domain"],"all")]
            counts={k:sum(r[k] for r in part) for k in part[0] if isinstance(part[0][k],(float,int))}
            counts.update(n=len(part),term=Counter(r["reason"] for r in part),
                          tasks_wrong=sum(r["wrong_domain"]>0 for r in part),
                          tasks_invalid=sum(r["invalid_tool"]>0 for r in part),
                          tasks_unexpected_arguments=sum(r["unexpected_arguments"]>0 for r in part),
                          wrong_and_failed=sum(r["wrong_domain"]>0 and not r["passed"] for r in part),
                          failures=[r["episode_id"] for r in part if not r["passed"]])
            summary[dom]=counts
    for left,right in (("dual","no_user"),("dual","no_user_auto"),("no_user","no_user_auto")):
        paired=overview[left+"_vs_"+right]={}
        for dom in ("airline","retail","telecom","all"):
            a,b=[{x["episode_id"] for x in rows if x["mode"]==m and dom in (x["domain"],"all") and x["passed"]}
                 for m in (left,right)]
            n=len(a^b)
            p=min(1,2*sum(math.comb(n,i)for i in range(min(len(a-b),len(b-a))+1))/2**n)
            paired[dom]=dict(both=len(a&b),left_only=sorted(a-b),right_only=sorted(b-a),
                             neither=overview["dual"][dom]["n"]-len(a|b),mcnemar_exact=p)
    return overview


def main():
    rows=audit()
    summary=summarize(rows)
    with (BASE/"episodes.csv").open("w",encoding="utf-8-sig",newline="") as f:
        writer=csv.DictWriter(f,fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    (BASE/"metrics.json").write_text(json.dumps(summary,indent=2),encoding="utf8")
    for m in MODES:
        for d,c in summary[m].items():
            print(m,d,c["passed"],c["n"],c["tasks_wrong"],c["wrong_domain"],c["worker_calls"],round(c["caller_usd"]+c["judge_usd"],6))


if __name__=="__main__":
    main()
