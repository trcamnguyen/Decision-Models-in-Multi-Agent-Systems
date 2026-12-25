"""Versioned M2/M4 reviewer and common dialogue bridge for the matched test."""
from unittest.mock import patch
from . import ts_sr_aligned as aligned, ts_sr_journal as journal, ts_user_turn as turns
from .litemas_v2 import ROOT, SPEC, systems, toolsandbox as controller, schedule

VERSION="ts-review-1"
RUN="ts_review1_test_s42"
TEST=ROOT/"runs/toolsandbox/native-systems/paired-s42/manifests/test.json"
BASE=controller.REVIEW
RULES=(" Request only the next feasible correction within this role's available tools and budget. "
       "Accept a necessary prerequisite when later arguments depend on its result. "
       "If another role must act, allow an accurate progress report and leave routing to the router. ")
REVIEW=BASE.replace(" Return only ",RULES+"Return only ")
if REVIEW==BASE:
    raise ValueError("Unknown reviewer prompt")


def queue(ids):
    jobs=[dict(run=RUN,benchmark="toolsandbox",method=m,router=r,phase="main",
               seed=42,split="test",task=uid)
          for uid,m,r in schedule("toolsandbox",ids) if m in ("Single","M2","M4")]
    if len(ids)!=73 or len(jobs)!=657 or len({(c["task"],c["method"],c["router"]) for c in jobs})!=657:
        raise ValueError("Test cohort mismatch")
    return jobs


def _base(ctx,task,send,*,scenarios,gates):
    with journal.capture() as observed:
        result,ledger,replies=systems.unit(ctx,task,send,scenarios=scenarios,gates=gates)
    trace=result[0]
    present={e["event_id"]:e for s in trace["trajectory"] for e in s.get("executor",{}).get("tool_calls",[])}
    if any(present.get(e["event_id"],e)!=e for e in observed) or len(observed)!=trace["tool_calls"]:
        raise ValueError("Invalid event journal")
    trace.setdefault("framework",{})["event_journal"]=dict(version="ts-dispatch-1",count=len(observed),
        missing_events=[e for e in observed if e["event_id"] not in present])
    return result,ledger,replies


def _dispatch(ctx,task,send,*,scenarios,gates):
    if ctx["method"]=="Single":
        return _base(ctx,task,send,scenarios=scenarios,gates=gates)
    run=aligned._run if ctx["method"]=="M4" else _base
    with patch.object(controller,"REVIEW",REVIEW):
        return run(ctx,task,send,scenarios=scenarios,gates=gates)


def unit(ctx,task,send,*,scenarios,gates=None):
    if (ctx["run"]!=RUN or ctx["split"]!="test" or ctx["benchmark"]!="toolsandbox"
            or ctx["phase"] not in ("offline","main") or ctx["method"] not in ("Single","M2","M4")
            or ctx["seed"]!=42 or ctx["task"]!=task["task_id"]
            or (ctx["router"]!="" if ctx["method"]=="Single" else ctx["router"] not in SPEC["routers"])):
        raise ValueError("Unexpected matched test context")
    result,ledger,replies=turns._with_turns(ctx,task,send,scenarios=scenarios,gates=gates,runner=_dispatch)
    t=result[0]
    t["dialogue_adapter"]="ts-user-turn-1"
    fw=t["framework"]
    fw["reviewer_version"]=VERSION if ctx["method"]!="Single" else None
    if ctx["method"]=="M4":
        fw["sr_adapter"]=aligned.VERSION
        if fw["sr_requests"]!=sum("sr_raw" in c for c in fw["checks"]):
            raise ValueError("Unmatched SR")
    journal.events(t)
    return result,ledger,replies
