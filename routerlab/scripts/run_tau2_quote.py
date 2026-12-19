"""Matched trial only on the six episodes containing a quote in the first feedback run."""
import argparse
import os
import time
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from run_tau2_action_feedback import pilot, s, core
from probe_tau2_quote import q, BASE, OUT
from routerlab import tau2_jev_quote_agent as agent

RUN = OUT/"native"


def play(job,deadline):
    generate = core.base.generate
    def limited(*args,**kwargs):
        if time.time()>deadline:
            raise TimeoutError("GPU time budget")
        return generate(*args,**kwargs)
    with patch.object(pilot,"OUT",RUN), patch.object(pilot,"core",SimpleNamespace(attach=agent.attach)), \
            patch.object(core.base,"generate",limited):
        return pilot.play(job)


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--run",action="store_true")
    args=parser.parse_args()
    for path in (s.ROOT/".env",s.ROOT.parent/".env"):
        s.load_dotenv(path,override=False)
    cfg,jobs=pilot.prepare()
    parent=s.read(BASE/"protocol.json")
    assert all(v==parent[k] for k,v in cfg.items() if k!="version")
    assert s.digest(Path(q.__file__))==s.read(OUT/"protocol.json")["revision"]
    eligible={r["key"].rsplit("-",1)[0] for r in s.read(OUT/"summary.json")}
    ids=[e for e in parent["selection"] if e in eligible]
    assert len(eligible)==len(ids)==6
    cfg.update(version="quote",selection=ids,revision_mode="prerequisite",
               extra={Path(f).name:s.digest(Path(f)) for f in (__file__,agent.__file__,q.__file__)})
    lock=RUN/"protocol.json"
    if lock.exists() and s.read(lock)!=cfg:
        raise ValueError("Different protocol")
    todo=[]
    for eid in ids:
        target=RUN/"dual"/eid
        if (target/"result.json").exists():
            continue
        if (target/"trajectory.json").exists():
            raise RuntimeError("Preserve unscored trajectory")
        todo.append(next(j for j in jobs if j[1]==eid))
    print("quote cohort",ids,"pending",len(todo),flush=True)
    if not args.run or not todo:
        return
    b=pilot.balance()
    if b<0.50 or not os.getenv("MODAL_PROXY_TOKEN"):
        raise RuntimeError("Insufficient reserve")
    s.save(lock,cfg)
    start=time.time()
    with ProcessPoolExecutor(max_workers=4) as pool:
        for f in as_completed([pool.submit(play,j,start+525) for j in todo]):
            print(*f.result(),flush=True)
    print("seconds",round(time.time()-start),"API delta",round(b-pilot.balance(),6))
    if any(not (RUN/"dual"/e/"result.json").exists() for e in ids):
        raise RuntimeError("Incomplete cohort")


if __name__=="__main__":
    main()
