"""Native Dual, only the thirteen IDs reviewed in the original Jev-LiteMAS pilot."""
import argparse
import csv
import os
import time
from concurrent.futures import FIRST_COMPLETED, ProcessPoolExecutor, wait
from functools import partial
from pathlib import Path
from unittest.mock import patch

import run_tau2_jev_litemas as pilot
from probe_tau2_action_feedback import OUT, BASE, core, s

MODE = "prerequisite"
CORE_FILE = "src/routerlab/tau2_jev_litemas.py"


def selected():
    metrics = list(csv.DictReader((BASE/"paired.csv").read_text(encoding="utf-8-sig").splitlines()))
    assert len({r["id"] for r in metrics}) == len(metrics) == 54
    chosen = []
    for r in metrics:
        eid = r["id"]
        routes = s.read(BASE/"dual"/eid/"trajectory.json")["routes"]
        assert sum("review" in x for x in routes) == int(r["core_reviews"])
        if int(r["core_reviews"]):
            chosen.append(r)
    assert len(chosen) == 13
    return [r["id"] for r in sorted(chosen,key=lambda r:-float(r["core_elapsed"]))]


def play(job):
    # Only the expert's private message construction changes. Reuse native scoring and costing.
    with patch.object(pilot,"OUT",OUT), patch.object(core,"attach",partial(core.attach,revision_mode=MODE)):
        return pilot.play(job)


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--run",action="store_true")
    args = p.parse_args()
    for path in (s.ROOT/".env",s.ROOT.parent/".env"):
        s.load_dotenv(path,override=False)
    cfg, jobs = pilot.prepare()
    old = s.read(BASE/"protocol.json")
    old["sources"][CORE_FILE] = cfg["sources"][CORE_FILE]
    if old != cfg:
        raise RuntimeError("Unplanned protocol drift")
    ids = selected()
    choices = {j[1]:j for j in jobs}
    cfg.update(version="Jev-LiteMAS-action-1",revision_mode=MODE,selection=ids,
               reference=s.digest(BASE/"protocol.json"),script=s.digest(Path(__file__)))
    lock = OUT/"protocol.json"
    if lock.exists() and s.read(lock) != cfg:
        raise ValueError("Different configuration")
    pending = []
    for eid in ids:
        path = OUT/"dual"/eid
        if (path/"result.json").exists():
            continue
        if (path/"trajectory.json").exists():
            raise RuntimeError("Recover evaluation separately for "+eid)
        pending.append(choices[eid])
    print("Reviewed cohort",len(ids),"pending",len(pending),flush=True)
    if not args.run or not pending:
        return
    if not os.getenv("MODAL_PROXY_TOKEN") or not os.getenv("OPENROUTER_API_KEY"):
        raise ValueError("Missing credentials")
    probe = s.read(OUT/"prerequisite_protocol.json")
    if probe["sources"][Path(core.__file__).name] != cfg["sources"][CORE_FILE]:
        raise RuntimeError("Expert code differs from replay")
    if probe["traces"] != s.read(OUT/"probe_protocol.json")["traces"]:
        raise RuntimeError("Unpaired probe")
    extra = {r["key"]:r for r in s.read(OUT/"prerequisite_results.json")}
    replay = [{**r, **extra[r["key"]]} for r in s.read(OUT/"probe_results.json") if r["source"]=="core"]
    if len(replay)!=18 or sum((r["original"]=="identical")-(r[MODE]=="identical") for r in replay)<4:
        raise RuntimeError("Replay gate failed")
    start = pilot.balance()
    if start < 0.70:
        raise RuntimeError("Insufficient API reserve")
    s.save(lock,cfg)
    begin = time.monotonic()
    active = {}
    last_check = begin
    with ProcessPoolExecutor(max_workers=5) as pool:
        while active or pending:
            if time.monotonic()-last_check > 90:
                if start-pilot.balance()>0.45:
                    raise RuntimeError("API limit for new jobs")
                last_check = time.monotonic()
            while pending and len(active)<5 and time.monotonic()-begin < 1450:
                job = pending.pop(0)
                active[pool.submit(play,job)] = job[1]
            if not active:
                break
            for future in wait(active,timeout=30,return_when=FIRST_COMPLETED).done:
                active.pop(future)
                print(*future.result(),flush=True)
    print("seconds",round(time.monotonic()-begin),"API delta",round(start-pilot.balance(),6))
    if any(not (OUT/"dual"/eid/"result.json").exists() for eid in ids):
        raise RuntimeError("Incomplete cohort")


if __name__ == "__main__":
    main()
