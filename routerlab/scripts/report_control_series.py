"""Create a new results snapshot from completed series. Do not rewrite historical rows in place."""
import csv
from collections import Counter
import hashlib
import json
from audit_control_series import R,ROOT,S,read,inspect_series
import score_control_series as score

def rows(path):
    with path.open(encoding="utf-8-sig",newline="") as f:
        return list(csv.DictReader(f))

def main():
    assert (S/"complete.json").exists()
    inspect_series()
    score.main()
    tests=read(S/"protocol.json")["splits"]["test"]
    source=S/"selected"
    for name in ("book.json","scores.json"):
        assert hashlib.sha256((source/name).read_bytes()).hexdigest()==read(source/"locked.json")[name]
        (R/name).write_bytes((source/name).read_bytes())
    parent=read(S/"learn/book.json")["metadata"]["learning_stats"]
    book=read(source/"book.json")["metadata"]
    assert len(parent["fit"])==43 and len(book["learning_stats"]["validation"])==13
    assert not set(tests).intersection(parent["fit"]+book["learning_stats"]["validation"])
    assert book["learning_stats"]["selected"]==read(source/"scores.json")["winner"]
    details=[]
    for uid in sorted((S).glob("exp_*/bundle.json")):
        item=read(uid)
        ts=item["trajectories"]
        assert len(ts)%2==0
        record=dict(task=item["query_id"],pairs=len(ts)//2)
        for mode in ("search","act","verify","answer"):
            pair=[x for x in ts if x["varied_mode"]==mode]
            assert len(pair) in (0,2)
            if pair:
                a,b=pair
                assert a["varied_agent_id"]!=b["varied_agent_id"]
                i=a["metadata"]["pivot"]
                assert i==b["metadata"]["pivot"] and a["steps"][i]["input_text"]==b["steps"][i]["input_text"]
            record[mode]="" if not pair else int(a["task_success"]!=b["task_success"])
        details.append(record)
    assert [x["task"] for x in details]==parent["fit"]
    assert {m:sum(d[m] or 0 for d in details) for m in parent["contrasts"]}==parent["contrasts"]
    score.csvout("exploration.csv",details)
    episodes=rows(R/"episodes.csv")
    old=rows(ROOT/"reports/toolsandbox_sr_v21/test_review1/episodes.csv")
    summaries={x["method"]:x for x in rows(R/"summary.csv")}
    assert len(summaries)==2 and len(episodes)==146
    assert all(row["candidate"] in {"1","0"} for row in episodes)
    prior=rows(ROOT/"reports/thesis_current/matrix.csv")
    bank=read(ROOT/"runs/apibank/controls_ds_v1/magentic_results/summary.json")
    assert bank["n"]==242 and bank["seed"]==42 and bank["method"]=="Magentic-One"
    for x in prior:
        if x["protocol"]!="etp":
            continue
        if x["benchmark"]=="ToolSandbox" and x["method"] in summaries:
            m=summaries[x["method"]]
            assert x["n"]==m["n"]=="73"
            x.update(status="provisional",passed=m["passed"],rate=m["etp_provisional"],
                     similarity=m["similarity"],paid_usd_total=m["paid_usd"],seconds_mean=m["seconds"],
                     tokens_mean=m["tokens"],source="ts_controls_ds_v1")
        elif x["benchmark"]=="API-Bank" and x["method"]=="Magentic-One":
            x.update(status="provisional",passed=bank["passed"],rate=bank["accuracy"],
                     paid_usd_total=bank["cost_observed_usd"],seconds_mean=bank["mean_seconds"],
                     tokens_mean=bank["mean_tokens"],source="controls_ds_v1/magentic_results")
    paired=[]
    groups=[]
    def index(data):
        assert sorted(x["task"] for x in data)==tests
        return {x["task"]:x for x in data}
    refs={key:index([x for x in old if x["method"]==key and (key=="Single" or x["router"]=="deepseek")])
          for key in ("Single","M2","M4")}
    refs.update({key:index([x for x in episodes if x["method"]==key]) for key in summaries})
    for method,results in refs.items():
        for label in sorted({x["group"] for x in results.values()}):
            items=[x for x in results.values() if x["group"]==label]
            groups.append(dict(method=method,group=label,n=len(items),passed=sum(int(x["candidate"]) for x in items)))
        if method in summaries:
            for baseline in ("Single","M2","M4"):
                other=refs[baseline]
                assert all(results[t]["group"]==other[t]["group"] for t in tests)
                c=Counter((int(results[t]["candidate"]),int(other[t]["candidate"])) for t in tests)
                paired.append(dict(method=method,reference=baseline,n=len(tests),both_pass=c[1,1],
                                   method_only=c[1,0],reference_only=c[0,1],both_fail=c[0,0]))
    assert len(prior)==48
    for name,items in (("matrix",prior),("groups",groups),("paired",paired)):
        score.csvout(name+".csv",items)
    print(Counter(x["status"] for x in prior))

if __name__=="__main__":
    main()
