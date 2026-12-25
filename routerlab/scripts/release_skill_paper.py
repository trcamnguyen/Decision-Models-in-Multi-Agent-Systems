"""Frozen corrected cohorts, billed to the original 50-cent account guard."""
from pathlib import Path
from contextlib import contextmanager
from unittest.mock import patch
import argparse
import run_skill_paper as sp
from run_skill_paper import OUT,OLD,REPORT,RUN,etp,train,ts,finish,run,policy,sha,read,save,CAP
import skill_paper_merge as merge

V=OUT/"corrected"
R=REPORT/"corrected"
REV=RUN+"_corrected"

def books():
    a,log1=merge.restore(OLD/"learn")
    b,log2=merge.restore(OUT/"learn")
    for h in (a,b):
        h.learning_stats.update(origin=h.learning_stats["protocol"],protocol=REV)
    small=next(c.handbook for c in train.learn.generate_depth_candidates(b)
               if c.name=="act1_answer1_search1_verify1")
    return [a,b,small],[log1,log2]

def stage():
    run.OUT=finish.OUT=sp.OUT=etp.OUT=V
    etp.REPORT=sp.REPORT=R
    ts.RUN=REV
    run.billing.OUT=OUT

def init(gates):
    sp.prepare()
    sp.INITIALIZER(gates)
    stage()

def sealed(protocol):
    V.mkdir(exist_ok=True)
    R.mkdir(exist_ok=True,parents=True)
    policy_data=dict(protocol,series=REV,parent=sha(OUT/"protocol.json"),
        revised="Atomic merge replay for both parents before held-out test",
        release=sha(Path(__file__)),repair=sha(Path(merge.__file__)),
        source_books=[sha(p/"learn/locked.json") for p in (OLD,OUT)])
    if not (V/"protocol.json").exists():
        save(V/"protocol.json",policy_data)
    assert read(V/"protocol.json")==policy_data
    candidates,audit=books()
    path=V/"candidates"
    names={}
    for i,b in enumerate(candidates):
        train.validate(b,"select")
        names[f"valr{i}"]=dict(name=protocol["candidates"][i],granularity="leaf" if i<2 else "depth_map",num_skills=b.num_skills)
    expected=dict(names=names,parent=train.fingerprint(candidates[1]),replay=audit)
    if not path.exists():
        path.mkdir()
        for name,b in zip(names,candidates):
            b.save(path/(name+".json"))
        save(path/"index.json",expected)
        run.lock(path)
    run.verify(path)
    assert read(path/"index.json")==expected
    opts=finish.options(candidates[1])
    for o,b in zip(opts.values(),candidates):
        assert train.fingerprint(o.handbook)==train.fingerprint(b)
    return candidates[1],opts

def main():
    ap=argparse.ArgumentParser()
    ap.add_argument("phase",choices=["preflight","validation","select","test"])
    ap.add_argument("--paid-cap-usd",type=float)
    args=ap.parse_args()
    sp.prepare()
    proto=sp.plan()
    assert read(OUT/"protocol.json")==proto
    if args.phase in ("preflight","select"):
        assert args.paid_cap_usd is None
        stage()
        parent,opts=sealed(proto)
        print("checked",[(key,op.handbook.num_skills) for key,op in opts.items()])
        if args.phase=="select":
            sp.select(parent,opts,proto)
        return
    assert args.paid_cap_usd==CAP
    with run.writer(CAP) as verified:
        assert verified==proto
        stage()
        parent,opts=sealed(proto)
        if args.phase=="validation":
            items=finish.validation(proto,opts)
        else:
            run.verify(V/"selected")
            sp.select(parent,opts,proto)
            items=run.jobs("skill",proto["splits"]["test"],"selected/book.json")
        with patch.object(run,"init",init),run.workers() as pool:
            run.batch(pool,items)
        save(V/(args.phase+"_done.json"),run.usage())
        print("complete",args.phase,run.usage(),flush=True)
        if args.phase=="test":
            save(OUT/"closing.json",dict(balance=sp.p.balance()))

if __name__=="__main__":main()
