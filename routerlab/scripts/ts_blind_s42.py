"""Mask all current ToolSandbox test systems and reconcile independent AI ballots.

The input to each reviewer has public evidence, rubric criteria and opaque random
identifiers only. The private join key, trace hashes and method identities stay here.
"""
import argparse
import csv
import hashlib
import json
from pathlib import Path
from random import SystemRandom
from collections import defaultdict
from secrets import token_hex
from routerlab.ts_delivery import deliveries
from ts_etp11 import events, ref

ROOT = Path(__file__).resolve().parents[1]
R = ROOT/"reports"
D = ROOT/"runs/litemas_v2_1"
RUN = "ts_complete_s42"
OUT = R/RUN
BLIND = OUT/"review"
PRIVATE = D/RUN/"review_private"
RUBRICS = ("TOOL_SANDBOX_END_TASK_PASS_RUBRIC_V1_VI.md", "TOOLSANDBOX_ETP_1_1_VI.md")


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def read(path):
    return json.loads(path.read_bytes())


def rows(path):
    with path.open(encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def save(path, data):
    path.parent.mkdir(exist_ok=True,parents=True)
    path.write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding="utf-8")


def write(path, data):
    path.parent.mkdir(exist_ok=True,parents=True)
    with path.open("w",encoding="utf-8-sig",newline="") as f:
        w=csv.DictWriter(f,fieldnames=list(data[0]))
        w.writeheader()
        w.writerows(data)


def inputs():
    from ts_recover_s42 import target
    for directory, csvfile in [
        ("ts_review1_test_s42", R/"toolsandbox_sr_v21/test_review1/episodes.csv"),
        ("ts_m1_rq2_s42", R/"rq2_s42/m1/partial_episodes.csv"),
        ("ts_controls_ds_v1", R/"controls_ds_v1/episodes.csv"),
        ("ts_skill_paper_s42/corrected", R/"skill_paper_s42/corrected/test.csv")]:
        for row in rows(csvfile):
            if directory=="ts_controls_ds_v1" and row["method"]!="Magentic-One":
                continue
            yield D/directory/row["episode"], row.get("method","SkillOrchestra"), row.get("router",""), row["sha"]
    for i,ctx in enumerate(read(D/RUN/"protocol.json")["queue"],1):
        folder=target(D/RUN/f"{i:03d}_{ctx['method']}_{ctx['router'] or 'base'}")
        if (folder/"locked.json").exists():
            assert read(folder/"context.json")==ctx
            yield folder,ctx["method"],ctx["router"],read(folder/"locked.json")["trace.json"]


def evidence(folder, expected):
    lock=read(folder/"locked.json")
    assert lock["trace.json"]==expected
    for file in ("trace.json","evaluation.json","metrics.json"):
        assert digest(folder/file)==lock[file],folder
    t=read(folder/"trace.json")
    uid=t["task_id"]
    e=read(folder/"evaluation.json")
    assert e["task_id"]==uid
    m=e["metrics"]
    if "dialogue" in t:
        tools=t["available_tools"]
        initial=[t["dialogue"][0]]
        calls=t["tool_events"]
    else:
        first=t["trajectory"][0]["router_state"]
        initial=first["user_dialogue"]
        tools=first["available_tools_by_role"]
        calls=events(t)
        assert t["dialogue_adapter"]=="ts-user-turn-1"
    assert initial and all(x["role"]=="user" for x in initial),folder
    assert len(calls)==t["tool_calls"]<=16 and t["executor_steps"]<=12
    packet=dict(request=[x["content"] for x in initial], group=ref.GOLD[uid]["group"],
                available_tools=sorted({x for group in tools.values() for x in group}),
                gold=ref.GOLD[uid], minefield=m["minefield_similarity"],
                delivered=[dict(text=x.text,reply=x.reply) for x in deliveries(t)],
                events=[{k:c.get(k) for k in ("event_id","tool","arguments","result","error","mutation","cached_from")}
                        for c in calls])
    # A task's ID may itself be a valid public tool name (e.g. convert_currency).
    assert not {"task_id","task","method","router","sha","score","candidate","similarity"} & packet.keys()
    metrics=read(folder/"metrics.json")
    if (folder/"recovery.json").exists() and not read(folder/"recovery.json")["latency_valid"]:
        metrics["seconds"]=None
    return packet,dict(task=uid,group=packet["group"],similarity=m["similarity"],
           deliveries=len(packet["delivered"]),
           milestone=m["milestone_similarity"],minefield=packet["minefield"],
           seconds=metrics.get("seconds"),tokens=metrics.get("tokens"),usd=metrics.get("usd"),
           paid_usd=metrics.get("paid_usd"),folder=folder.relative_to(D).as_posix(),sha=expected)


