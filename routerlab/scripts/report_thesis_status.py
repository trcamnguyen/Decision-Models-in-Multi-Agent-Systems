"""Build an offline thesis matrix, keeping retired scores out of matched columns."""
from collections import Counter, defaultdict
import csv
import json
from pathlib import Path

from audit_ts_delivery import records
from audit_sandbox_v2 import splits

ROOT=Path(__file__).resolve().parents[1]
OUT=ROOT/"reports/thesis_current"
OLD=ROOT/"runs/litemas_v2/ts_option2_s42/reports"
TS=ROOT/"reports/toolsandbox_sr_v21"
ROUTERS=("jev","nemotron","gemini","deepseek")


def rows(path):
    with path.open(encoding="utf-8-sig") as f:
        return list(csv.DictReader(f))


def write(path,data):
    fields=list(dict.fromkeys(key for row in data for key in row))
    with path.open("w",encoding="utf-8-sig",newline="") as f:
        writer=csv.DictWriter(f,fields)
        writer.writeheader()
        writer.writerows(data)


def arm(m,r):
    return m+"_"+r if r else m


def main():
    if not __debug__:
        raise RuntimeError("Assertions required")
    ids=splits()["test"]
    historical=defaultdict(float)
    for e in json.loads((ROOT/"reports/litemas_v2/sandbox_evidence.json").read_bytes()):
        historical[arm(e["method"],e["router"])]+=e["raw_usd"]
    for row in rows(OLD/"results.csv"):
        assert row["arm"] not in historical
        historical[row["arm"]]=float(row["selected_usd"])
    previous={r["method"]:r for r in rows(TS/"pretest/summary.csv") if r["cohort"]=="historical"}
    seen=defaultdict(set)
    signals=Counter()
    native={"Magentic-One","SkillOrchestra"}
    for cohort,key,_,digest,t,_,_ in records():
        if cohort!="historical":
            continue
        uid=t["task_id"]
        assert uid in ids and uid not in seen[key]
        seen[key].add(uid)
        if key in native:
            signals[key]+=int(any(sum("tool" in e for e in s["observations"])>7 for s in t["trajectory"]))
        elif key in ("Random","Fixed") or key.startswith("M1_"):
            assert t.get("dialogue_adapter")!="ts-user-turn-1"
            signals[key]+=int(bool(t["finalization"].get("response_emitted")))
    assert len(seen)==17 and all(s==ids for s in seen.values())
    assert signals["Magentic-One"]==16 and signals["SkillOrchestra"]==5
    current={arm(r["method"],r["router"]):r for r in rows(TS/"test_review1/summary.csv")}
    assert len(current)==9
    tasks=defaultdict(set)
    for r in rows(TS/"test_review1/episodes.csv"):
        key=arm(r["method"],r["router"])
        assert r["task"] not in tasks[key]
        tasks[key].add(r["task"])
    assert current.keys()==tasks.keys() and all(s==ids for s in tasks.values())
    api=rows(ROOT/"reports/apibank/results.csv")
    matrix=[]
    for r in api:
        is_strict=r["protocol"]=="strict"
        assert int(r["n"])==(447 if is_strict else 242)
        status=("pending" if not r["passed"] else "historical" if r["source"]=="historical"
                else "accuracy" if is_strict else "provisional")
        matrix.append(dict(benchmark="API-Bank",protocol=r["protocol"],method=r["method"],router=r["router"],
             n=r["n"],status=status,passed=r["passed"],rate=r["quality"],similarity="",paid_usd_total="",
             seconds_mean=r["seconds"],tokens_mean=r["tokens"],source=r["source"]))
    assert len(matrix)==29 and sum(bool(r["passed"]) for r in matrix)==27
    budget=[]
    for spec in rows(ROOT/"reports/litemas_v2/matrix.csv"):
        if spec["protocol"]!="toolsandbox":
            continue
        m,r=spec["method"],spec["router"]
        k=arm(m,r)
        entry=dict(benchmark="ToolSandbox",protocol="etp",method=m,router=r,n=73,
                   status="deferred",passed="",rate="",source="M3 optional")
        if k in current:
            v=current[k]
            assert v["n"]==v["candidate_n"]=="73"
            entry.update(status="provisional",passed=v["candidate"],rate=int(v["candidate"])/73,
                         similarity=v["similarity"],tokens_mean=v["tokens"],seconds_mean=v["seconds"],
                         paid_usd_total=v["paid_usd"],source="ts-review-1")
        elif m!="M3":
            proxy=None if m in native else ("M2_"+r if m=="M1" else "Single")
            factor=float(current[proxy]["paid_usd"])/historical[proxy] if proxy else 1.
            estimate=historical[k]*factor
            reason="dispatch_over_7" if m in native else "legacy_dialogue"
            entry.update(status="rerun",source=reason,historical_passed=previous[k]["before"])
            budget.append(dict(method=m,router=r,n=73,reason=reason,
                legacy_final_emitted=signals[k] if proxy else "",over_cap=signals[k] if not proxy else "",
                historical_usd=historical[k],proxy=proxy or "native unchanged cost",factor=factor,
                estimate_usd=estimate,with_30pct_usd=estimate*1.30))
        matrix.append(entry)
    assert len(matrix)==len({(r["benchmark"],r["protocol"],r["method"],r["router"]) for r in matrix})==48
    assert len(budget)==8 and sum(r["legacy_final_emitted"] or 0 for r in budget)==363
    OUT.mkdir(exist_ok=True)
    write(OUT/"matrix.csv",matrix)
    write(OUT/"toolsandbox_budget.csv",budget)
    print(Counter(r["status"] for r in matrix))
    for label,methods in [("shared",{"M1","Fixed","Random"}),("native",native),("all",native|{"M1","Fixed","Random"})]:
        batch=[r for r in budget if r["method"] in methods]
        amount=sum(r["estimate_usd"] for r in batch)
        print(label,len(batch)*73,round(amount,6),round(amount*1.3,6))


if __name__=="__main__":
    main()
