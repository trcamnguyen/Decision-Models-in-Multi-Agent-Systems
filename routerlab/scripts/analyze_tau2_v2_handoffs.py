"""Secondary paired diagnostics. Run after summarize_tau2_v2.py."""
import csv
import json
import math
from statistics import median
from summarize_tau2_v2 import OUT, ARMS, read


def counts(trace):
    messages=trace["simulation"]["messages"]
    results={t["id"]:t for t in messages if t["role"]=="tool" and t["requestor"]=="assistant"}
    roles=iter(trace["routes"])
    seen={}
    total=duplicates=foreign=0
    for i,msg in enumerate(messages):
        if not i or msg["role"]!="assistant":
            continue
        role=next(roles)["role"]
        for c in msg.get("tool_calls") or []:
            if not c["name"].startswith(("get_","find_","search_","list_")):
                continue
            if c["id"] not in results or results[c["id"]]["error"]:
                continue
            key=(c["name"],json.dumps(c["arguments"],sort_keys=True))
            total+=1
            if key in seen:
                duplicates+=1
                foreign+=role!=seen[key]
            seen[key]=role
    return total,duplicates,foreign


def compare(data,control,field):
    differences=[row["shared"][field]-row[control][field] for row in data.values()]
    lower=sum(x<0 for x in differences)
    higher=sum(x>0 for x in differences)
    n=lower+higher
    return dict(lower=lower,higher=higher,ties=len(data)-n,median_delta=median(differences),
                sign_test_two_sided=min(1,2*sum(math.comb(n,i) for i in range(min(lower,higher)+1))/2**n))


def main():
    wide=read(OUT/"protocol.json")["wide"]
    data={e:{} for e in wide}
    with (OUT/"diagnostics.csv").open(encoding="utf8") as stream:
        for row in csv.DictReader(stream):
            e,a=row["id"],row["arm"]
            if e not in data:
                continue
            metrics={k:int(row[k]) for k in ("passed","routes","retained","worker_calls","worker_tokens",
                     "router_tokens","tool_errors","cross_id_links","cross_exposure_turns","switches")}
            metrics["api_usd"]=sum(float(row[k]) for k in ("caller_usd","router_usd","judge_usd"))
            metrics["reads"],metrics["repeat_reads"],metrics["repeat_across_roles"]=counts(read(OUT/a/"dual"/e/"trajectory.json"))
            data[e][a]=metrics
    groups={"all":data,"all_pass":{e:r for e,r in data.items() if all(r[a]["passed"] for a in ARMS)}}
    summary={}
    for group,items in groups.items():
        if not items:
            continue
        fields=next(iter(items.values()))["shared"]
        totals={a:{k:sum(r[a][k] for r in items.values()) for k in fields} for a in ARMS}
        effects={a:{k:compare(items,a,k) for k in ("reads","worker_calls","repeat_reads","tool_errors")} for a in ARMS[1:]}
        summary[group]=dict(n=len(items),totals=totals,effects=effects)
    (OUT/"handoffs.json").write_text(json.dumps(dict(summary=summary,episodes=data),indent=2),encoding="utf8")
    print(summary)


if __name__=="__main__":
    main()
