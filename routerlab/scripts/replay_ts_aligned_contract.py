"""Verify saved pilot requests with recorded model and tool outputs. No scoring or network."""
import json
import os
import socket
from unittest.mock import patch
from types import SimpleNamespace
from jsonschema import Draft202012Validator
from openai.types.chat import ChatCompletion

import audit_ts_aligned as audit
from audit_ts_sr_pilot import read,lines,sha
from pilot_ts_sr_adapter import compatible,sha as digest
from routerlab import ts_sr_aligned as adapter, ts_sr_journal
from routerlab.toolsandbox import workflow
from routerlab.toolsandbox.official import OfficialEnvironment
from routerlab.toolsandbox.native_cli import _prepare
from routerlab.litemas_v2 import systems

OUT = audit.OUT.parent/"pretest"
PROBES = {
    "09.0 09.1 11.0 11.1": ("search_contacts", {"is_self":True}),
    "11.6 11.7 14.4 14.7 14.8": ("modify_contact",
        {"person_id":"e3570ab6-0819-5032-be1e-2b366390c8ef","phone_number":"+10293847563"}),
    "26.2 26.3 30.3 30.4": ("search_messages",{}),
    "29.2 29.3": ("get_current_timestamp",{}),
    "27.12 27.13": ("search_contacts",{"person_id":"e3570ab6-0819-5032-be1e-2b366390c8ef"}),
    "01.11 01.12": ("get_current_timestamp",{}),
    "20.3": ("search_contacts",{"is_self":False}),
    "24.0": ("search_messages",{}),
}
WITNESS={key:v for keys,v in PROBES.items() for key in keys.split()}


def probe(key,info,schema,events):
    if key not in WITNESS:
        return {}
    tool,args=WITNESS[key]
    names=[t["function"]["name"] for t in info["visible_tools"]]
    if tool not in names or not info["max_calls"]:
        return dict(requested=tool,reachable=False)
    if tool=="search_messages":
        timestamps=[e["result"] for e in events if e["tool"]=="get_current_timestamp" and not e["error"]]
        args={"creation_timestamp_upperbound":float(timestamps[-1])}
        if key.startswith("30."):
            args["creation_timestamp_lowerbound"]=315529200.0
    payload=dict(type="tool_calls",actions=[dict(action_id=names.index(tool),arguments=args)])
    Draft202012Validator(schema).validate(payload)
    _,calls,_=adapter.decode(json.dumps(payload),info["visible_tools"],info["max_calls"],1)
    assert calls[0]["name"]==tool and calls[0]["arguments"]==args
    return dict(requested=tool,reachable=True,probe=payload)


