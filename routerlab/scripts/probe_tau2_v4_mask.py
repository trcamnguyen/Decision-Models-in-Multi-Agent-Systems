"""Exploratory V4 variant after 0/55 REVIEW when direct REVISE competes."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict
from pathlib import Path
import json
import probe_tau2_v4 as p

MASK = p.core.base.DecisionContract("pending_write",
    p.core.CRITERIA+" The draft has NOT executed. Decide the next action. Use REVIEW for a possible discrepancy that "
    "needs an independent check. STOP ends service without replying.",
    (p.EXEC,p.PRE.options[1],p.STOP))

def process(item):
    key,state,_=item
    folder=p.OUT/key
    target=folder/"mask.json"
    if not target.exists():
        p.s.save(target,p.route(MASK,state))
    print(key,p.s.read(target)["choice"],flush=True)


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--run",action="store_true")
    args=parser.parse_args()
    for path in (p.s.ROOT/".env",p.s.ROOT.parent/".env"):
        p.s.load_dotenv(path,override=False)
    jobs=list(p.replay.prepare())
    assert len(jobs)==55 and all(p.s.read(p.OUT/k/"pre.json")["state"]==st for k,st,_ in jobs)
    assert all(p.s.read(p.OUT/k/"pre.json")["choice"]!="REVIEW" for k,_,_ in jobs)
    if args.run:
        assert p.balance()>0.42
        lock=p.OUT/"mask_protocol.json"
        protocol=json.loads(json.dumps(dict(contract=asdict(MASK),source=p.s.digest(Path(__file__)),original=p.s.digest(p.OUT/"protocol.json"))))
        if lock.exists() and p.s.read(lock)!=protocol:
            raise RuntimeError("Mask protocol drift")
        p.s.save(lock,protocol)
        with ThreadPoolExecutor(max_workers=3) as pool:
            list(pool.map(process,jobs))
