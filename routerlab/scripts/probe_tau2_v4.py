"""Paired V4 draft test. No simulator execution or mutation. No inference without --run."""
import argparse, json, os, time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from dataclasses import asdict
import requests
import probe_tau2_jev_litemas as replay
from probe_tau2_feedback import history, action
from run_tau2_jev_litemas import s, core, balance

OUT = replay.OUT.parent/"v4-probe55-s42"
ERRORS = ("airline-041-7","airline-021-19","retail-011-9")
VALID = ("airline-041-11","retail-074-7","retail-035-13","retail-114-10","retail-114-13","telecom-018-9")
SLMS = ("2B","4B")
EXEC = ("EXECUTE","Execute this exact draft now, unchanged.")
FIX = ("REVISE","Return the unexecuted draft to its author to correct, clarify or collect missing evidence.")
STOP = ("STOP","End service immediately without executing this draft or replying.")
PRE = core.base.DecisionContract("pending_write",
    core.CRITERIA+" The draft has NOT executed. Decide the next action. Use REVIEW for a possible discrepancy that "
    "needs an independent check. REVISE directly when a needed correction is already clear. STOP ends service without replying.",
    (EXEC,("REVIEW","Request independent audit of this draft by a service reviewer."),FIX,STOP))
POST = core.base.DecisionContract("after_review",
    core.CRITERIA+" The draft is NOT executed. Review information is advisory and can be wrong. "
    "Use evidence and policy to decide whether to execute or return it to its author. "
    "Receiving a review does not imply approval. STOP ends service without replying.",(EXEC,FIX,STOP))
ISSUES = ["NONE","ARGUMENT_MISMATCH","MISSING_CONFIRMATION","POLICY_VIOLATION","CALCULATION_ERROR","INSUFFICIENT_EVIDENCE"]
PROMPT = core.CRITERIA+"""
Review only the pending action, independently. Return one JSON object with verdict, issue, evidence and finding.
ACCEPT when supported, REVISE for a specific error or unmet required condition, UNCERTAIN when unable to determine.
Issue is one of NONE, ARGUMENT_MISMATCH, MISSING_CONFIRMATION, POLICY_VIOLATION, CALCULATION_ERROR, INSUFFICIENT_EVIDENCE.
Evidence is a list of up to three event references (e.g. ["e3","e9"]) drawn from public_events.
Finding is one short factual sentence about the draft and the relevant facts, including the correction if known.
Do not direct the router, call tools, or invent requirements. No other text."""
SCHEMA = dict(type="object",additionalProperties=False,
    properties=dict(verdict=dict(type="string",enum=["ACCEPT","REVISE","UNCERTAIN"]),
                    issue=dict(type="string",enum=ISSUES),evidence=dict(type="array",items=dict(type="string"),maxItems=3),
                    finding=dict(type="string")),required=["verdict","issue","evidence","finding"])


def reviewer(name, state):
    base=s.ENDPOINT if name=="2B" else s.ENDPOINT.replace("telecom-qwen35-2b","tau2-review-qwen35-4b")
    model=f"Qwen/Qwen3.5-{name}"
    body=dict(model=model,temperature=0,top_p=1,max_tokens=512,chat_template_kwargs={"enable_thinking":False},
              messages=[dict(role="system",content=PROMPT),dict(role="user",content=core.serialized(state))],
              response_format=dict(type="json_schema",json_schema=dict(name="verdict",strict=True,schema=SCHEMA)))
    response=requests.post(base+"/chat/completions",json=body,timeout=570,allow_redirects=False,
                           headers={"Authorization":"Bearer "+os.environ["MODAL_PROXY_TOKEN"]})
    if not response.ok:
        raise RuntimeError(response.status_code,response.text[:250])
    raw=response.json()
    assert raw["model"]==model
    try:
        value=json.loads(raw["choices"][0]["message"]["content"])
        valid=all(e in {a["ref"] for a in state["public_events"]} for e in value["evidence"])
        if not valid:
            value["evidence"]=[]
    except (ValueError,TypeError,KeyError):
        valid=False
        value=dict(verdict="UNCERTAIN",issue="INSUFFICIENT_EVIDENCE",evidence=[],finding="")
    return dict(raw=raw,review=value,valid_refs=valid)


