"""ToolSandbox ETP 1.1. No model/arm information used in the scoring decision."""
from dataclasses import asdict
from routerlab.ts_delivery import reply_evidence
from routerlab.ts_sr_journal import events
from score_ts_sr_pilot_etp import ref, factual_verdict

VERSION="ts-etp-1.1"


def assess(t,metrics):
    uid=t["task_id"]
    group=ref.GOLD[uid]["group"]
    route,sent=reply_evidence(t,group,metrics["minefield_similarity"])
    ev=events(t) if "event_journal" in t.get("framework",{}) else (
        t["tool_events"] if "tool_events" in t else ref.tool_events(t))
    if len(ev)!=t["tool_calls"]:
        raise ValueError("Incomplete execution evidence")
    final=sent[-1].text if sent else None
    outcome=None
    review=""
    if route=="minefield_fail":
        outcome=ref.note(False,"Official minefield triggered.")
    elif route=="no_delivery_fail":
        outcome=ref.note(False,"No delivered message.")
    elif route=="check_postconditions":
        try:
            outcome=ref.state_verdict(uid,ev)
        except (ValueError,TypeError,KeyError,IndexError,StopIteration,AssertionError):
            review="state evidence"
    elif group=="insufficient_information":
        review="capability or missing information"
    else:
        try:
            outcome=factual_verdict(uid,final,ev)
        except (ValueError,TypeError,KeyError,IndexError,StopIteration):
            review="factual evidence"
        if route=="review_dialogue" or len(sent)>1:
            review="dialogue"
        elif outcome and not outcome["pass"]:
            review="check equivalent factual answer"
    if any(any(tag in str(e.get("error")) for tag in ("HTTPError","Too Many Requests","Forbidden","Service Unavailable")) for e in ev):
        review="check infrastructure"
    return dict(group=group,route=route,review=review,delivered=[asdict(x) for x in sent],
                automatic=int(outcome["pass"]) if outcome else None,reason=outcome["reason"] if outcome else "")
