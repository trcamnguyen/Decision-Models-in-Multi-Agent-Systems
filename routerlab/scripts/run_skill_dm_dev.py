"""Evaluate the selected handbook on its two development splits. Isolate native simulators."""
import argparse
from concurrent.futures import ProcessPoolExecutor, wait, FIRST_COMPLETED
from collections import Counter
from hashlib import sha256
import json
import multiprocessing as mp
import os
from pathlib import Path
import time

from dotenv import load_dotenv
from skillorchestra_dm import (DATA, ROOT, SETTINGS, NATIVE, NativeEpisode, EpisodeLimit,
    make_clients, setup, native_cli, skill_dm, profile_config, arms, digest, schedule)
from run_toolsandbox_maps_then_parser import install_stable_maps, pilot
from routerlab.toolsandbox.runlog import RunStore
from routerlab.toolsandbox.official import installed_revision, load_named_scenarios
from routerlab.toolsandbox import UPSTREAM_REVISION

OUT = ROOT/"runs/toolsandbox/skill-dm/dev56-s42"
PAIRS = arms(["jev","nemotron"])


def inventory():
    for split in ("validation","train"):
        rows = native_cli._manifest(DATA/"manifests"/f"{split}.json")["episodes"]
        for uid, (router, variant) in schedule(rows, PAIRS):
            yield split, router, variant, uid


def dest(key):
    split, name, variant, uid = key
    return OUT/split/name/variant/"episodes"/f"{uid}.json"


def save(path, data):
    path.parent.mkdir(exist_ok=True, parents=True)
    tmp = path.with_suffix(".partial")
    tmp.write_text(json.dumps(data, ensure_ascii=False, default=str), encoding="utf8")
    tmp.replace(path)


def initialize(text, config, settings, lock, tick, funds, ceiling):
    global prompt, cfg, profiles, scenarios, spend, limit
    prompt, cfg, profiles, spend, limit = text, config, settings["routers"], funds, ceiling
    install_stable_maps(lock, tick)
    scenarios = load_named_scenarios(config["seed"])


class Metered(NativeEpisode):
    def _request(self, invoke):
        with spend.get_lock():
            if spend.value >= limit:
                raise RuntimeError("Spending stop")
        response = super()._request(invoke)
        fee = (response["usage"]["cost_usd"] if isinstance(response, dict)
               else response.usage.cost_usd)
        with spend.get_lock():
            spend.value += fee
        return response


def one(key):
    split, name, variant, uid = key
    path = dest(key)
    profile = profiles[name]
    c = profile_config(cfg, profile)
    clients = make_clients(c)
    calls = []
    for role in ("worker","user"):
        clients[role] = skill_dm.WorkerLog(clients[role], c["models"][role]["checkpoint"], role, calls)
    ep = Metered(uid, scenarios, c, clients)
    if not ep.environment.validate_registry()["ok"]:
        raise RuntimeError("Tool registry mismatch")
    pilot._api.clear()
    err = None
    try:
        try:
            end = skill_dm.run(ep, prompt, variant, skill_dm.choose_with(profile), profile["checkpoint"])
        except EpisodeLimit as exc:
            end, err = str(exc), exc
        elapsed = time.monotonic() - ep.started
        pub, private = ep.result(variant, end, error=err)
        pub.update(router=name, checkpoint=profile["checkpoint"], split=split,
                   model_calls=calls, maps_requests=list(pilot._api), elapsed_including_admission=elapsed,
                   handbook_sha256=digest(DATA/"selected_handbook.json"))
        save(path, {"public":pub,"private":private})
        return "ok", end, pub["usage"]["cost_usd"]
    except Exception as exc:
        kind = type(exc).__name__
        msg = str(exc)[:260] if kind in ("ValueError","DecisionHTTPError","ServiceError","RuntimeError") else kind
        save(path.with_suffix(f".{time.time_ns()}.error.json"), dict(key=key, error=kind, message=msg,
             usage=ep.usage, calls=calls, decisions=ep.coordination, trajectory=ep.dispatches))
        return "error", msg, sum(x.get("cost_usd",0) for x in ep.usage.values())