def replay(folder,scenarios,specs):
    ctx=read(folder/"context.json")
    trace=read(folder/"trace.json")
    assert all(sha(folder/k)==h for k,h in read(folder/"locked.json").items())
    events=ts_sr_journal.events(trace)
    checks=trace["framework"]["checks"]
    indices=iter(i for i,c in enumerate(checks) if "sr_raw" in c)
    tape=lines(folder/"responses.jsonl")
    used=[a for a in read(folder/"attempt.json")["ledger"]["attempts"] if a["used"]]
    sent,seen,rows=[],[],[]

    def observe(environment,role,call,state,**kw):
        event=events[len(seen)]
        assert (call["name"],call["arguments"],role)==(
            event.get("agent_facing_tool",event["tool"]),event["arguments"],event["source_role"])
        seen.append(event)
        return dict(event)

    def send(url,body,headers,timeout):
        i=len(sent)
        assert body["model"]==used[i]["requested"]
        keyhash=digest(json.dumps([url,body],sort_keys=True,ensure_ascii=False).encode())
        sent.append(keyhash==tape[i]["request"])
        fmt=body.get("response_format",{}).get("json_schema",{})
        if fmt.get("name")=="toolsandbox_sr":
            ix=next(indices)
            key=f"{folder.name[:2]}.{ix-1}"
            prior=checks[ix-1]
            text=body["messages"][-2]["content"].split("tool observation. ",1)[1]
            note=json.loads(text)
            assert note["proposal"]==prior["proposal"]
            assert note["feedback"]==json.loads(prior["review_raw"])["feedback"].strip()
            prompt,wire=body["messages"][-1]["content"].split("\n",1)
            info=json.loads(wire)
            names=[t["function"]["name"] for t in info["visible_tools"]]
            enabled=bool(names and info["max_calls"]>0)
            assert enabled==("anyOf" in fmt["schema"])==(adapter.BATCH in prompt)
            assert not body.get("tools") and 0<=info["max_calls"]<=min(7,16-len(seen))
            system=body["messages"][0]["content"]
            state=json.loads(body["messages"][1]["content"])
            schemas={v["function"]["name"]:v["function"]["parameters"] for v in info["visible_tools"]}
            previous_calls=[x["name"] for x in note["proposal"]["calls"]]
            row=dict(key=key,episode=folder.name,role=prior["proposal"]["author"],
                     request_match=sent[-1],request_hash=tape[i]["request"],feedback_match=True,
                     previous_calls=previous_calls,previous_seen=[x["tool"] for x in seen],
                     artifact_only="Tool use for this dispatch is finished" in system,
                     after_parse_failure="previous response could not be parsed" in system,
                     boundary=state.get("dispatch_boundary"),remaining=state["budget"]["tool_calls_this_dispatch"],
                     empty_search_legal=[k for k,v in schemas.items() if k.startswith("search_") and
                                         Draft202012Validator(v).is_valid({})],
                     tools=names,max_calls=info["max_calls"],seen=len(seen),
                     provider=tape[i]["reply"].get("provider"),**probe(key,info,fmt["schema"],seen))
            rows.append(row)
        return tape[i]["reply"]

    # Tool results come entirely from this episode's journal; native similarity is never recomputed.
    with patch.object(workflow,"guarded_tool_call",observe),patch.object(
            OfficialEnvironment,"evaluate",return_value=SimpleNamespace(as_dict=lambda:{})):
        (new,_),ledger,_=adapter.unit(dict(ctx,phase="offline"),specs[ctx["task"]],send,scenarios=scenarios)
    assert len(sent)==len(tape)==len(used) and len(seen)==len(events), (folder,len(sent),len(tape),len(seen),len(events))
    assert [a["role"] for a in used]==[a["role"] for a in ledger.attempts]
    assert new["framework"]["checks"]==checks and new["termination_reason"]==trace["termination_reason"]
    assert next(indices,None) is None
    return dict(episode=folder.name,n=len(sent),matched=sum(sent),repairs=rows)


def main():
    if not __debug__:
        raise RuntimeError("Enable assertions")
    connect=socket.socket.connect
    def guard(sock,address):
        if not isinstance(address,tuple) or address[0] not in ("127.0.0.1","::1"):
            raise RuntimeError("Offline only")
        return connect(sock,address)
    folders=sorted({audit.SRC/p["episode"] for p in audit.audit.load(audit.OUT/"repairs.csv")})
    OUT.mkdir(exist_ok=True,parents=True)
    with patch.dict(os.environ,OPENROUTER_API_KEY="fixture"),patch.object(socket.socket,"connect",guard), \
            patch.object(ChatCompletion,"model_validate",classmethod(compatible)):
        scenarios,tasks=_prepare(systems.native_config(),adapter.MANIFEST,None,offline=True)
        specs={x["task_id"]:x for x in tasks}
        results=[]
        for folder in folders:
            row=replay(folder,scenarios,specs)
            results.append(row)
            print(folder.name,row["matched"],row["n"],[x["key"] for x in row["repairs"] if not x["request_match"]],flush=True)
        assert len(results)==28 and sum(len(r["repairs"]) for r in results)==61
        (OUT/"replay.json").write_text(json.dumps(results,indent=2)+"\n",encoding="utf-8")


if __name__=="__main__":
    main()
