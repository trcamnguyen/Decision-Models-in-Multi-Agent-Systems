"""Mammoth V3.1 only. Offline lock check unless --run is supplied."""
import argparse
from concurrent.futures import ProcessPoolExecutor, wait, FIRST_COMPLETED
from dataclasses import asdict
from datetime import datetime, timezone
import json
import os
from pathlib import Path
from unittest.mock import patch

import run_tau2_global_v3 as ref
from run_tau2_global_v3 import s, v3
from routerlab import tau2_dynamic_v31 as impl

OUT = ref.OUT.parent / "mammoth-v31-qwen35-2b-pilot54-s42"


def play(job):
    with patch.object(ref, "OUT", OUT), patch.object(v3, "attach", impl.attach):
        return ref.play(job)


def protocol_and_jobs():
    config, jobs = ref.protocol_and_jobs()
    prev = s.read(ref.OUT / "protocol.json")
    if prev != config:
        raise ValueError("V3 reference changed")
    config.update(version="3.1", router=asdict(impl.ROUTER), decision=asdict(impl.CONTRACT),
                  public_state="customer history, tool actions and results, recent speech, native steps left")
    for f in (Path(__file__), Path(impl.__file__)):
        config["sources"][f.resolve().relative_to(s.ROOT).as_posix()] = s.digest(f)
    for f in [ref.OUT/"protocol.json"] + [ref.OUT/"dual"/j[1]/n for j in jobs
                                         for n in ("result.json","trajectory.json")]:
        config["references"][f.relative_to(s.ROOT).as_posix()] = s.digest(f)
    return json.loads(json.dumps(config)), jobs


def launch(out, prepare, worker):
    parser = argparse.ArgumentParser()
    parser.add_argument("--run",action="store_true")
    parser.add_argument("--jobs",type=int,choices=range(1,6),default=5)
    args = parser.parse_args()
    for path in (s.ROOT/".env",s.ROOT.parent/".env"):
        s.load_dotenv(path,override=False)
    config, jobs = prepare()
    target = out/"protocol.json"
    if target.exists() and s.read(target) != config:
        raise ValueError("Incompatible protocol")
    pending = [j for j in jobs if not (out/"dual"/j[1]/"result.json").exists()]
    print(config["version"],config["router"]["checkpoint"],len(pending),"unscored",flush=True)
    if not args.run:
        return 0
    if not all(os.getenv(k) for k in ("MODAL_PROXY_TOKEN","OPENROUTER_API_KEY")):
        raise ValueError("Missing credentials")
    if not target.exists():
        s.save(target,config)
    active = {}
    failures = 0
    with ProcessPoolExecutor(max_workers=args.jobs) as pool:
        while active or pending:
            while pending and len(active)<args.jobs and failures<3:
                job = pending.pop(0)
                active[pool.submit(worker,job)] = job[1]
            if not active:
                break
            for future in wait(active,return_when=FIRST_COMPLETED).done:
                active.pop(future)
                values = future.result()
                print(datetime.now(timezone.utc).isoformat(),*values,flush=True)
                failures += values[1] is None
    ref.v1.frozen()
    rows = [s.read(f) for f in (out/"dual").glob("*/result.json")]
    print("scored",len(rows),"pass",sum(r["reward"] for r in rows))
    return int(len(rows)!=54 or failures>0)


if __name__ == "__main__":
    raise SystemExit(launch(OUT,protocol_and_jobs,play))
