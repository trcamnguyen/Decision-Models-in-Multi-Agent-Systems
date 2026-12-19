"""Global200 paired native Dual, seed 42. Preflight only unless --run."""
import argparse
import hashlib
import json
import os
import random
import subprocess
import time
from concurrent.futures import ProcessPoolExecutor, wait, FIRST_COMPLETED
from functools import partial
from pathlib import Path
from unittest.mock import patch
import run_tau2_jev_litemas as jev
from run_tau2_jev_litemas import s, core

OUT = s.OUT.parent/"global200-l4-s42"
MANIFEST = s.ROOT/"manifests/tau2_global200_s42.json"
ARMS = ("single", "prerequisite")
COUNTS = {"airline":35, "retail":85, "telecom":80}


def published_reference():
    """Build a fresh protocol from the public Pilot54 inputs without private run logs."""
    from dataclasses import asdict
    paired, plan = s.prepare()
    if [job[1] for job in plan["dual"]] != list(s.read(
            s.ROOT/"manifests/tau2_global_single_dual_frozen_s42.json")["scores"]):
        raise ValueError("Pilot54 membership changed")
    if not core.WRITES <= {tool.name for tool in s.bundles("dual")[1]}:
        raise ValueError("Write catalog changed")
    files = [*Path(__file__).parent.glob("run_tau2_global*.py"), Path(jev.__file__),
             *(s.ROOT/"src/routerlab").glob("tau2*.py"), s.ROOT/"src/routerlab/decision_models.py",
             s.ROOT/"src/routerlab/telecom/endpoints.py"]
    return dict(paired=paired, revision_mode=ARMS[1], router=asdict(core.d.ROUTER),
                decision=asdict(core.ROUTE), screen=asdict(core.SCREEN), writes=sorted(core.WRITES),
                reviewer=core.REVIEWER, review_prompt=core.REVIEW, review_provider="Together",
                max_revisions=core.MAX_REVISIONS,
                sources={f.resolve().relative_to(s.ROOT).as_posix():s.digest(f) for f in files})


def prepare(*, run=False):
    import tau2
    repo = Path(os.environ["TAU2_ROOT"]).resolve()
    if not Path(tau2.__file__).resolve().is_relative_to(repo/"src"):
        raise ValueError("Unexpected simulator")
    archive = s.OUT.parent/"jev-action-feedback-s42/protocol.json"
    ref = s.read(archive) if archive.exists() else published_reference()
    sha = subprocess.check_output(["git","-C",str(repo),"rev-parse","HEAD"], text=True).strip()
    if sha != ref["paired"]["revision"] or ref["revision_mode"] != ARMS[1]:
        raise ValueError("Reference mismatch")
    for f,h in ref["sources"].items():
        if s.digest(s.ROOT/f) != h:
            raise ValueError(f"Source drift {f}")
    if ref["paired"]["code"] != [s.digest(Path(x.__file__)) for x in (s,s.g)]:
        raise ValueError("Single changed")
    if s.g.signature(s.bundles("dual")) != ref["paired"]["catalog"]["dual"]:
        raise ValueError("Global tool catalog changed")
    data = repo/"data/tau2/domains"
    rows, configs, jobs = [], {}, {}
    for dom,n in COUNTS.items():
        source = data/dom
        pilot = ref["paired"]["domains"][dom]["manifest"]["episodes"]
        exclude = {r["canonical_task_id"] for r in pilot}
        split = "base"
        if dom == "telecom":
            split = "full"
            exclude.update(r["canonical_task_id"] for r in s.read(s.ROOT/"manifests/telecom_text_v1_full50_s42.json")["episodes"])
        universe = s.read(source/"split_tasks.json")[split]
        rank = lambda k: hashlib.sha256(f"42|{dom}|{k}".encode()).hexdigest()
        chosen = set(sorted(set(universe)-exclude,key=rank)[:n])
        block = [dict(domain=dom, episode_id=f"{dom}-{idx:03d}",canonical_task_id=t["id"])
                 for idx,t in enumerate(s.read(source/"tasks.json"),1) if t["id"] in chosen]
        assert len(block)==n and not chosen.intersection(exclude)
        rows.extend(block)
        ids = [r["canonical_task_id"] for r in block]
        cfg = s.conf(dom,"dual",ids).model_copy(update={"task_split_name":split})
        loaded = s.pin_language_artifacts(cfg)
        tasks = {x.id:x for x in s.select_run_tasks(cfg,loaded)}
        assert set(tasks)==chosen
        configs[dom] = dict(binding=s.binding_revision(loaded), split=split,
                            tasks_sha=s.digest(source/"tasks.json"),split_sha=s.digest(source/"split_tasks.json"))
        for r in block:
            task = tasks[r["canonical_task_id"]]
            ctx = s.resolve_task(loaded,task,42)
            eid = r["episode_id"]
            jobs[eid] = ("dual",eid,cfg,task,ctx)
        obj = s.g.attach(s.build_text_orchestrator(cfg,task,seed=42,language_context=ctx),dom,"dual",s.bundles("dual"))
        assert not obj.solo_mode and not obj.validate_communication
        # Preflight creates a throwaway orchestrator. Live jobs construct their own adapters.
        if run:
            core.attach(obj,s.bundles("dual"),revision_mode=ARMS[1])
        else:
            with patch.object(core.base, "build_decision_adapter", return_value=(None, None)):
                core.attach(obj,s.bundles("dual"),revision_mode=ARMS[1])
        print(dom,len(block),"excluded",len(exclude),flush=True)
    assert len(jobs)==len(rows)==200
    manifest = dict(seed=42,revision=sha,trials=1,counts=COUNTS,
                    selection="Lowest SHA256(42|domain|canonical_task_id) after excluding Pilot54 and Telecom official50. Episode suffix = 1-based tasks.json position.",
                    episodes=rows)
    order = list(jobs)
    rng = random.Random(42)
    rng.shuffle(order)
    schedule = [(a,k) for k in order for a in rng.sample(ARMS,2)]
    protocol = dict(domains=configs, manifest=manifest, schedule=schedule, gpu="L4",
                    deployment=s.digest(s.ROOT/"deploy/modal_telecom_slm.py"),
                    paired={k:v for k,v in ref["paired"].items() if k not in ("domains","order")},
                    mas={k:v for k,v in ref.items() if k not in ("references","paired","selection","reference","script","version")},
                    runner=s.digest(Path(__file__)))
    if s.read(MANIFEST) != manifest:
        raise ValueError("Global200 differs from the published manifest")
    return jobs,schedule,protocol