def inventory():
    ids={x["task_id"] for x in read(ROOT/"runs/toolsandbox/native-systems/paired-s42/manifests/test.json")["episodes"]}
    assert len(ids)==73
    cases, cells={},defaultdict(set)
    for folder,method,router,sha in inputs():
        packet,info=evidence(folder,sha)
        key=method,router
        assert info["task"] in ids and info["task"] not in cells[key] and sha not in cases
        cells[key].add(info["task"])
        cases[sha]=(packet,dict(info,method=method,router=router))
    assert len(cells)<=19 and all(len(ts)<=73 for ts in cells.values())
    print("Verified",len(cases),{m+" "+r:len(ts) for (m,r),ts in cells.items()})
    return cases


def seal_records(reviewer, pairs):
    target=BLIND/reviewer
    target.mkdir(exist_ok=False,parents=True)
    mapping={token_hex(12):sha for sha in pairs}
    assert len(mapping)==len(pairs)
    ordered=list(mapping)
    SystemRandom().shuffle(ordered)
    path=target/"cases.jsonl"
    with path.open("w",encoding="utf-8") as f:
        for k in ordered:
            f.write(json.dumps(dict(case=k,**pairs[mapping[k]]),ensure_ascii=False)+"\n")
    instruction="\n\n".join((ROOT/"docs"/name).read_text(encoding="utf-8") for name in RUBRICS)
    rule=target/"rubric.md"
    rule.write_text(instruction,encoding="utf-8")
    save(PRIVATE/(reviewer+".json"),dict(mapping=mapping,data=digest(path),rules=digest(rule)))


def seal():
    if (PRIVATE/"inventory.json").exists():
        raise RuntimeError("Blind cohort already fixed")
    summary=read(D/RUN/"summary.json")
    assert not summary["pending"] and not summary["halt"]
    cases=inventory()
    supplementary=sum((D/info["folder"]/"recovery.json").exists() for _,info in cases.values())
    assert len(cases)==949+summary["complete"]+supplementary
    assert len(cases)==19*73 or summary["blocked"] or summary["failed"] or summary["committed"]+.025>summary["cap"]
    save(PRIVATE/"inventory.json",{k:v[1] for k,v in cases.items()})
    for who in ("A","B"):
        seal_records(who,{k:v[0] for k,v in cases.items()})


def load_ratings(who):
    lock=read(PRIVATE/(who+".json"))
    target=BLIND/who
    assert digest(target/"cases.jsonl")==lock["data"] and digest(target/"rubric.md")==lock["rules"]
    ratings={}
    for row in rows(target/"ballot.csv"):
        key=lock["mapping"][row["case"]]
        assert key not in ratings and row["pass"] in ("0","1") and row["reason"].strip(),row["case"]
        ratings[key]=int(row["pass"])
    assert set(ratings)==set(lock["mapping"].values())
    return ratings


def adjudicate():
    inv=read(PRIVATE/"inventory.json")
    a,b=map(load_ratings,"AB")
    assert inv.keys()==a.keys()==b.keys()
    differing={s for s in a if a[s]!=b[s]}
    print(len(a),"cases",len(differing),"disagreements")
    extra={s:evidence(D/inv[s]["folder"],s)[0] for s in differing}
    seal_records("C",extra)
    save(PRIVATE/"independent.json",{who:digest(BLIND/who/"ballot.csv") for who in "AB"})


def reconcile():
    inv=read(PRIVATE/"inventory.json")
    a,b,c=map(load_ratings,"ABC")
    assert inv.keys()==a.keys()==b.keys()
    assert read(PRIVATE/"independent.json")=={who:digest(BLIND/who/"ballot.csv") for who in "AB"}
    assert set(c)=={s for s in a if a[s]!=b[s]}
    verdict={s:c.get(s,a[s]) for s in a}
    assert all(not verdict[s] for s,x in inv.items() if x["minefield"]>0)
    assert all(not verdict[s] for s,x in inv.items()
               if x.get("deliveries")==0 and x["group"]!="state_change")
    return [dict(**x,judge_a=a[s],judge_b=b[s],adjudicated=int(s in c),ai_etp=verdict[s])
            for s,x in inv.items()]


if __name__=="__main__":
    if not __debug__:
        raise RuntimeError("Requires assertions")
    parser=argparse.ArgumentParser()
    parser.add_argument("action",choices=("check","seal","adjudicate","resolve"))
    action=parser.parse_args().action
    if action=="check":
        inventory()
    elif action=="seal":
        seal()
    elif action=="adjudicate":
        adjudicate()
    else:
        write(OUT/"ai_episodes.csv",reconcile())
