"""V3.2 Dual Pilot54 with optional review of proposed writes."""
from dataclasses import asdict
import json
from pathlib import Path
from unittest.mock import patch
import run_tau2_global_v31 as prior
from run_tau2_global_v31 import ref,s,v3
from routerlab import tau2_dynamic_v32 as impl

OUT = ref.OUT.parent/"mammoth-v32-qwen35-2b-pilot54-s42"


def play(job):
    summarize = s.summarize

    def measure(sim, dispatches, grading, mode):
        # Only executed proposals appear in native history. Count all other
        # generated drafts in worker usage, never in the evaluator input.
        trace = s.read(OUT/mode/job[1]/"trajectory.json")
        executed = {r["executed_route"] for r in trace["routes"] if "executed_route" in r}
        unseen = [r["proposal"] for i,r in enumerate(trace["routes"],1) if "proposal" in r and i not in executed]
        return summarize(dict(sim,messages=sim["messages"]+unseen),dispatches,grading,mode)

    with patch.object(ref,"OUT",OUT), patch.object(v3,"attach",impl.attach), patch.object(s,"summarize",measure):
        return ref.play(job)


def protocol_and_jobs():
    config,jobs = prior.protocol_and_jobs()
    if config != s.read(prior.OUT/"protocol.json"):
        raise ValueError("V3.1 protocol changed")
    if not impl.WRITES <= {t.name for t in s.bundles("dual")[1]}:
        raise ValueError("Invalid tool catalog")
    config.update(version="3.2",pending_decision=asdict(impl.PENDING),writes=sorted(impl.WRITES))
    config["budget"]["draft_step_cost"] = 1
    for f in (Path(__file__),Path(impl.__file__)):
        config["sources"][f.resolve().relative_to(s.ROOT).as_posix()] = s.digest(f)
    paths = [prior.OUT/"protocol.json"] + [prior.OUT/"dual"/j[1]/n for j in jobs
                                         for n in ("result.json","trajectory.json")]
    for f in paths:
        config["references"][f.relative_to(s.ROOT).as_posix()] = s.digest(f)
    return json.loads(json.dumps(config)), jobs


if __name__=="__main__":
    raise SystemExit(prior.launch(OUT,protocol_and_jobs,play))
