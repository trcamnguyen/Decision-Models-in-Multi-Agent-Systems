"""Experimental V4 Dual Pilot54. Run with --run. Never changes old checkpoints."""
import argparse
import json
import os
import time
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor, wait, FIRST_COMPLETED
from dataclasses import asdict
from pathlib import Path
from unittest.mock import patch

import requests
import probe_tau2_v4 as probe
import run_tau2_jev_litemas as pilot
from run_tau2_jev_litemas import s,core,balance

OUT=pilot.OUT.parent/"v4-jev-qwen2b-review4b-pilot54-s42"
original_attach=core.attach


class V4(core.Core):
    def generate_next_message(self,message,state):
        if self.draft:
            record=self.routes[self.draft["route"]-1]
            if record["screen"]["choice"]=="ESCALATE" and "review" not in record:
                evidence=record["screen"]["state"]
                result=probe.reviewer("4B",evidence)
                record["slm_review"]=result
                verdict=result["review"]
                signal={k:verdict[k] for k in ("verdict","issue","evidence")}
                post=probe.route(probe.POST,dict(evidence,review=signal))
                record["post"]=post
                if post["choice"]=="STOP":
                    record["outcome"]="stopped"
                    self.draft=None
                    self.pending=False
                    self.stopped=True
                    return core.base.AssistantMessage(role="assistant",content=core.d.tc.STOP_MARKER,cost=0.0,
                                    usage={"prompt_tokens":0,"completion_tokens":0}),state
                if post["choice"] not in ("EXECUTE","REVISE"):
                    raise ValueError("Unexpected post-review action")
                # Core dispatches the router's decision; retain the independent verdict separately.
                record["review"]=dict(verdict="ACCEPT" if post["choice"]=="EXECUTE" else "REVISE",
                                      feedback=verdict["finding"])
                self.hold()
        return super().generate_next_message(message,state)


def attach(obj,bundle):
    with patch.object(core,"Core",V4):
        return original_attach(obj,bundle,revision_mode="prerequisite")


def play(job):
    with patch.object(pilot,"OUT",OUT),patch.object(core,"attach",attach):
        return pilot.play(job)


def preflight():
    cfg,jobs=pilot.prepare()
    assert len(jobs)==len({j[1] for j in jobs})==54
    assert s.digest(Path(probe.__file__))==s.read(probe.OUT/"protocol.json")["source"]
    cases=list(probe.replay.prepare())
    final={}
    for key,state,_ in cases:
        original=s.read(probe.replay.DEST/(key+".json"))["screen"]
        post=s.read(probe.OUT/key/"post4B.json")
        assert original["state"]==state and post["state"]==dict(state,review={k:s.read(probe.OUT/key/"4B.json")["review"][k] for k in ("verdict","issue","evidence")})
        final[key]="EXECUTE" if original["choice"]=="PASS" else post["choice"]
    assert sum(final[k]=="REVISE" for k in probe.ERRORS)>=2
    assert sum(final[k]!="EXECUTE" for k in probe.VALID)<=1
    example=s.read(probe.OUT/"retail-011-9/fix4B.json")
    assert example["action"]=="text" and "credit_card_3124723" in example["reply"]["content"]
    cfg.update(version="V4-binary-screen-router-final",reviewer="Qwen/Qwen3.5-4B",
               review_prompt=probe.PROMPT,review_schema=probe.SCHEMA,review_provider="Modal",
               after_review=asdict(probe.POST),revision_mode="prerequisite",gpu="L4 per model")
    for file in [Path(__file__),Path(probe.__file__),s.ROOT/"deploy/modal_tau2_reviewer.py",
                 s.ROOT/"deploy/modal_telecom_slm.py"]:
        cfg["sources"][file.resolve().relative_to(s.ROOT).as_posix()]=s.digest(file)
    return json.loads(json.dumps(cfg)),jobs


def ready(name):
    url=s.ENDPOINT if name=="2B" else s.ENDPOINT.replace("telecom-qwen35-2b","tau2-review-qwen35-4b")
    r=requests.get(url+"/models",headers={"Authorization":"Bearer "+os.environ["MODAL_PROXY_TOKEN"]},timeout=570)
    r.raise_for_status()
    assert r.json()["data"][0]["id"]=="Qwen/Qwen3.5-"+name
    print(name,"ready",flush=True)


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--run",action="store_true")
    parser.add_argument("--jobs",choices=range(1,9),type=int,default=8)
    args=parser.parse_args()
    for f in (s.ROOT/".env",s.ROOT.parent/".env"):
        s.load_dotenv(f,override=False)
    cfg,jobs=preflight()
    lock=OUT/"protocol.json"
    if lock.exists() and s.read(lock)!=cfg:
        raise RuntimeError("Protocol mismatch")
    pending=[j for j in jobs if not (OUT/"dual"/j[1]/"result.json").exists()]
    print("pending",len(pending),flush=True)
    if not pending or not args.run:return
    budget=OUT/"budget.json"
    guard=s.read(budget) if budget.exists() else dict(start_api=balance(),seconds=0,checks=[])
    initial=guard["seconds"]
    if balance()<0.85 or initial>=2200:raise RuntimeError("Insufficient reserve")
    if not lock.exists():s.save(lock,cfg)
    start=time.monotonic()
    with ThreadPoolExecutor(2) as pool:list(pool.map(ready,("2B","4B")))
    active={}
    last=-100
    left=0
    failures=0
    with ProcessPoolExecutor(max_workers=args.jobs) as pool:
        while active or pending:
            now=time.monotonic()-start
            guard["seconds"]=initial+now
            if now-last>70:
                try:left=balance()
                except OSError:left=0
                last=now
                guard["checks"].append([round(guard["seconds"]),left,len(pending),len(active)])
                print("CHECK",guard["checks"][-1],flush=True)
            s.save(budget,guard)
            while pending and len(active)<args.jobs and failures<4 and guard["seconds"]<2200 and left>max(0.35,guard["start_api"]-0.95):
                job=pending.pop(0)
                active[pool.submit(play,job)]=job[1]
            if not active:break
            for f in wait(active,timeout=15,return_when=FIRST_COMPLETED).done:
                active.pop(f)
                result=f.result()
                print(*result,flush=True)
                failures+=int(result[1] is None)
    guard["seconds"]=initial+time.monotonic()-start
    s.save(budget,guard)
    missing=[j[1] for j in jobs if not (OUT/"dual"/j[1]/"result.json").exists()]
    print("missing",missing)
    if missing:raise SystemExit(1)


if __name__=="__main__":main()
