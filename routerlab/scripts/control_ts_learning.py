"""Fit and select ToolSandbox profiles. No collection on test IDs and no default network sender."""
from contextlib import contextmanager
from copy import deepcopy
import json
import math
from threading import Lock
from types import SimpleNamespace
from unittest.mock import patch

import control_toolsandbox as ts
import control_ts_skill as skill
import bank_skill_learning as learn
from skillorchestra.core.traces import ExecutionStep, ExecutionTrace, ExplorationBundle

_LOCK=Lock()


class Discovery(learn.Discovery):
    def _build_discovery_prompt(self,*args,**kwargs):
        return super()._build_discovery_prompt(*args,**kwargs).replace(
            "fine-grained API-Bank skills","fine-grained ToolSandbox skills",1)


class Client:
    def __init__(self,send):
        self.ledger=ts.Ledger(dict(benchmark="toolsandbox",phase="handbook",method=ts.SKILL,
            task="fit43",split="train",router="",run=ts.RUN,seed=ts.bank.SEED))
        self.wire=ts.ControlWire(self.ledger,send)
        self.events=[]

    def chat(self,kind,payload):
        if kind!="learner":
            raise ValueError("Expected learner")
        payload=deepcopy(payload)
        msg=payload["messages"][0]
        msg["content"]=msg["content"].replace("API-Bank stages","ToolSandbox stages")
        raw=self.wire(ts.CHAT,payload,{},180,role="learner")
        self.events.append(dict(kind=kind,payload=payload,response=raw))
        return ts.bank.so.content(raw)


@contextmanager
def domain():
    # The pinned bank module has module-level mode descriptions. Restrict this
    # temporary binding to an isolated learning process, never an inference worker pool.
    if not _LOCK.acquire(blocking=False):
        raise RuntimeError("One learning job per process")
    try:
        adapter=SimpleNamespace(catalog=skill.catalog,LAMBDA=skill.policy.LAMBDA)
        with patch.object(learn,"policy",adapter),patch.object(learn,"MODES",skill.MODES), \
             patch.object(learn,"Discovery",Discovery):
            yield
    finally:
        _LOCK.release()


def trajectory(result,mode,pivot):
    (t,e),ledger,_=result
    ctx=ledger.context
    if ctx!=ts.context(ts.SKILL,t["task_id"],"explore",ctx["variant"]) or e["task_id"]!=t["task_id"]:
        raise ValueError("Wrong pair source")
    rows=t["trajectory"]
    steps=[]
    for i,d in enumerate(rows):
        usage=d["usage"]
        steps.append(ExecutionStep(step_idx=i,mode=d["mode"],agent_id=d["mode"]+"__"+d["role"],
            model_name=ts.WORKER,input_text=d["instruction"],output_text=d.get("report",""),
            observation=json.dumps(d["observations"],ensure_ascii=False),
            tools_used=[o["tool"] for o in d["observations"] if "tool" in o],
            prompt_tokens=usage.get("input_tokens",0),completion_tokens=usage.get("output_tokens",0),
            latency_s=d["seconds"],cost_usd=usage.get("cost_usd",0),metadata={"replayed":d["replayed"]}))
    step=steps[pivot]
    if step.mode!=mode or step.metadata["replayed"]:
        raise ValueError("Wrong pivot")
    return ExecutionTrace(query_id=t["task_id"],query=t["dialogue"][0]["content"],steps=steps,
        final_answer=t["finalization"]["text"],task_success=e["metrics"]["similarity"]==1.,
        total_cost_usd=ts.bank.billed(ledger),varied_mode=mode,varied_agent_id=step.agent_id,
        metadata={"pivot":pivot})


def explore(uid,scenarios,send,*,gates=None,offline=False):
    ctx=ts.context(ts.SKILL,uid,"explore","base")
    i=sorted(ts.splits()["train"]).index(uid)
    opening="verify" if i%4==0 else "search" if i%4==1 else None
    saved={}
    base=ts.execute(ctx,scenarios,send,gates=gates,offline=offline,opening=opening,snapshots=saved)
    results={"base":base}
    pairs=[]
    for mode,p in saved.items():
        pivot=len(p["history"])
        alt=ts.execute(dict(ctx,variant=mode),scenarios,send,gates=gates,offline=offline,prefix=p)
        results[mode]=alt
        a,b=(trajectory(r,mode,pivot) for r in (base,alt))
        if a.varied_agent_id==b.varied_agent_id or a.steps[pivot].input_text!=b.steps[pivot].input_text:
            raise ValueError("Unmatched skill pair")
        pairs.extend((a,b))
    return ExplorationBundle(query_id=uid,query=base[0][0]["dialogue"][0]["content"],
                             trajectories=pairs),results


def validate(book,phase):
    parts=ts.splits()
    meta=book.learning_stats
    if (meta.get("fit")!=sorted(parts["train"]) or meta.get("protocol")!=ts.RUN
            or meta.get("controller")!=ts.MODEL or phase not in ("main","select")):
        raise ValueError("Not a matched ToolSandbox handbook")
    if phase=="main" and (meta.get("validation")!=sorted(parts["validation"]) or not meta.get("selected")
                         or meta.get("selected_sha")!=fingerprint(book)):
        raise ValueError("Selection missing or changed")
    skill.catalog(book,skill.MODES)


def fingerprint(book):
    raw=json.dumps(skill.catalog(book,skill.MODES),sort_keys=True,ensure_ascii=False)
    return ts.bank.data.digest(raw.encode())


def fit(rows,client):
    rows=sorted(rows,key=lambda x:x.query_id)
    if [x.query_id for x in rows]!=sorted(ts.splits()["train"]):
        raise ValueError("Expected the 43 train tasks only")
    for x in rows:
        for t in x.trajectories:
            if t.query_id!=x.query_id or any(s.model_name!=ts.WORKER for s in t.steps):
                raise ValueError("Incorrect learning evidence")
    with domain():
        try:
            book=learn.learn(rows,client)
        finally:
            client.ledger.finish()
        book.learning_stats.update(controller=ts.MODEL,protocol=ts.RUN)
        validate(book,"select")
        return book


def candidates(book):
    validate(book,"select")
    with domain():
        options=learn.candidates(book)
    for opt in options:
        opt.handbook.learning_stats.update(fit=book.learning_stats["fit"],controller=ts.MODEL,protocol=ts.RUN)
        validate(opt.handbook,"select")
    return options


def select(book,scenarios,send,*,gates=None,offline=False):
    ids=sorted(ts.splits()["validation"])
    options=candidates(book)
    scores=[]
    records={}
    for candidate in options:
        observations=[]
        for uid in ids:
            ctx=ts.context(ts.SKILL,uid,"select",candidate.name)
            result=ts.execute(ctx,scenarios,send,gates=gates,offline=offline,book=candidate.handbook)
            records[candidate.name,uid]=result
            observations.append((result[0][1]["metrics"]["similarity"]==1.,ts.bank.billed(result[1])))
        scores.append(learn.EvaluationResult(name=candidate.name,accuracy=sum(x for x,_ in observations)/len(ids),
            avg_cost=math.fsum(y for _,y in observations)/len(ids),num_skills=candidate.handbook.num_skills,
            granularity=candidate.granularity))
    winner,ranked=learn.select_pareto_optimal_live(options,scores,skill.policy.LAMBDA)
    result=deepcopy(winner.handbook)
    result.learning_stats.update(selected=winner.name,validation=ids,parent_sha=fingerprint(book),
                                 selected_sha=fingerprint(result))
    validate(result,"main")
    return result,[s.to_dict() for s in ranked],records