def lock_protocol(protocol, run):
    file = OUT/"protocol.json"
    if file.exists():
        if s.read(file) != json.loads(json.dumps(protocol)):
            raise ValueError(f"Refusing to mix runs {file}")
    elif OUT.exists() and any(OUT.iterdir()):
        raise ValueError("Existing results without a run protocol")
    elif run:
        s.save(file,protocol)


def directory(a,eid):
    return OUT/a/"dual"/eid


def play(a,job):
    root = OUT/a
    folder = directory(a,job[1])
    if (folder/"result.json").exists():
        raise ValueError("Already scored")
    if a=="single":
        with patch.object(s,"OUT",root):
            return s.play(job)
    with patch.object(jev,"OUT",root), patch.object(core,"attach",partial(core.attach,revision_mode="prerequisite")):
        return jev.play(job)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run",action="store_true")
    parser.add_argument("--jobs",type=int,choices=range(1,9),default=8)
    args = parser.parse_args()
    for f in (s.ROOT/".env",s.ROOT.parent/".env"):
        s.load_dotenv(f,override=False)
    if args.run and (s.ENDPOINT.startswith("https://unconfigured.invalid") or not all(
            os.getenv(k) for k in ("MODAL_PROXY_TOKEN","OPENROUTER_API_KEY"))):
        raise ValueError("Set TAU2_MODAL_WORKSPACE, MODAL_PROXY_TOKEN and OPENROUTER_API_KEY")
    jobs,order,protocol = prepare(run=args.run)
    lock_protocol(protocol,args.run)
    pending = [(a,e) for a,e in order if not (directory(a,e)/"result.json").exists()]
    print("pending",len(pending),flush=True)
    if not pending or not args.run:
        return
    budget = OUT/"budget.json"
    guard = s.read(budget) if budget.exists() else dict(start_api=jev.balance(),seconds=0,checks=[])
    initial = guard["seconds"]
    start = time.monotonic()
    last = -100
    available = 0
    active = {}
    attempts = {}
    errors = 0
    # Reserve at least 1200 seconds of GPU time for in-flight work and scale-down.
    with ProcessPoolExecutor(max_workers=args.jobs) as pool:
        while pending or active:
            elapsed = time.monotonic()-start
            guard["seconds"] = initial+elapsed
            if elapsed-last >= 65:
                try:
                    available = jev.balance()
                except OSError:
                    available = 0
                last = elapsed
                guard["checks"].append([int(time.time()),available,round(guard["seconds"]),len(pending),len(active)])
                print("CHECK",guard["checks"][-1],flush=True)
            s.save(budget,guard)
            while pending and len(active)<args.jobs and errors<8 and available>0.32 and guard["seconds"]<15600:
                a,e = pending.pop(0)
                attempts[a,e]=attempts.get((a,e),0)+1
                active[pool.submit(play,a,jobs[e])] = (a,e)
            if not active:
                break
            for future in wait(active,timeout=15,return_when=FIRST_COMPLETED).done:
                a,e = active.pop(future)
                result = future.result()
                print(round(elapsed),a,*result,flush=True)
                if result[1] is None:
                    errors += 1
                    if attempts[a,e]<2 and (result[3] in ("RateLimitError","Timeout","APIConnectionError","ServiceUnavailableError","InternalServerError","DecisionHTTPError","ReadTimeout","URLError") or result[-1] in (408,429,500,502,503,504)):
                        pending.append((a,e))
    guard["seconds"] = initial+time.monotonic()-start
    s.save(budget,guard)
    missing = [(a,e) for a,e in order if not (directory(a,e)/"result.json").exists()]
    print("MISSING",len(missing),missing[:15],flush=True)
    if missing:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
