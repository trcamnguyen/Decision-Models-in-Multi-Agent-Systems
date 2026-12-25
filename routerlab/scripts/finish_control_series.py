"""Fit and select on development data only, then evaluate the frozen handbook on test."""
import argparse
from dataclasses import asdict
import math
from pathlib import Path
import run_control_series as run
from run_control_series import train,OUT,verify,save,read,lock,jobs,todo,ts,p

def dataset(plan):
    for stage,split in (("mag","test"),("exp","train")):
        if todo(jobs(stage,plan["splits"][split])):
            raise RuntimeError("Missing "+stage)
    result=[]
    for i,uid in enumerate(plan["splits"]["train"],1):
        b=train.ExplorationBundle.from_dict(read(OUT/f"exp_{i:03d}"/"bundle.json"))
        assert b.query_id==uid
        result.append(b)
    return result


def fit(rows):
    d=OUT/"learn"
    if d.exists():
        verify(d)
        return train.learn.SkillHandbook.load(d/"book.json")
    d.mkdir()
    client=train.Client(run.sender(d))
    try:
        book=train.fit(rows,client)
    finally:
        save(d/"calls.json",dict(ledger=asdict(client.ledger),events=client.events,responses=client.wire.responses))
    book.save(d/"book.json")
    train.validate(train.learn.SkillHandbook.load(d/"book.json"),"select")
    lock(d)
    print("learned",book.num_skills,run.usage(),flush=True)
    return book


def options(parent):
    path=OUT/"candidates"
    if not path.exists():
        selected=train.candidates(parent)
        path.mkdir()
        names={}
        for i,c in enumerate(selected):
            key=f"val{i}"
            c.handbook.save(path/(key+".json"))
            names[key]=dict(name=c.name,granularity=c.granularity,num_skills=c.handbook.num_skills)
        save(path/"index.json",dict(names=names,parent=train.fingerprint(parent)))
        lock(path)
    verify(path)
    data=read(path/"index.json")
    assert data["parent"]==train.fingerprint(parent)
    opts={}
    for key,x in data["names"].items():
        book=train.learn.SkillHandbook.load(path/(key+".json"))
        train.validate(book,"select")
        assert book.num_skills==x["num_skills"]
        opts[key]=train.learn.CandidateHandbook(x["name"],book,x["granularity"])
    assert 2<=len(opts)<=3
    return opts


def validation(plan,opts):
    return [item for key in opts for item in jobs(key,plan["splits"]["validation"],"candidates/"+key+".json")]


def select(parent,plan,opts):
    if todo(validation(plan,opts)):
        raise RuntimeError("Validation incomplete")
    results=[]
    for key,c in opts.items():
        passed,costs=0,[]
        for i,uid in enumerate(plan["splits"]["validation"],1):
            d=OUT/f"{key}_{i:03d}"
            metrics=read(d/"evaluation.json")["metrics"]
            ledger=ts.Ledger(**read(d/"attempt.json")["ledger"])
            assert ledger.context==ts.context(ts.SKILL,uid,"select",key)
            passed+=metrics["similarity"]==1.
            costs.append(ts.bank.billed(ledger))
        results.append(train.learn.EvaluationResult(name=c.name,accuracy=passed/len(costs),
            avg_cost=math.fsum(costs)/len(costs),num_skills=c.handbook.num_skills,granularity=c.granularity))
    winner,scores=train.learn.select_pareto_optimal_live(list(opts.values()),results,train.skill.policy.LAMBDA)
    d=OUT/"selected"
    if not d.exists():
        d.mkdir()
        book=winner.handbook
        book.learning_stats.update(selected=winner.name,validation=plan["splits"]["validation"],
                                   parent_sha=train.fingerprint(parent),selected_sha=train.fingerprint(book))
        save(d/"scores.json",dict(winner=winner.name,scores=[s.to_dict() for s in scores],
             observations=[asdict(x) for x in results],validation=plan["splits"]["validation"]))
        book.save(d/"book.json")
        lock(d)
    verify(d)
    book=train.learn.SkillHandbook.load(d/"book.json")
    train.validate(book,"main")
    assert train.fingerprint(book)==train.fingerprint(winner.handbook)
    print("selected",winner.name,book.num_skills,run.usage(),flush=True)


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--paid-cap-usd",type=float)
    args=parser.parse_args()
    if args.paid_cap_usd is None:
        print("offline",run.protocol()["series"])
        return
    with run.writer(args.paid_cap_usd) as plan:
        seal=OUT/"fit_protocol.json"
        expected=dict(script=p.sha(Path(__file__).read_bytes()),series=p.sha((OUT/"protocol.json").read_bytes()))
        if not seal.exists():
            save(seal,expected)
        assert read(seal)==expected
        rows=dataset(plan)
        book=fit(rows)
        opts=options(book)
        with run.workers() as pool:
            run.batch(pool,validation(plan,opts))
            select(book,plan,opts)
            run.batch(pool,jobs("skill",plan["splits"]["test"],"selected/book.json"))
        save(OUT/"complete.json",run.usage())
        print("Complete",run.usage(),flush=True)


if __name__=="__main__":
    main()
