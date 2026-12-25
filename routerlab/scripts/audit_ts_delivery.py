"""Read-only, matched ToolSandbox audit. Do not write into the original runs."""
import csv
from collections import Counter, defaultdict
from dataclasses import asdict
import json
from audit_sandbox_v2 import episode_hash, splits
from audit_ts_combined import load, old, ref
from routerlab.ts_delivery import reply_evidence

ROOT=old.ROOT
OUT=old.OUT.parent/"pretest"


def save(name,rows):
    with (OUT/(name+".csv")).open("w",encoding="utf-8-sig",newline="") as f:
        w=csv.DictWriter(f,fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)


def records():
    for version,folder,report in [
        ("pilot", old.SRC,"etp"),("combined",old.SRC.parent/"ts_combined_validation_s42","episodes"),
        ("aligned",old.SRC.parent/"ts_aligned_validation_s42","episodes")]:
        for e in load(OUT.parent/version/(report+".csv")):
            path=folder/e["episode"]/"trace.json"
            assert old.sha(path)==e["trace_sha256"]
            t=old.read(path)
            assert t["task_id"]==e["task"]
            yield version,"M4_"+e["router"],e["episode"],e["trace_sha256"],t,float(e["minefield"]),int(e["etp"])
    base=ROOT/"runs/litemas_v2/ts_option2_s42"
    for e in load(base/"reports/episodes.csv"):
        d=base/"episodes"/e["arm"]/e["task"]
        if (d/"resumed/locked.json").exists():
            d=d/"resumed"
        path=d/"trace.json"
        assert old.sha(path)==e["sha"]
        t=old.read(path)
        assert t["task_id"]==e["task"]
        yield "historical",e["arm"],e["task"],e["sha"],t,float(e["minefield"]),int(e["etp"])
    grouped=defaultdict(list)
    for e in old.read(ROOT/"reports/litemas_v2/sandbox_evidence.json"):
        grouped[e["path"]].append(e)
    for source,rows in grouped.items():
        path=ROOT/source
        if path.suffix==".jsonl":
            traces={t["task_id"]:t for t in old.lines(path)}
            scores={t["task_id"]:t for t in old.lines(path.with_name("private_eval.jsonl"))}
        else:
            obj=old.read(path)
            traces={obj["trace"]["task_id"]:obj["trace"]}
            scores={obj["evaluation"]["task_id"]:obj["evaluation"]}
        for e in rows:
            uid=e["uid"]
            t=traces[uid]
            assert episode_hash([t,scores[uid]])==e["sha"]
            method=e["method"]+("_"+e["router"] if e["router"] else "")
            yield "historical",method,uid,e["sha"],t,float(e["minefield_similarity"]),int(e["quality"])


def run():
    if not __debug__:
        raise RuntimeError("Enable assertions")
    OUT.mkdir(parents=True,exist_ok=True)
    inventory=splits()
    results=[]
    groups=defaultdict(set)
    review=[]
    for cohort,method,name,digest,t,mine,etp in records():
        uid=t["task_id"]
        ids=groups[cohort,method]
        assert uid not in ids
        ids.add(uid)
        group=ref.GOLD[uid]["group"]
        disposition,sent=reply_evidence(t,group,mine)
        last=sent[-1] if sent else None
        terminal=t["finalization"]
        prior=terminal.get("text") if "dialogue" in t else ref.reply(t)
        if cohort in ("combined","aligned") and t["termination_reason"]=="user_end":
            prior=t["trajectory"][-1]["executor"]["artifact"]["message_to_user"]
        if prior:
            assert last and last.text==prior
        info=dict(cohort=cohort,method=method,episode=name,task=uid,group=group,etp_before=etp,
                  minefield=mine,route=disposition,sent=len(sent),last_kind=last.kind if last else "",
                  missed=int(bool(last and not prior)),sha=digest)
        results.append(info)
        if disposition=="review_dialogue":
            review.append(dict(info,dialogue=json.dumps([asdict(x) for x in sent],ensure_ascii=False)))
    for (cohort,method),ids in groups.items():
        assert ids==inventory["test" if cohort=="historical" else "validation"],(cohort,method)
    assert len(groups)==29 and len(results)==1397
    labels=load(OUT/"delivery_labels.csv")
    index={x["sha"]:x for x in labels}
    assert len(index)==len(labels)==len(review)
    assert set(index)=={x["sha"] for x in review}
    for item in results+review:
        label=index.get(item["sha"]) if item["route"]=="review_dialogue" else None
        if label:
            assert label["candidate"] in ("0","1") and label["reason"]
        if item["route"] in ("minefield_fail","no_delivery_fail"):
            assert item["etp_before"]==0
        item.update(candidate=int(label["candidate"]) if label else item["etp_before"],
                    reason=label["reason"] if label else "unchanged",reviewed=int(bool(label)))
    save("inventory",results)
    save("review",review)
    summary=[]
    for cohort,method in sorted(groups):
        section=[x for x in results if x["cohort"]==cohort and x["method"]==method]
        summary.append(dict(cohort=cohort,method=method,n=len(section),
                            before=sum(x["etp_before"] for x in section),
                            candidate=sum(x["candidate"] for x in section),
                            reviewed=sum(x["reviewed"] for x in section)))
    save("summary",summary)
    print(len(results),len(groups),len(review),Counter((x["cohort"],x["route"]) for x in results))
    print(Counter((x["cohort"],x["method"],x["group"]) for x in review))
    return results,review


if __name__=="__main__":
    run()
