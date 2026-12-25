"""Rebuild the cross-benchmark thesis tables offline from de-identified paired ratings."""
import argparse
import csv
from collections import defaultdict
from itertools import combinations
from pathlib import Path
from statistics import mean
from routerlab.litemas_v2.analysis import paired,holm,agreement
from report_toolsandbox_grouped_inference import VARIANTS

ROOT=Path(__file__).resolve().parents[1]
R=ROOT/"reports"
OUT=R/"thesis_ai_s42"
TS=R/"ts_complete_s42"
FROZEN=TS/"matrix.csv"
ROUTERS=("jev","nemotron","gemini","deepseek")
BASE=("Single","Fixed","Random","Magentic-One","SkillOrchestra")
LABELS=("judge_a","judge_b","adjudicated","ai_etp")


def rows(file):
    with file.open(encoding="utf-8-sig",newline="") as f:
        return list(csv.DictReader(f))


def write(file,data):
    data=list(data)
    with (OUT/file).open("w",encoding="utf-8-sig",newline="") as f:
        w=csv.DictWriter(f,fieldnames=list(data[0]))
        w.writeheader()
        w.writerows(data)


def export():
    ballots=[]
    for bench,path in [("API-Bank",OUT/"bank_audit.csv"),("ToolSandbox",TS/"audit.csv")]:
        for x in rows(path):
            ballots.append(dict(benchmark=bench,**{k:x[k] for k in
                ("method","router","task","sha","group","previous",*LABELS)}))
    write("ratings.csv",ballots)


def contrasts(strict=False):
    for m in (("M2","M4") if strict else ("M1","M2","M3","M4")):
        if not strict:
            for base in BASE:
                yield "RQ1",m,base,m+" jev"
        for a,b in combinations(ROUTERS[:2] if m=="M3" else ROUTERS,2):
            yield "RQ2",m,m+" "+a,m+" "+b
    for r in ROUTERS:
        for a,b in (("M2","M3"),("M3","M4"),("M2","M4")):
            if "M3" in (a,b) and (strict or r not in ROUTERS[:2]):
                continue
            yield "RQ3","all",a+" "+r,b+" "+r


def label(x):
    return (x["method"]+" "+x["router"]).strip()


def parse(x):
    v={k:int(x[k]) for k in LABELS}
    assert all(val in (0,1) for val in v.values())
    assert v["adjudicated"]==int(v["judge_a"]!=v["judge_b"])
    assert v["adjudicated"] or v["ai_etp"]==v["judge_a"]
    return dict(x,**v,uid=x["task"],quality=v["ai_etp"])


def comparison(bench,protocol,cells):
    families=defaultdict(list)
    for rq,scope,left,right in contrasts(protocol=="strict"):
        a,b=cells[left],cells[right]
        stat=paired(a,b,"quality",strict=protocol=="strict" or bench=="ToolSandbox")
        lo,hi=stat.pop("ci95")
        assert stat["clusters"]==({"strict":150}.get(protocol,242 if bench=="API-Bank" else 29))
        raw={}
        for key in ("judge_a","judge_b"):
            raw[key+"_net"]=sum(x[key] for x in b)-sum(x[key] for x in a) if protocol=="etp" else ""
        families[rq,scope].append(dict(benchmark=bench,protocol=protocol,rq=rq,family=scope,
             left=left,right=right,**stat,ci_low=lo,ci_high=hi,**raw))
    for fam in families.values():
        for x,q in zip(fam,holm([r["p"] for r in fam])):
            yield dict(**x,p_holm=q,planned=len(fam))


def agreement_rows(bench,items):
    groups=defaultdict(list)
    for x in items:
        groups["all"].append(x)
        groups[x["group"]].append(x)
    for group,v in groups.items():
        before=[x for x in v if x["previous"]!=""]
        yield dict(benchmark=bench,group=group,**agreement(*({i:x[k] for i,x in enumerate(v)}
                  for k in ("judge_a","judge_b"))),disagreements=sum(x["adjudicated"] for x in v),
                  previous_n=len(before),changes=sum(int(x["previous"])!=x["quality"] for x in before),
                  gain=sum(x["previous"]=="0" and x["quality"] for x in before),
                  loss=sum(x["previous"]=="1" and not x["quality"] for x in before))


