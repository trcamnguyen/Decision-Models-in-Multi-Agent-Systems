"""Interleaved repeat and delivery-aware JEV on the same 13 cases, one run per arm."""
import argparse
import os
import time
from concurrent.futures import FIRST_COMPLETED, ProcessPoolExecutor, wait
from functools import partial
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from run_tau2_action_feedback import selected, pilot, core, s
from probe_tau2_visibility import BASE, OUT, visibility

ARMS = ("repeat", "delivery")
RUN = OUT/"paired"


def play(arm, job):
    attach = visibility.attach if arm == "delivery" else partial(core.attach,revision_mode="prerequisite")
    # Substitute only the runner's binding. The delivery wrapper calls the original Core.
    with patch.object(pilot,"OUT",RUN/arm),patch.object(pilot,"core",SimpleNamespace(attach=attach)):
        return pilot.play(job)


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--run",action="store_true")
    args = p.parse_args()
    for f in (s.ROOT/".env",s.ROOT.parent/".env"):
        s.load_dotenv(f,override=False)
    cfg, jobs = pilot.prepare()
    original = s.read(BASE/"protocol.json")
    ids = selected()
    if any(v!=original[k] for k,v in cfg.items() if k!="version") or ids!=original["selection"]:
        raise RuntimeError("Protocol drift")
    if s.digest(Path(visibility.__file__))!=s.read(OUT/"probe_protocol.json")["source"]:
        raise RuntimeError("Unmatched router input")
    probe = s.read(OUT/"probe_results.json")
    if len(probe)!=22 or not any(d["before"]=="STOP" and d["after"]!="STOP" for d in probe):
        raise RuntimeError("No observed effect on STOP")
    jobs = {j[1]:j for j in jobs}
    pending = []
    protocols = {}
    for arm in ARMS:
        lock = RUN/arm/"protocol.json"
        plan = dict(original,version="Jev-feedback-"+arm,arm=arm,script=s.digest(Path(__file__)),
                    visibility=s.digest(Path(visibility.__file__)),parent=s.digest(BASE/"protocol.json"))
        if lock.exists() and s.read(lock)!=plan:
            raise ValueError("Incompatible output")
        protocols[lock]=plan
    for i,eid in enumerate(ids):
        for arm in ARMS[::(-1 if i%2 else 1)]:
            path=RUN/arm/"dual"/eid
            if (path/"result.json").exists():
                continue
            if (path/"trajectory.json").exists():
                raise ValueError("Preserve unscored trajectory")
            pending.append((arm,jobs[eid]))
    print("interleaved pending",len(pending),flush=True)
    if not pending or not args.run:
        return
    if not os.getenv("MODAL_PROXY_TOKEN") or not os.getenv("OPENROUTER_API_KEY"):
        raise ValueError("Missing credentials")
    balance=pilot.balance()
    if balance<1:
        raise ValueError("Insufficient reserve")
    for lock,cfg in protocols.items():
        s.save(lock,cfg)
    start=last=time.monotonic()
    active={}
    with ProcessPoolExecutor(max_workers=5) as pool:
        while active or pending:
            if time.monotonic()-last>100:
                if balance-pilot.balance()>0.64:
                    raise RuntimeError("API spending cutoff")
                last=time.monotonic()
            while pending and len(active)<5 and time.monotonic()-start<1150:
                arm,job=pending.pop(0)
                active[pool.submit(play,arm,job)]=arm
            if not active:
                break
            for f in wait(active,timeout=20,return_when=FIRST_COMPLETED).done:
                print(active.pop(f),*f.result(),flush=True)
    print("seconds",round(time.monotonic()-start),"API delta",round(balance-pilot.balance(),6))
    if any(not (RUN/a/"dual"/eid/"result.json").exists() for a in ARMS for eid in ids):
        raise RuntimeError("Incomplete cohort")


if __name__=="__main__":
    main()
