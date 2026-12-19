"""Native check of three preselected tasks with an observed withdrawal, never the full pilot."""
import argparse
import os
import time
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path
from unittest.mock import patch

import run_tau2_jev_litemas as pilot
from probe_tau2_feedback import BASE, OUT, s

IDS = ("airline-021", "telecom-035", "retail-038")
CORE_FILE = "src/routerlab/tau2_jev_litemas.py"


def play(job):
    if job[1] not in IDS:
        raise ValueError("Out of cohort")
    with patch.object(pilot, "OUT", OUT):
        return pilot.play(job)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--run", action="store_true")
    args = parser.parse_args()
    for path in (s.ROOT/".env", s.ROOT.parent/".env"):
        s.load_dotenv(path, override=False)
    cfg, jobs = pilot.prepare()
    old = s.read(BASE/"protocol.json")
    old["sources"][CORE_FILE] = cfg["sources"][CORE_FILE]
    if old != cfg:
        raise ValueError("Unexpected changes beyond Core")
    cfg.update(version="Jev-LiteMAS-Core-feedback-1", selection=list(IDS),
               reference=s.digest(BASE/"protocol.json"), script=s.digest(Path(__file__)))
    target = OUT/"protocol.json"
    if target.exists() and s.read(target) != cfg:
        raise ValueError("Incompatible protocol")
    jobs = [j for j in jobs if j[1] in IDS]
    assert {j[1] for j in jobs} == set(IDS) and len(jobs) == len(IDS)
    pending = []
    for job in jobs:
        eid = job[1]
        routes = s.read(BASE/"dual"/eid/"trajectory.json")["routes"]
        assert any(r.get("outcome") == "withdrawn" and r["at"] == a["at"] and r["choice"] == a["choice"]
                   for r, a in zip(routes, routes[1:]))
        directory = OUT/"dual"/eid
        if not (directory/"result.json").exists():
            if (directory/"trajectory.json").exists():
                raise ValueError(f"Preserve trajectory for evaluation recovery: {eid}")
            pending.append(job)
    print("Eligible pending", [j[1] for j in pending], flush=True)
    if not pending or not args.run:
        return
    if not os.getenv("MODAL_PROXY_TOKEN") or not os.getenv("OPENROUTER_API_KEY"):
        raise ValueError("Missing credentials")
    available = pilot.balance()
    if available < 0.04 + 0.04 * len(pending):
        raise RuntimeError("Insufficient reserve for the selected jobs")
    s.save(target, cfg)
    start = time.monotonic()
    with ProcessPoolExecutor(max_workers=3) as pool:
        futures = [pool.submit(play, job) for job in pending]
        for f in as_completed(futures):
            print(*f.result(), flush=True)
    print("seconds", round(time.monotonic()-start), "API delta", round(available-pilot.balance(), 6))
    if any(not (OUT/"dual"/eid/"result.json").is_file() for eid in IDS):
        raise RuntimeError("Incomplete cohort")


if __name__ == "__main__":
    main()
