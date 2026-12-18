"""Global Single Pilot54. Offline preflight by default. --run resumes scored runs."""
from __future__ import annotations
import argparse
from concurrent.futures import ProcessPoolExecutor, wait, FIRST_COMPLETED
from datetime import datetime, timezone
from functools import lru_cache
import hashlib
import json
import os
from pathlib import Path
import random
import subprocess
import sys
import time
import traceback

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
os.environ.setdefault("LITELLM_LOCAL_MODEL_COST_MAP", "True")
os.environ.setdefault("LOGURU_LEVEL", "CRITICAL")
from dotenv import load_dotenv
from routerlab import tau2_global as g
from tau2.data_model.simulation import TextRunConfig, SimulationRun, TerminationReason
from litellm.exceptions import ContextWindowExceededError
from tau2.evaluator import evaluator_nl_assertions as judge
from tau2.evaluator import evaluator_communicate as communication
from tau2.evaluator.evaluator import evaluate_simulation, EvaluationType
from tau2.multilingual.runtime import pin_language_artifacts, resolve_task
from tau2.runner.build import build_text_orchestrator, _build_env_kwargs
from tau2.runner.helpers import select_run_tasks
from tau2.runner.presets import binding_revision

OUT = ROOT / "runs/tau2_global/single-qwen35-2b-pilot54-s42"
MODEL = "Qwen/Qwen3.5-2B"
CALLER = "deepseek/deepseek-v4.1-flash-1214"
JUDGE = "openrouter/openai/gpt-5.4-mini"
COMMUNICATE = "openrouter/openai/gpt-5.5"
FIRST_RUN = "c516100475fa033cad9cd2862fe037ee0d7d0ad0cca7840ac0a8d61e7fbec4f4"
FIRST_ADAPTER = "8e94675cf182384bbd62330296dbf01041f1876d2190c9ac68d3024115447977"
from routerlab.telecom.endpoints import modal_endpoint
ENDPOINT = modal_endpoint("qwen35-2b")
COMMON = dict(temperature=0, top_p=1, max_tokens=512, num_retries=2)
WORKER = dict(COMMON, timeout=360, api_base=ENDPOINT, api_key="os.environ/MODAL_PROXY_TOKEN",
              extra_body={"chat_template_kwargs": {"enable_thinking":False}})
USER = dict(COMMON, timeout=60, extra_body={"provider":{"only":["together"],"allow_fallbacks":False},
                                         "reasoning":{"enabled":False}})
