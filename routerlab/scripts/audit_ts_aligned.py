"""Offline audit of aligned ToolSandbox SR. Preserve both earlier cohorts."""
import argparse
from collections import Counter
from statistics import mean
from unittest.mock import patch
import json

import audit_ts_combined as audit
from routerlab import ts_sr_aligned as adapter

SRC = audit.old.SRC.parent / adapter.RUN
OUT = audit.old.OUT.parent / "aligned"
PREVIOUS = audit.SRC
HISTORY = audit.OUT


def delivery_review(eps):
    """Show actual messages missed by the frozen final-reply extractor. No score override."""
    flagged = []
    for e in eps:
        if e["reason"] != "No final reply reached the user.":
            continue
        t = audit.old.read(SRC/e["episode"]/"trace.json")
        sent = []
        for s in t["trajectory"]:
            ex = s.get("executor", {})
            terminal = s.get("finalization", {})
            if ex.get("message_delivery") == "clarification_question":
                sent.append(("question", ex["artifact"]["message_to_user"]))
            if terminal.get("response_emitted"):
                sent.append(("answer", audit.ref.reply(dict(t,finalization=terminal))))
        if sent:
            flagged.append(dict(episode=e["episode"], etp=e["etp"], delivered=len(sent),
                                last_kind=sent[-1][0], last_message=sent[-1][1],
                                user_reply=t["simulator_turns"][-1]["reply"],
                                trace_sha256=e["trace_sha256"]))
    audit.write("delivery_review",flagged)


def compare_schema():
    counts = {}
    for label, folder in (("pilot", audit.old.SRC), ("combined", PREVIOUS), ("aligned", SRC)):
        stats = Counter()
        for path in folder.glob("*/locked.json"):
            t = audit.old.read(path.parent/"trace.json")
            for check in t["framework"]["checks"]:
                if "sr_raw" not in check:
                    continue
                try:
                    obj = json.loads(check["sr_raw"])
                except ValueError:
                    stats["malformed"] += 1
                    continue
                kind = obj.get("type","native") if isinstance(obj,dict) else "wrong_shape"
                stats[kind] += 1
        counts[label] = dict(stats)
    (OUT/"schema_check.json").write_text(json.dumps(counts,indent=2)+"\n",encoding="utf-8")


def run(partial=False):
    prior = {e["episode"]: e for e in audit.load(HISTORY/"episodes.csv")}
    assert len(prior)==52 and sum(int(e["etp"]) for e in prior.values())==22
    with patch.multiple(audit, SRC=SRC, OUT=OUT, adapter=adapter, schema_check=compare_schema):
        eps, pairs = audit.audit(partial)
        for e in eps:
            name = e["episode"]
            other = prior[name]
            assert other["task"]==e["task"] and other["router"]==e["router"]
            assert other["trace_sha256"]==audit.old.sha(PREVIOUS/name/"trace.json")
            e["combined_etp"] = int(other["etp"])
            e["vs_combined"] = e["etp"]-e["combined_etp"] if e["etp"] is not None else None
            e["combined_sr"] = int(other["sr"])
            t = audit.old.read(SRC/name/"trace.json")
            assert t["dialogue_adapter"]=="ts-user-turn-1" and t["framework"]["sr"]
            for p in (p for p in pairs if p["episode"]==name):
                s = t["trajectory"][p["step"]]
                # Availability at dispatch start, not a claim about provider decoding.
                p["role_tools"] = len(s["router_state"]["available_tools_by_role"][p["role"]])
                p["from_kind"] = "batch" if t["framework"]["checks"][p["feedback_index"]]["proposal"]["calls"] else "report"
                if p["kind"]=="batch":
                    assert p["role_tools"]>0
            if not partial:
                for grade in "FPNU":
                    e[grade] = sum(p["rating"]==grade and p["episode"]==name for p in pairs)
        if not partial:
            audit.write("episodes",eps)
            audit.write("repairs",pairs)
            delivery_review(eps)
            summary=[]
            for label in ("jev","nemotron","gemini","deepseek","all"):
                group=[e for e in eps if label in ("all",e["router"])]
                changes=Counter(e["vs_combined"] for e in group)
                summary.append(dict(router=label,n=len(group),v21=sum(e["old_etp"] for e in group),
                                    combined=sum(e["combined_etp"] for e in group),
                                    aligned=sum(e["etp"] for e in group),wins=changes[1],losses=changes[-1],
                                    native=mean(e["similarity"] for e in group),
                                    paid_usd=sum(e["paid_usd"] for e in group),
                                    sr=sum(e["sr"] for e in group),F=sum(e["F"] for e in group)))
            audit.write("comparison",summary)
    print("vs combined",Counter(e["vs_combined"] for e in eps))
    print("branches",Counter((p["role_tools"]>0,p["kind"]) for p in pairs))
    return eps,pairs


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--partial",action="store_true")
    run(parser.parse_args().partial)
