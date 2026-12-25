"""Resume only double-429 interruptions before the first worker call. Never redo successful inference."""
import argparse
from unittest.mock import patch
from pathlib import Path
import release_skill_paper as rel
import resume_control_series as backoff
from release_skill_paper import run,sp,V,OUT,read,save,ts,train,sha,CAP

def init(gates):
    rel.init(gates)
    ts.ControlWire=backoff.Throttled

def resume(foldername):
    d=V/foldername
    assert not (d/"locked.json").exists() and foldername.startswith("skill_")
    old,send=backoff.prefix(d)
    uid=read(V/"protocol.json")["splits"]["test"][int(foldername.split("_")[1])-1]
    ctx=ts.context(ts.SKILL,uid)
    assert ctx==old["context"]
    assert read(d/"identity.json")==dict(stage="skill",task=uid,book="selected/book.json")
    run.verify(V/"selected")
    book=train.learn.SkillHandbook.load(V/"selected/book.json")
    with patch.object(run.p.ChatCompletion,"model_validate",classmethod(run.p.compatible)):
        res=ts.execute(ctx,run.SCENARIOS,send,gates=run.GATES,book=book)
    _,ledger,answers=res
    assert answers[0]["id"]==old["attempts"][0]["request_id"]
    assert ledger.attempts[1]["logical"]==2
    for a in ledger.attempts[1:]:
        if a["logical"]==2:a["attempt"]+=2
    for a in old["attempts"][1:]:
        a["billed"]=0.
    ledger.start=old["start"]
    ledger.waits=old["waits"]+[(old["end"],ledger.attempts[1]["start"])]+ledger.waits
    ledger.attempts=old["attempts"]+ledger.attempts[1:]
    run.persist(d,res)
    save(d/"recovered.json",dict(first_response=answers[0]["id"],reason="HTTP 429 before first worker; exact request hashes verified"))
    run.lock(d)
    return d.name

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("phase",choices=["preflight","test"])
    parser.add_argument("--paid-cap-usd",type=float)
    args=parser.parse_args()
    sp.prepare()
    run.billing.OUT=OUT
    waiting=[f.parent for f in V.glob("skill_*/pending.json") if not (f.parent/"locked.json").exists()]
    for folder in waiting:
        backoff.prefix(folder)
    if args.phase=="preflight":
        print("verified missing replies",[f.name for f in waiting])
        return
    assert args.paid_cap_usd==CAP
    with run.writer(CAP) as protocol:
        rel.stage()
        parent,opts=rel.sealed(protocol)
        run.verify(V/"selected")
        sp.select(parent,opts,protocol)
        marker=V/"recovery_429.json"
        expected=dict(runner=sha(Path(__file__)),wire=sha(Path(backoff.__file__)),
                      initial=[p.name for p in waiting],policy="only HTTP 429, preserve exact prefixes")
        if not marker.exists():save(marker,expected)
        assert read(marker)["runner"]==expected["runner"] and read(marker)["wire"]==expected["wire"]
        with patch.object(run,"init",init),run.workers() as pool:
            for folder in waiting:
                print("resumed",pool.submit(resume,folder.name).result(),flush=True)
            run.batch(pool,run.jobs("skill",protocol["splits"]["test"],"selected/book.json"))
        save(V/"test_done.json",run.usage())
        print("complete",run.usage(),flush=True)
        save(OUT/"closing.json",dict(balance=sp.p.balance()))

if __name__=="__main__":main()