bundles = lru_cache(maxsize=2)(g.catalog)


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def save(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = json.dumps(data, ensure_ascii=False, indent=2)
    for name in ("OPENROUTER_API_KEY","MODAL_PROXY_TOKEN"):
        if os.getenv(name) and os.environ[name] in payload:
            raise RuntimeError("Credential in artifact")
    tmp = path.with_suffix(".tmp")
    tmp.write_text(payload, encoding="utf-8")
    tmp.replace(path)


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def conf(dom, mode, ids):
    solo = mode=="no_user" and dom=="telecom"
    return TextRunConfig(domain=dom, language="en", agent="llm_agent_solo" if solo else "llm_agent",
        user="dummy_user" if solo else "user_simulator", task_ids=ids, task_split_name="base",
        llm_agent="openai/"+MODEL, llm_args_agent=WORKER, llm_user="openrouter/"+CALLER,
        llm_args_user=USER, max_steps=150, max_errors=10, timeout=900,
        seed=42, num_trials=1, max_concurrency=1, workers=0, benchmark=None,
        enforce_communication_protocol=False, auto_review=False, max_retries=0, hallucination_retries=0)


def prepare():
    import tau2
    repo = Path(os.environ["TAU2_ROOT"]).resolve()
    if not Path(tau2.__file__).resolve().is_relative_to(repo / "src"):
        raise ValueError("Wrong tau2 installation")
    sha = subprocess.check_output(["git","-C",str(repo),"rev-parse","HEAD"],text=True).strip()
    protocol = dict(revision=sha, worker=MODEL, worker_args=WORKER, caller=CALLER,
                    caller_args=USER, judge=JUDGE, communicate=COMMUNICATE, communicate_max_tokens=2048,
                    ticket_input="static_user_message", seed=42, trials=1, domains={},
                    code=[digest(Path(__file__)),digest(Path(g.__file__))],
                    catalog={m:g.signature(bundles(m)) for m in g.MODES})
    plan = {m:[] for m in g.MODES}
    for dom in g.DOMAINS:
        filename = "telecom_text_v1_pilot24_s42.json" if dom=="telecom" else f"{dom}_text_pilot15_s42.json"
        manifest = read(ROOT/"manifests"/filename)
        ids = [r["canonical_task_id"] for r in manifest["episodes"]]
        assert len(ids)==len(set(ids))==(24 if dom=="telecom" else 15)
        assert manifest["upstream_revision"]==sha and manifest["seed"]==42
        for src in manifest.get("sources",[]):
            assert digest(repo/"data/tau2"/src["path"])==src["sha256"]
        cfg = conf(dom,"dual",ids)
        loaded = pin_language_artifacts(cfg)
        binding = binding_revision(loaded)
        tasks = {t.id:t for t in select_run_tasks(cfg,loaded)}
        assert set(ids)==set(tasks)
        protocol["domains"][dom] = dict(manifest=manifest, binding=binding)
        for mode in g.MODES:
            config = cfg
            if mode=="no_user" and dom=="telecom":
                config=conf(dom,mode,ids)
                assert binding_revision(pin_language_artifacts(config))==binding
            for i,row in enumerate(manifest["episodes"]):
                t=tasks[row["canonical_task_id"]]
                context=resolve_task(loaded,t,42)
                if mode=="no_user":
                    assert g.ticket_for(dom,t)
                if i==0:
                    obj=g.attach(build_text_orchestrator(config,t,seed=42,language_context=context),
                                 dom,mode,bundles(mode))
                    assert obj.solo_mode==(mode=="no_user") and not obj.validate_communication
                    print("preflight",dom,mode,len(ids),len(obj.agent.tools),flush=True)
                plan[mode].append((mode,row["episode_id"],config,t,context))
    for jobs in plan.values():
        random.Random(42).shuffle(jobs)
    protocol["order"]=[row[1] for row in plan["dual"]]
    return protocol,plan


def summarize(sim, dispatches, grading, mode):
    messages=sim["messages"]
    def usage(role):
        calls=[m["raw_data"] for m in messages if m["role"]==role and m.get("raw_data")]
        tokens=[x.get("usage") or {} for x in calls]
        return dict(calls=len(calls),models=sorted({x.get("model","") for x in calls}),
                    providers=sorted({x.get("provider") or "" for x in calls}),
                    tokens=sum(x.get("total_tokens") or 0 for x in tokens),
                    usd=sum(x.get("cost") or 0 for x in tokens) if role=="user" else None)
    worker,caller=usage("assistant"),usage("user")
    if worker["models"]!=[MODEL]:
        raise RuntimeError("Unexpected worker")
    if mode=="dual":
        if caller["models"]!=[CALLER] or caller["providers"]!=["Together"]:
            raise RuntimeError("Unexpected caller")
    elif any(x["role"]=="user" for x in messages):
        raise RuntimeError("Caller in ticket mode")
    return dict(reward=sim["reward_info"]["reward"], reason=sim["termination_reason"],
                worker=worker,caller=caller,judge=grading,
                wrong_domain=sum(x["status"]=="wrong_domain" for x in dispatches),
                invalid=sum(x["status"]=="invalid" for x in dispatches),
                tool_errors=sum(bool(m.get("error")) for m in messages if m["role"]=="tool"))


def recovered_context(directory, obj, context, task):
    """Preserve a completed context overflow, never retry it for a better answer."""
    for f in sorted(directory.glob("error-*.json")):
        error=read(f)
        if error["kind"]!="ContextWindowExceededError" or not error.get("messages"):
            continue
        h=error["messages"]
        first,last=(datetime.fromisoformat(x["timestamp"]) for x in (h[0],h[-1]))
        for message in h:
            if message["role"]!="assistant":
                continue
            raw=message["raw_data"]["choices"][0]["message"]
            for call in raw.get("tool_calls") or []:
                name=call["function"]["name"]
                dom,_,tool=name.partition("__")
                status=("wrong_domain" if dom in g.DOMAINS and dom!=obj.agent.dispatch.domain
                        else "ok" if dom==obj.agent.dispatch.domain and tool in obj.agent.dispatch.allowed
                        else "invalid")
                obj.agent.dispatch.log.append(dict(name=name,status=status,id=call["id"]))
        return SimulationRun(id=f.stem,task_id=task.id,start_time=h[0]["timestamp"],
            end_time=h[-1]["timestamp"],duration=(last-first).total_seconds(),
            termination_reason=TerminationReason.CONTEXT_WINDOW_EXCEEDED,
            messages=h,seed=42,mode=obj.mode.value,language_context=context,
            info={"source":f.name,"timing":"observed message timestamps"})
    return None


def play(job, choice="required"):
    mode,eid,config,task,context=job
    dom=config.domain
    label="no_user_auto" if mode=="no_user" and choice=="auto" else mode
    directory=OUT/label/eid
    stage="build"
    start=time.monotonic()
    obj=None
    try:
        obj=g.attach(build_text_orchestrator(config,task,seed=42,language_context=context),
                     dom,mode,bundles(mode))
        if mode=="no_user":
            obj.agent.ticket_choice=choice
        checkpoint=directory/"trajectory.json"
        if checkpoint.exists():
            record=read(checkpoint)
            sim=SimulationRun.model_validate(record["simulation"])
        else:
            stage="run"
            sim=recovered_context(directory,obj,context,task) if mode=="no_user" else None
            if sim is None:
                try:
                    sim=obj.run()
                except ContextWindowExceededError:
                    if not obj.trajectory:
                        raise
                    obj.done=True
                    obj.termination_reason=TerminationReason.CONTEXT_WINDOW_EXCEEDED
                    sim=obj._finalize()
            sim.language_context=obj.call_context.language
            sim.policy=obj.agent.domain_policy
            record=dict(mode=mode,domain=dom,id=eid,dispatches=obj.agent.dispatch.log,
                        simulation=sim.model_dump(mode="json"),elapsed=sim.duration)
            save(checkpoint,record)
        stage="evaluation"
        assert sim.task_id==task.id and sim.seed==42 and sim.language_context==context
        grading=[]
        original=judge.generate
        previous=communication.generate
        def grade(**kwargs):
            model=COMMUNICATE if kwargs["call_name"]=="communicate_info_eval" else JUDGE
            if model==COMMUNICATE:
                kwargs["max_tokens"]=2048
            kwargs.update(model=model, extra_body={"provider":{"only":["openai"],"allow_fallbacks":False},
                                                 "reasoning":{"effort":"low"}})
            kwargs.pop("reasoning_effort",None)
            reply=original(**kwargs)
            raw=reply.raw_data or {}
            grading.append(dict(model=raw.get("model"),provider=raw.get("provider"),
                                usd=(raw.get("usage") or {}).get("cost")))
            return reply
        judge.generate=grade
        communication.generate=grade
        try:
            # Only Telecom's environment constructor supports native solo replay.
            reward=evaluate_simulation(simulation=sim,task=task,evaluation_type=EvaluationType.ALL,
                solo_mode=(dom=="telecom" and mode=="no_user"),domain=dom,
                env_kwargs=_build_env_kwargs(config,task,language_context=context) or None,
                communicate_scoring=obj.call_context.communicate_scoring,
                customer_language=context.provider_language)
        finally:
            judge.generate=original
            communication.generate=previous
        sim.reward_info=reward
        stage="verify"
        values=summarize(sim.model_dump(mode="json"),record["dispatches"],grading,mode)
        result=dict(id=eid,mode=mode,domain=dom,elapsed=record["elapsed"],**values,
                    reward_info=reward.model_dump(mode="json"))
        save(directory/"result.json",result)
        return eid,values["reward"],values["reason"],values["worker"]["calls"],values["wrong_domain"]
    except Exception as e:
        error=dict(stage=stage,kind=type(e).__name__,status=getattr(e,"status_code",None),
                   stack=[f"{Path(f.filename).name}:{f.name}:{f.lineno}" for f in traceback.extract_tb(e.__traceback__)[-7:]])
        if obj is not None and stage=="run":
            error["messages"]=[m.model_dump(mode="json") for m in obj.trajectory]
        save(directory/f"error-{time.time_ns()}.json",error)
        return eid,None,stage,type(e).__name__,error["status"]


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--run",action="store_true")
    p.add_argument("--mode",choices=(*g.MODES,"both"),default="both")
    p.add_argument("--ticket-choice",choices=("required","auto"),default="required")
    p.add_argument("--jobs",type=int,choices=range(1,9),default=6)
    opts=p.parse_args()
    for path in (ROOT/".env",ROOT.parent/".env"):
        load_dotenv(path,override=False)
    protocol,plan=prepare()
    if not opts.run:
        return 0
    if not os.getenv("TAU2_MODAL_WORKSPACE"):
        raise ValueError("Export TAU2_MODAL_WORKSPACE before starting Python")
    if not all(os.getenv(k) for k in ("MODAL_PROXY_TOKEN","OPENROUTER_API_KEY")):
        raise ValueError("Missing credentials")
    path=OUT/"protocol.json"
    if path.exists() and read(path)!=protocol:
        # Original Airline Communicate attempted direct OpenAI (401). Preserve
        # its exact protocol and reuse its trajectories, changing judge transport only.
        legacy={k:v for k,v in protocol.items() if k not in ("communicate","communicate_max_tokens","ticket_input")}
        legacy["code"]=[FIRST_RUN, FIRST_ADAPTER]
        if read(path)!=legacy:
            raise ValueError("Refusing to mix runs")
        path=OUT/"protocol_ticket_input.json"
        previous={**protocol,"code":["523b966e7ca558c2495dbafbba384be31cc675f0c08154a7ea28aae65c975aaf",
                                    "2d4071053cb9f81c90d3275458888e6eeb158a5c34971976749a8b91fd0dcedb"]}
        if not path.exists() or read(path)!=previous:
            raise RuntimeError("Only the pinned original can resume its existing episodes")
        path=OUT/"protocol_context_handling.json"
        if path.exists() and read(path)!=protocol:
            raise ValueError("Refusing to mix resumed runs")
    if not path.exists():save(path,protocol)
    if opts.ticket_choice=="auto":
        auto_path=OUT/"protocol_no_user_auto.json"
        alternate={**protocol,"ticket_choice":"auto"}
        if auto_path.exists() and read(auto_path)!=alternate:
            raise ValueError("Incompatible ticket-choice experiment")
        if not auto_path.exists():save(auto_path,alternate)
    failures=0
    run_failures=0
    with ProcessPoolExecutor(max_workers=opts.jobs) as pool:
        for mode in (g.MODES if opts.mode=="both" else [opts.mode]):
            label="no_user_auto" if mode=="no_user" and opts.ticket_choice=="auto" else mode
            pending=[j for j in plan[mode] if not (OUT/label/j[1]/"result.json").exists()]
            active={}
            print(mode,"pending",len(pending),flush=True)
            while active or pending:
                while pending and len(active)<opts.jobs and run_failures<3:
                    job=pending.pop(0)
                    active[pool.submit(play,job,opts.ticket_choice)]=job[1]
                if not active:break
                for future in wait(active,return_when=FIRST_COMPLETED).done:
                    active.pop(future)
                    values=future.result()
                    print(datetime.now(timezone.utc).isoformat(),mode,*values,flush=True)
                    if values[1] is None:
                        failures+=1
                        if values[2]!="evaluation":
                            run_failures+=1
            rows=[read(f) for f in (OUT/label).glob("*/result.json")]
            print(mode,len(rows),sum(r["reward"] for r in rows),flush=True)
    return int(failures>0)

if __name__=="__main__":
    sys.exit(main())
