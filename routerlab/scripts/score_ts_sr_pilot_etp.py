"""ETP-v1 validation audit. Keep observed and independently replay-verified columns separate."""
import sys
from collections import Counter
from statistics import mean
from audit_ts_sr_pilot import audit, ROOT, OUT, SRC, read, write

sys.path.insert(0,str(ROOT/"runs/toolsandbox/operation-audit"))
from report_full_observe_repeats import ref, factual_verdict


def main():
    assert __debug__
    episodes, _ = audit()
    verified = {r["episode"]:r for r in read(OUT/"verified_replay.json")}
    assert set(verified)=={"29_deepseek","30_jev"}
    scores=[]
    for row in episodes:
        name=row["episode"]
        t=read(SRC/name/"trace.json")
        m=read(SRC/name/"evaluation.json")["metrics"]
        uid=t["task_id"]
        group=ref.GOLD[uid]["group"]
        ev, reply = ref.tool_events(t), ref.reply(t)
        verdict=ref.hard_verdict(uid,t,m,ev,reply)
        method="v1"
        if verdict is None and group=="factual_answer":
            verdict=factual_verdict(uid,reply,ev)
        if verdict is None:
            # These four delivered answers were individually reviewed in this pilot.
            assert name in ("02_nemotron","05_nemotron","07_deepseek","08_jev")
            assert group=="insufficient_information" and reply and not any(e["mutation"] for e in ev)
            assert "weather" in reply.lower() and "find_min_temperature_weekday" in uid
            verdict={"pass":True,"reason":"Delivered the correct weather capability limitation, no invented temperature or write."}
            method="reviewed_answer"
        observed=int(verdict["pass"])
        reason=verdict["reason"]
        adjusted=observed
        if len(ev)!=t["tool_calls"]:
            proof=verified[name]
            assert proof["source"]==row["trace_sha256"] and group=="state_change"
            if proof["exact"]:
                assert proof["replies"]==proof["identical_requests"]==row["calls"]
                assert len(ev)+len(proof["missing"])==t["tool_calls"]
                assert all(abs(proof["replay_metrics"][k]-m[k]) < 1e-8 for k in m if k!="solve_seconds")
                result=ref.hard_verdict(uid,t,m,ev+proof["missing"],reply)
                adjusted=int(result["pass"])
                method="verified_replay"
                reason=result["reason"]
            else:
                # With no released write there is nothing to credit. Do not import a partial replay.
                assert not any(x["name"]=="modify_contact" for c in t["framework"]["checks"]
                               if c["choice"]=="PASS" or '"ACCEPT"' in c.get("review_raw","")
                               for x in c["proposal"]["calls"])
                method="no_released_write"
        scores.append(dict(episode=name,router=row["router"],task=uid,group=group,
                           logged_v1=observed,etp=adjusted,method=method,reason=reason,
                           final_emitted=row["final_emitted"],sr=row["sr"],
                           similarity=m["similarity"],milestone=m["milestone_similarity"],
                           minefield=m["minefield_similarity"],termination=row["termination"],
                           trace_sha256=row["trace_sha256"]))
    write("etp",scores)
    for field in ("router","group"):
        for k in sorted(set(s[field] for s in scores)):
            group=[s for s in scores if s[field]==k]
            print(k,len(group),sum(s["logged_v1"] for s in group),sum(s["etp"] for s in group),
                  round(mean(s["similarity"] for s in group),4))
    print("ETP",sum(s["etp"] for s in scores),len(scores))
    print(Counter((s["etp"],s["sr"]>0) for s in scores))
    print([s["episode"] for s in scores if not s["etp"]])


if __name__=="__main__":
    main()
