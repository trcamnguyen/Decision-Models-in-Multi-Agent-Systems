"""Off-policy price check. Evaluate reviewer on both PASS and ESCALATE for recall."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from probe_tau2_action_feedback import OUT as BASE, history, core, s
from routerlab import tau2_jev_quote as q

OUT = BASE.parent/"jev-quote-s42"


def cases():
    cfg=s.read(BASE/"protocol.json")
    for eid in cfg["selection"]:
        trace=s.read(BASE/"dual"/eid/"trajectory.json")
        h=history(trace)
        for i,r in enumerate(trace["routes"],1):
            if "proposal" in r or r["choice"]=="STOP":
                break
            at=r["at"]
            msg=h[at]
            if msg.role!="assistant":
                raise ValueError(eid)
            if msg.tool_calls or not q.PRICE.search(msg.content or ""):
                continue
            role=r["choice"]
            evidence=r["state"]
            assert all(int(e["ref"][1:])<at for e in evidence["public_events"])
            assert core.rich.view(h[:at],role,evidence["remaining_native_steps"])["public_events"]==evidence["public_events"]
            dom=role.split("_")[0]
            policy=s.bundles("dual")[0].split(f"<{dom}>\n",1)[1].split(f"\n</{dom}>",1)[0]
            state=dict(public_events=evidence["public_events"],policy=policy,unsent_message=msg.content)
            yield f"{eid}-{at}",state,cfg["profiles"][role][0],h[:at]


def probe(job):
    key,state,prompt,h=job
    path=OUT/"probe"/(key+".json")
    obj=s.read(path) if path.exists() else {}
    if "gate" not in obj:
        _,adapter=core.base.build_decision_adapter(core.d.ROUTER,contract=q.GATE)
        obj["gate"]=core.decision(adapter,state)
        s.save(path,obj)
    assert obj["gate"]["state"]==state
    if "review" not in obj:
        reply=q.price_review(state)
        obj["review"]=core.parse(reply.content)
        obj["raw"]=reply.model_dump(mode="json")
        s.save(path,obj)
    if obj["review"]["verdict"]=="REVISE" and "revision" not in obj:
        msg=q.messages(prompt,h,state["unsent_message"],obj["review"]["feedback"])
        reply=core.base.generate(model="openai/"+s.MODEL,tools=None,call_name="agent_response",messages=msg,**s.WORKER)
        assert reply.raw_data["model"]==s.MODEL
        obj["revision"]=reply.model_dump(mode="json")
        s.save(path,obj)
    row=dict(key=key,gate=obj["gate"]["choice"],verdict=obj["review"]["verdict"],
        usd=obj["gate"]["usage"]["cost_usd"]+obj["raw"]["raw_data"]["usage"]["cost"],
        tokens=obj.get("revision",{}).get("raw_data",{}).get("usage",{}).get("total_tokens",0))
    print(key,row["gate"],row["verdict"],flush=True)
    return row


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--run",action="store_true")
    args=parser.parse_args()
    for env in (s.ROOT/".env",s.ROOT.parent/".env"):
        s.load_dotenv(env,override=False)
    jobs=list(cases())
    print("quote candidates",len(jobs),flush=True)
    assert 0<len(jobs)<=20
    if not args.run:
        return
    cfg=dict(revision=s.digest(Path(q.__file__)),base=s.digest(BASE/"protocol.json"),keys=[j[0] for j in jobs])
    lock=OUT/"protocol.json"
    if lock.exists() and s.read(lock)!=cfg:
        raise ValueError("Quote probe drift")
    s.save(lock,cfg)
    with ThreadPoolExecutor(max_workers=2) as pool:
        rows=list(pool.map(probe,jobs))
    s.save(OUT/"summary.json",rows)


if __name__=="__main__":
    main()
