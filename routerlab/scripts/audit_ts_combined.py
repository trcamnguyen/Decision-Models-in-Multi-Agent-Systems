"""No inference. Audit completed validation or preview locked episodes only."""
import argparse
from collections import Counter
from contextlib import closing
import csv
import json
import sqlite3
from statistics import mean
from jsonschema import Draft202012Validator

import audit_ts_sr_pilot as old
from score_ts_sr_pilot_etp import ref, factual_verdict
from routerlab import ts_combined as adapter, ts_sr_journal, ts_sr_adapter, ts_sr_flat
from routerlab.litemas_v2.metrics import Ledger, prices, tokens
from routerlab.litemas_v2.toolsandbox import REPAIR
from routerlab.toolsandbox.parsing import OUTCOME_ARTIFACT_SCHEMA

SRC = old.SRC.parent/adapter.RUN
OUT = old.OUT.parent/"combined"


def load(path):
    with path.open(encoding="utf-8-sig",newline="") as f:
        return list(csv.DictReader(f))


def write(name,rows):
    if not rows:
        return
    with (OUT/(name+".csv")).open("w",encoding="utf-8-sig",newline="") as f:
        writer = csv.DictWriter(f,fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def delivered(t):
    # Keep the original finalization-based score separately. A question can
    # itself be the last delivered message if the user explicitly ended.
    final = ref.reply(t)
    if not final and t["termination_reason"]=="user_end":
        e = t["trajectory"][-1]["executor"]
        assert e["message_delivery"]=="clarification_question"
        return e["artifact"]["message_to_user"]
    return final


def schema_check():
    """Structural witnesses only. Do not infer model preferences from validation."""
    assert '{"type":"response","content":string}' in REPAIR
    fmt=ts_sr_adapter.output_format([{"function":{"parameters":{"type":"object"}}}],1)
    flat=ts_sr_flat.flat_format(fmt)["json_schema"]["schema"]
    native=Draft202012Validator(OUTCOME_ARTIFACT_SCHEMA)
    check=Draft202012Validator(flat)
    report=dict(status="needs_input",message_to_user="Which contact?",evidence_event_ids=[],blocked_tool=None)
    assert check.is_valid(report)
    assert not check.is_valid(dict(type="response",content=json.dumps(report)))
    assert not check.is_valid(dict(type="response",content="Which contact?"))
    assert check.is_valid(dict(type="tool_calls",actions=[dict(action_id=0,arguments={})]))
    counts={}
    for label,root in (("prior",old.SRC),("combined",SRC)):
        stat=Counter()
        for path in root.glob("*/trace.json"):
            for item in old.read(path)["framework"]["checks"]:
                if "sr_raw" not in item:
                    continue
                try:
                    obj=json.loads(item["sr_raw"])
                except ValueError:
                    stat["malformed"]+=1
                    continue
                stat["native" if native.is_valid(obj) else obj.get("type","other")]+=1
        counts[label]=dict(stat)
    (OUT/"schema_check.json").write_text(json.dumps(counts,indent=2)+"\n",encoding="utf-8")


def audit(partial=False):
    if not __debug__:
        raise RuntimeError("Enable assertions")
    meta=old.read(SRC/"protocol.json")
    assert meta["version"]==adapter.VERSION and len(meta["queue"])==52
    assert len({(c["router"],c["task"]) for c in meta["queue"]})==52
    for name,expected in meta["files"].items():
        candidates=[root/name for root in (old.ROOT/"scripts",old.ROOT/"src/routerlab",
                    old.ROOT/"configs/litemas",OUT,adapter.MANIFEST.parent)]
        assert any(f.is_file() and old.sha(f)==expected for f in candidates),name
    base={r["episode"]:r for r in load(old.OUT/"etp.csv")}
    assert len(base)==52 and sum(int(b["etp"]) for b in base.values())==34
    ratings={} if partial else {r["key"]:r for r in load(OUT/"assessment.csv")}
    manual={} if partial else {r["episode"]:r for r in load(OUT/"answers.csv")}
    assessed=set()
    episodes,repairs,other,turns=[],[],[],[]
    with closing(sqlite3.connect((SRC/"billing.sqlite").as_uri()+"?mode=ro",uri=True)) as db:
        for i,ctx in enumerate(meta["queue"],1):
            folder=SRC/f"{i:02d}_{ctx['router']}"
            if partial and not (folder/"locked.json").exists():
                continue
            ep,pairs,missing=old.inspect(folder,ctx,expected_version=adapter.VERSION)
            t=old.read(folder/"trace.json")
            m=old.read(folder/"evaluation.json")["metrics"]
            ledger=Ledger(**old.read(folder/"attempt.json")["ledger"])
            previous=base[folder.name]
            assert previous["task"]==ep["task"] and previous["router"]==ep["router"]
            assert previous["trace_sha256"]==old.sha(old.SRC/folder.name/"trace.json")
            charges=db.execute("select request,rid,status,cost from calls where folder=? order by id",
                               (folder.name,)).fetchall()
            assert len(charges)==len(ledger.attempts)
            assert [(key,rid) for key,rid,status,cost in charges if status==200]==[
                (r["request"],r["reply"]["id"]) for r in old.lines(folder/"responses.jsonl")]
            assert all(cost is not None and cost>=0 for _,_,_,cost in charges)
            used=[a for a in ledger.attempts if a["used"]]
            assert all(abs(cost-(a.get("billed") or 0))<1e-10
                       for (*_,cost),a in zip(charges,ledger.attempts))
            sim=[a for a in used if a["role"]=="simulator"]
            assert len(sim)==len(t["simulator_turns"])
            assert t["usage"].get("user_simulator_input_tokens",0)==sum(a["usage"]["prompt_tokens"] for a in sim)
            assert t["usage"].get("user_simulator_output_tokens",0)==sum(a["usage"]["completion_tokens"] for a in sim)
            ev=ts_sr_journal.events(t)
            uid=ep["task"]
            group=ref.GOLD[uid]["group"]
            answer=delivered(t)
            verdict=ref.hard_verdict(uid,t,m,ev,answer)
            if verdict is None and group=="factual_answer":
                verdict=factual_verdict(uid,answer,ev)
            if verdict is None:
                assessed.add(folder.name)
                if not partial:
                    item=manual[folder.name]
                    assert item["trace_sha256"]==ep["trace_sha256"] and item["reason"]
                    verdict={"pass":int(item["etp"]),"reason":item["reason"]}
            result=None if verdict is None else int(verdict["pass"])
            for j,s in enumerate(t["trajectory"]):
                if "user_turn" not in s:
                    continue
                turn=s["user_turn"]
                if s.get("turn_complete"):
                    assert s["action"]=="STOP" and s["finalization"]["response_emitted"]
                    assert not s["termination"] and not turn["ended"]
                    nxt=t["trajectory"][j+1]["router_state"]
                    assert nxt["completion"]=="open" and not nxt["pending_reply"]
                    assert nxt["user_dialogue"][-1]["content"]==turn["reply"]
                    assert nxt["budget"]==s["router_state"]["budget"]
                elif turn["ended"]:
                    assert j==len(t["trajectory"])-1
            for j,turn in enumerate(t["simulator_turns"]):
                turns.append(dict(episode=folder.name,index=j,reply=turn["reply"],ended=turn["ended"]))
                if turn["ended"]:
                    assert j==len(sim)-1
            ep.update(group=group,old_etp=int(previous["etp"]),etp=result,
                      change=None if result is None else result-int(previous["etp"]),
                      reason=verdict["reason"] if verdict else "Review delivered answer",
                      answer=answer,milestone=m["milestone_similarity"],minefield=m["minefield_similarity"],
                      simulator=len(sim),user_end=sum(z["ended"] for z in t["simulator_turns"]),
                      continue_after_stop=sum(bool(s.get("turn_complete")) for s in t["trajectory"]),
                      journal_extra=len(t["framework"]["event_journal"]["missing_events"]),
                      paid_usd=sum(x[-1] for x in charges),simulator_usd=sum(a["billed"] for a in sim),
                      seconds=ledger.metrics(prices())["seconds"],
                      tokens=sum(sum(tokens(a["usage"])) for a in used),
                      simulator_tokens=sum(a["usage"]["prompt_tokens"]+a["usage"]["completion_tokens"] for a in sim))
            for pair in pairs:
                pair["identical"]=pair["before"]==pair["after"]
                if pair["observed"]=="unconfirmed" and pair["kind"]=="batch":
                    assert pair["step"]==len(t["trajectory"])-1
                    batch=json.loads(pair["after"])
                    actual=[dict(name=z.get("agent_facing_tool",z["tool"]),arguments=z["arguments"])
                            for z in t["framework"]["event_journal"]["missing_events"]]
                    if any(actual[j:j+len(batch)]==batch for j in range(len(actual))):
                        pair["observed"]="matching_batch_in_failed_dispatch_journal"
                if not partial:
                    label=ratings[pair["key"]]
                    assert label["rating"] in ("F","P","N","U") and label["reason"]
                    pair.update(label)
            episodes.append(ep)
            repairs.extend(pairs)
            other.extend(missing)
        if not partial:
            schema_check()
            assert set(manual)==assessed and len(ratings)==len(repairs)
            summary=old.read(SRC/"summary.json")
            assert len(episodes)==summary["episodes"]==52 and summary["incomplete"]==summary["pending"]==0
            assert abs(sum(e["paid_usd"] for e in episodes)-summary["paid_usd"])<1e-9
            assert summary["paid_usd"]<=meta["cap"]<=.50
            assert db.execute("select count(*) from calls where status=200").fetchone()[0]==sum(e["calls"] for e in episodes)
            for name,rows in (("episodes",episodes),("repairs",repairs),("unpaired",other),("turns",turns)):
                write(name,rows)
    print(len(episodes),Counter(e["termination"] for e in episodes),len(repairs),Counter(x.get("rating") for x in repairs))
    print("Manual",sorted(assessed))
    for k in ["jev","nemotron","gemini","deepseek","all"]:
        subset=[e for e in episodes if k in ("all",e["router"])]
        if subset:
            print(k,Counter(e["etp"] for e in subset),Counter(e["change"] for e in subset),
                  round(mean(e["similarity"] for e in subset),4),round(sum(e["paid_usd"] for e in subset),6))
    return episodes,repairs


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--partial",action="store_true")
    audit(parser.parse_args().partial)