def summarize():
    for split in ("train","validation"):
        for name, variant in PAIRS:
            paths = [dest(k) for k in inventory() if k[:3]==(split,name,variant)]
            if not all(p.exists() for p in paths):
                continue
            folder = paths[0].parent.parent
            data = [json.loads(p.read_bytes()) for p in paths]
            for k, f in (("public","public_trace"),("private","private_eval")):
                for row,p in zip(data,paths):
                    assert row[k]["task_id"] == p.stem
                (folder/f"{f}.jsonl").write_text("".join(json.dumps(x[k],ensure_ascii=False)+"\n" for x in data), encoding="utf8")
            RunStore(folder, resume=True).summarize()


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--execute",action="store_true")
    p.add_argument("--workers",type=int,default=5)
    p.add_argument("--stop-usd",type=float,default=.80)
    args=p.parse_args()
    settings,config,text=setup(DATA)
    if installed_revision()!=UPSTREAM_REVISION:
        raise ValueError("Wrong sandbox revision")
    keys=list(inventory())
    assert len(set(keys))==len(keys)==224
    remaining=[k for k in keys if not dest(k).exists()]
    print("Pending",len(remaining),"of",len(keys),flush=True)
    if not args.execute:
        return
    for root in (ROOT,ROOT.parent):
        load_dotenv(root/".env")
    if not all(os.getenv(k) for k in ("OPENROUTER_API_KEY","RAPID_API_KEY")):
        raise RuntimeError("Missing API key")
    if not 0 < args.stop_usd <= 1 or not 1 <= args.workers <= 8:
        raise ValueError("Invalid spending stop or worker count")
    os.environ["POLARS_MAX_THREADS"]="1"
    os.environ["OMP_NUM_THREADS"]="1"
    os.environ["OPENBLAS_NUM_THREADS"]="1"
    files=[SETTINGS,NATIVE,Path(skill_dm.__file__),DATA/"selected_handbook.json",
           DATA/"manifests/train.json",DATA/"manifests/validation.json"]
    snapshot=dict(sha256={f.name:digest(f) for f in files},seed=config['seed'],maps=pilot.MAPS_NEW,
                  prompt_sha256=sha256(text.encode()).hexdigest(),cohort=keys,revision=UPSTREAM_REVISION)
    meta=OUT/"protocol.json"
    if meta.exists():
        if json.loads(meta.read_bytes())!=json.loads(json.dumps(snapshot)):
            raise RuntimeError("Protocol drift")
    else:
        save(meta,snapshot)
    initial=0
    for path in OUT.glob("*/*/*/episodes/*.json"):
        row=json.loads(path.read_bytes())
        initial+=row["public"]["usage"]["cost_usd"] if "public" in row else sum(z.get("cost_usd",0) for z in row["usage"].values())
    spend=mp.Value("d",initial)
    errors=Counter()
    count=len(keys)-len(remaining)
    with ProcessPoolExecutor(max_workers=args.workers,initializer=initialize,
             initargs=(text,config,settings,mp.Lock(),mp.Value("d",0),spend,args.stop_usd)) as pool:
        jobs={}
        while remaining or jobs:
            while remaining and len(jobs)<args.workers and spend.value<args.stop_usd and sum(errors.values())<8:
                key=remaining.pop(0)
                jobs[pool.submit(one,key)]=key
            if not jobs:
                break
            for job in wait(jobs,return_when=FIRST_COMPLETED)[0]:
                key=jobs.pop(job)
                status,why,cost=job.result()
                if status=="ok":
                    count+=1
                else:
                    errors[key]+=1
                    if errors[key]<2 and not any(x in why for x in ("checkpoint","HTTP 400","HTTP 404","HTTP 401","Spending stop")):
                        remaining.append(key)
                print(count,status,key,why,round(cost,6),round(spend.value,6),flush=True)
    summarize()
    print("Completed",count,"spent",spend.value,flush=True)
    if count!=len(keys):
        raise SystemExit(2)


if __name__=="__main__":
    main()