def main():
    votes=[parse(x) for x in rows(OUT/"ratings.csv")]
    assert len(votes)==len({(x["benchmark"],label(x),x["task"]) for x in votes})==6227
    matrix=rows(FROZEN)
    assert len(matrix)==48
    snapshot={(r["protocol"],label(r)):r for r in rows(OUT/"bank_snapshot_9b866a2.csv")}
    for x in matrix:
        x["observed_usd_total"]=x["paid_usd_total"]
        if x["benchmark"]=="API-Bank":
            key=x["protocol"],label(x)
            old=snapshot.pop(key)
            assert (x["passed"],x["n"])==(old["passed"],old["n"])
            x["observed_usd_total"]=old["observed_usd_total"]
    assert set(snapshot)=={("strict","Magentic-One"),("strict","SkillOrchestra")}
    write("strict_supplement.csv",snapshot.values())
    reference=rows(R/"rq2_s42/units.csv")
    inputs={(r["protocol"],label(r),r["uid"]):r for r in reference}
    ts_index={r["sha"]:r for r in rows(TS/"ai_episodes.csv")}
    assert len(ts_index)==1387
    comparisons,checks,groups=[],[],[]
    for bench,protocol,n in (("API-Bank","etp",242),("ToolSandbox","etp",73),("API-Bank","strict",447)):
        cells=defaultdict(list)
        if protocol=="strict":
            for x in reference:
                if x["protocol"]=="strict":
                    cells[label(x)].append(dict(x,quality=int(x["quality"])))
        else:
            items=[x for x in votes if x["benchmark"]==bench]
            checks.extend(agreement_rows(bench,items))
            for x in items:
                if bench=="ToolSandbox":
                    original=ts_index[x["sha"]]
                    assert (label(x),x["task"],x["quality"])==(label(original),original["task"],int(original["ai_etp"]))
                    x["source_id"]=VARIANTS.sub("",x["task"])
                else:
                    x["source_id"]=x["uid"]
                    if x["method"] in ("M1","M2","M3","M4"):
                        prev=inputs[protocol,label(x),x["task"]]
                        assert x["sha"]==prev["sha"] and int(x["previous"])==int(prev["quality"])
                cells[label(x)].append(x)
        subset=[x for x in matrix if x["benchmark"]==bench and x["protocol"]==protocol]
        assert set(cells)=={label(x) for x in subset if not (protocol=="strict" and x["method"]=="A1")}
        ids={v["uid"] for v in next(iter(cells.values()))}
        assert len(ids)==n
        for row in subset:
            row.update(original_status=row["status"],disagreements="",judge_a_pass="",judge_b_pass="")
            if label(row) not in cells:
                continue
            v=cells[label(row)]
            assert len(v)==n and {x["uid"] for x in v}==ids
            passes=sum(x["quality"] for x in v)
            if protocol=="strict" or bench=="ToolSandbox":
                assert passes==int(row["passed"])
            else:
                assert sum(int(x["previous"]) for x in v)==int(row["passed"])
                row.update(previous_passed=row["passed"],status="ai_reviewed",passed=passes,rate=passes/n,
                           ai_passed=passes,ai_rate=passes/n,ai_n=n)
            if protocol=="etp":
                row.update(disagreements=sum(x["adjudicated"] for x in v),
                           judge_a_pass=sum(x["judge_a"] for x in v),judge_b_pass=sum(x["judge_b"] for x in v))
            for axis in (["group","level"] if bench=="API-Bank" and protocol=="etp" else ["group"]):
                buckets=defaultdict(list)
                for x in v:
                    buckets[x["uid"][:2] if axis=="level" else x["group"]].append(x["quality"])
                for group,labels in sorted(buckets.items()):
                    groups.append(dict(benchmark=bench,protocol=protocol,method=row["method"],router=row["router"],
                                       axis=axis,group=group,n=len(labels),passed=sum(labels),rate=mean(labels)))
        if bench=="API-Bank" and protocol=="etp":
            control=[]
            for m in ("M2 jev","M4 jev"):
                stats=paired(cells["A1 jev"],cells[m],"quality")
                lo,hi=stats.pop("ci95")
                control.append(dict(left="A1 jev",right=m,**stats,ci_low=lo,ci_high=hi))
            for item,adj in zip(control,holm([x["p"] for x in control])):
                item["p_holm"]=adj
            write("backbone_exploratory.csv",control)
        comparisons.extend(comparison(bench,protocol,cells))
    assert len(comparisons)==110
    write("matrix.csv",matrix)
    write("agreement.csv",checks)
    write("contrasts.csv",comparisons)
    write("groups.csv",groups)
    write("labels_changed.csv",(x for x in rows(OUT/"ratings.csv") if x["previous"] and x["previous"]!=x["ai_etp"]))
    print(len(votes),"AI-reviewed ETP episodes,",len(comparisons),"paired quality contrasts,",len(matrix),"cells")


if __name__=="__main__":
    if not __debug__:
        raise RuntimeError("Enable assertions")
    parser=argparse.ArgumentParser()
    parser.add_argument("--export-ratings",action="store_true",help="Local only, requires private reasons")
    if parser.parse_args().export_ratings:
        export()
    main()