def route(contract,state):
    _,adapter=core.base.build_decision_adapter(core.d.ROUTER,contract=contract)
    return core.decision(adapter,state)


def repair(key,state,feedback):
    eid,idx=key.rsplit("-",1)
    trace=s.read(replay.BASE/"dual"/eid/"trajectory.json")
    r=trace["routes"][int(idx)-1]
    h=history(trace)[:r["at"]]
    assert core.rich.view(h,r["choice"],0)["public_events"]==state["public_events"]
    prompt,tools=core.base.profiles(s.bundles("dual"))[r["choice"]]
    proposal=state["unexecuted_proposal"]
    msg=core.expert_messages(prompt,h,{"received":dict(proposal=proposal,feedback=feedback)},"prerequisite")
    reply=core.base.generate(model="openai/"+s.MODEL,tools=list(tools),messages=msg,
                             call_name="agent_response",**s.WORKER).model_dump(mode="json")
    return dict(action=action(reply,proposal["calls"]),reply=reply)


def run_one(item):
    kind,key,state=item
    folder=OUT/key
    path=folder/(kind+".json")
    if path.exists():
        return
    if kind in SLMS:
        obj=reviewer(kind,state)
    elif kind=="pre":
        obj=route(PRE,state)
    elif kind=="meta":
        obj=route(POST,dict(state,review=dict(status="received")))
    elif kind.startswith("post"):
        review=s.read(folder/(kind[4:]+".json"))["review"]
        obj=route(POST,dict(state,review={k:review[k] for k in ("verdict","issue","evidence")}))
    else:
        name=kind[3:]
        if name in SLMS:
            feedback=s.read(folder/(name+".json"))["review"]["finding"]
        else:
            feedback="Reconsider the draft independently. Verify required facts, exact arguments and customer consent."
        obj=repair(key,state,feedback)
    s.save(path,obj)
    print(kind,key,obj.get("choice",obj.get("action",obj.get("review",{}).get("verdict"))),flush=True)


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--run",action="store_true")
    parser.add_argument("step",choices=["review","route","repair"])
    args=parser.parse_args()
    for path in (s.ROOT/".env",s.ROOT.parent/".env"):
        s.load_dotenv(path,override=False)
    jobs=list(replay.prepare())
    assert len(jobs)==55 and {k for k,_,err in jobs if err}==set(ERRORS)
    for k,state,_ in jobs:
        assert state==s.read(replay.DEST/(k+".json"))["screen"]["state"]
    cfg=json.loads(json.dumps(dict(source=s.digest(Path(__file__)),core=s.digest(Path(core.__file__)),
        pre=asdict(PRE),post=asdict(POST),prompt=PROMPT,schema=SCHEMA,
        states={k:s.digest(replay.DEST/(k+".json")) for k,_,_ in jobs})))
    lock=OUT/"protocol.json"
    if lock.exists() and cfg!=s.read(lock):
        raise ValueError("Protocol changed")
    if not args.run:
        print("verified",len(jobs))
        return
    if not lock.exists():s.save(lock,cfg)
    work=[]
    for key,st,_ in jobs:
        if args.step=="review": kinds=SLMS
        elif args.step=="route":kinds=["pre","meta","post2B","post4B"]
        else:
            pre=s.read(OUT/key/"pre.json")["choice"]
            kinds=["fix"+name for name in SLMS if key in ERRORS or
                   (pre=="REVIEW" and s.read(OUT/key/("post"+name+".json"))["choice"]=="REVISE")]
            if key in ERRORS or pre=="REVISE":kinds.append("fixdirect")
        work.extend((k,key,st) for k in kinds if not (OUT/key/(k+".json")).exists())
    print("pending",len(work),flush=True)
    if args.step=="route" and balance()<0.42:raise RuntimeError("API reserve")
    with ThreadPoolExecutor(max_workers={"review":10,"route":3,"repair":4}[args.step]) as pool:
        for i in range(0,len(work),40):
            if args.step=="route" and balance()<0.42:raise RuntimeError("API reserve")
            list(pool.map(run_one,work[i:i+40]))


if __name__=="__main__":
    main()
