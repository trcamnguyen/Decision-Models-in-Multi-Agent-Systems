"""Offline V3.2 integrity and draft lifecycle audit."""
from collections import Counter
import json

from audit_tau2_mammoth import BASE,V31,summarize,audit_state

V32 = BASE/"mammoth-v32-qwen35-2b-pilot54-s42"


def audit32(record,result,run):
    audit_state(record,run)
    sim = record["simulation"]
    p = run["paired"]
    routes = record["routes"]
    assert result["reward"]==result["reward_info"]["reward"] in (0,1)
    assert sim["termination_reason"]==result["reason"]
    assert result["caller"]["providers"]==["Together"] and result["caller"]["models"]==[p["caller"]]
    judge = p["communicate" if record["domain"]=="airline" else "judge"].removeprefix("openrouter/")
    assert all(j["model"]==judge and j["provider"]=="OpenAI" for j in result["judge"])
    history = [m for m in sim["messages"] if not (m["role"]=="user" and m.get("tool_calls") or
               m["role"]=="tool" and m["requestor"]!="assistant")]
    actions = [(i,m) for i,m in enumerate(history) if i and m["role"]=="assistant"]
    raw_calls = [(c["function"]["name"],c["id"]) for _,m in actions if m.get("raw_data")
                 for c in m["raw_data"]["choices"][0]["message"].get("tool_calls") or []]
    assert raw_calls==[(c["name"],c["id"]) for c in record["dispatches"]]
    tool_results = {m["id"] for m in history if m["role"]=="tool"}
    assert all(c["id"] in tool_results for _,m in actions for c in m.get("tool_calls") or [])
    normal = dict(run["decision"]["options"])
    additional = dict(run["pending_decision"]["options"])
    assert len(normal)==10 and set(additional)==set(normal)|{"EXECUTE"}
    prev = pending = None
    findings,rows = [],[]
    notes,deliveries = {},{}
    n = 0
    counts = Counter()
    for idx,r in enumerate(routes,1):
        state,choice = r["state"],r["choice"]
        assert state["previous_specialist"]==prev
        assert r["at"]==state["observation_count"]==(actions[n][0] if n<len(actions) else len(history))
        assert state["available_notes"]==[dict(author=k,observations_at_creation=v["at"]) for k,v in notes.items()]
        prev = choice
        options = additional if pending else normal
        assert choice in options and set(r["probabilities"])==set(options)
        assert r["probabilities"][choice]>=max(r["probabilities"].values())-1e-6
        if pending:
            event = state["pending_write"]
            assert event["ref"]==f'draft{pending["route"]}' and event["author"]==pending["role"]
            assert event["calls"]==pending["calls"]
            pending["decisions"].append(choice)
        else:
            assert "pending_write" not in state
        if choice=="STOP":
            assert idx==len(routes) and actions[n][1]["content"]=="###ROUTERLAB_STOP###"
            if pending:
                pending["end"]="STOP"
            counts["stop"]+=1
            counts["stop_after_tool"]+=history[r["at"]-1]["role"]=="tool"
            n+=1
            continue
        if choice=="EXECUTE":
            assert r["executed_route"]==pending["route"]
            msg = actions[n][1]
            original = routes[r["executed_route"]-1]["proposal"]
            assert msg["raw_data"]==original["raw_data"]
            assert [(c["id"],c["arguments"]) for c in msg["tool_calls"]]==[
                (c["id"],c["arguments"]) for c in original["tool_calls"]]
            pending["end"]="EXECUTE"
            pending = None
            n+=1
            continue
        dom,kind = choice.split("_",1)
        counts[kind]+=1
        counts["wrong_role_domain"]+=dom!=record["domain"]
        if kind=="executor":
            available = [v for k,v in notes.items() if k.startswith(dom+"_")]
            assert r["received"]==available
            counts["with_advice"]+=bool(available)
            for note in available:
                deliveries.setdefault(note["route"],idx)
            counts["outside_mask"]+=len(r["outside_mask"])
            if pending:
                assert r["withdrawn_route"]==pending["route"]
                pending["end"]="withdrawn"
                pending["replaced_by"]=idx
                pending=None
            if "proposal" in r:
                msg=r["proposal"]
                calls=[dict(name=c["name"],args=c["arguments"]) for c in msg["tool_calls"]]
                assert any(c["name"] in run["writes"] for c in calls)
                pending=dict(id=record["id"],role=choice,route=idx,calls=calls,decisions=[],end="unresolved")
                rows.append(pending)
            else:
                msg=actions[n][1]
                assert not any(c["function"]["name"] in run["writes"]
                    for c in msg["raw_data"]["choices"][0]["message"].get("tool_calls") or [])
                n+=1
        else:
            msg=r["private_reply"]
            allowed=[f"e{i}" for i,m in enumerate(history[:r["at"]]) if not
                     (kind=="analyst" and m["role"]=="assistant" and not m.get("tool_calls"))]
            if kind=="reviewer" and pending:
                allowed.append(event["ref"])
                counts["draft_reviews"]+=1
            assert allowed==r["event_refs"]
            if r["note"]:
                assert r["note_status"]=="valid" and set(r["note"]["evidence"])<=set(allowed)
                notes[choice]=dict(author=choice,at=r["at"],route=idx,**r["note"])
            findings.append(dict(id=record["id"],route=idx,role=choice,at=r["at"],
                                 status=r["note_status"],note=r["note"]))
        raw=msg["raw_data"]
        assert raw["model"]==p["worker"]
        counts["tokens"]+=raw["usage"]["total_tokens"]
        counts["length"]+=raw["choices"][0]["finish_reason"]=="length"
    for f in findings:
        f["first_delivery"]=deliveries.get(f["route"])
    assert n==len(actions) and len(findings)==result["internal_calls"]
    assert counts["tokens"]==result["worker"]["tokens"]
    assert result["worker"]["calls"]==counts["executor"]+len(findings)
    return dict(routes=len(routes),executor=counts["executor"],analyst=counts["analyst"],reviewer=counts["reviewer"],
        stop=counts["stop"],stop_after_tool=counts["stop_after_tool"],valid_notes=sum(bool(f["note"]) for f in findings),
        delivered_notes=len(deliveries),executions_with_advice=counts["with_advice"],worker_tokens=counts["tokens"],
        internal_tokens=sum(r["private_reply"]["raw_data"]["usage"]["total_tokens"] for r in routes if "private_reply" in r),
        length=counts["length"],wrong_role_domain=counts["wrong_role_domain"],outside_mask=counts["outside_mask"],
        wrong_domain=result["wrong_domain"],invalid=result["invalid"],tool_errors=result["tool_errors"],
        router_attempts=sum(r["attempts"] for r in routes),
        router_tokens=sum(r["usage"]["input_tokens"]+r["usage"]["output_tokens"] for r in routes),
        router_usd=sum(r["usage"]["cost_usd"] for r in routes),caller_usd=result["caller"]["usd"],
        judge_usd=sum(j["usd"] for j in result["judge"]),elapsed=result["elapsed"],
        drafts=len(rows),draft_reviews=counts["draft_reviews"],executed=sum(t["end"]=="EXECUTE" for t in rows),
        withdrawn=sum(t["end"]=="withdrawn" for t in rows),stopped_drafts=sum(t["end"]=="STOP" for t in rows),
        unresolved=sum(t["end"]=="unresolved" for t in rows)),findings,rows


if __name__=="__main__":
    drafts=[]
    def check(*args):
        stats,notes,items=audit32(*args)
        drafts.extend(items)
        return stats,notes
    summarize(V32,"v32",check,{"v31":V31/"dual"})
    (V32/"drafts.json").write_text(json.dumps(drafts,indent=2,ensure_ascii=False),encoding="utf8")
