"""Replay every decision after a write in the reviewed cohort, no simulator action."""
import argparse
from pathlib import Path
from copy import deepcopy
from concurrent.futures import ThreadPoolExecutor

from probe_tau2_action_feedback import OUT as BASE, core, s
from routerlab import tau2_jev_visibility as visibility

OUT = BASE.parent/"jev-visibility-s42"


def states():
    for eid in s.read(BASE/"protocol.json")["selection"]:
        t = s.read(BASE/"dual"/eid/"trajectory.json")
        for i,r in enumerate(t["routes"],1):
            if "state" in r and visibility.after_write(r["state"]):
                yield eid, i, r


def probe(job):
    eid,i,r = job
    path = OUT/"probe"/f"{eid}-{i}.json"
    data = s.read(path) if path.exists() else {}
    for arm in ("before","after") if i%2 else ("after","before"):
        if arm in data:
            continue
        _,adapter=core.base.build_decision_adapter(core.d.ROUTER,contract=core.ROUTE)
        if arm=="after":
            adapter = visibility.RouteAdapter(adapter)
        data[arm] = core.decision(adapter,deepcopy(r["state"]))
        s.save(path,data)
    assert data["before"]["state"] == r["state"]
    assert "delivery" in data["after"]["state"]
    return dict(id=eid,route=i,original=r["choice"],before=data["before"]["choice"],
                after=data["after"]["choice"],usd=sum(x["usage"]["cost_usd"] for x in data.values()))


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--run",action="store_true")
    args=parser.parse_args()
    for f in (s.ROOT/".env",s.ROOT.parent/".env"):
        s.load_dotenv(f,override=False)
    items=list(states())
    assert len(items)==22
    print("post-write states",len(items),flush=True)
    if not args.run:
        return
    cfg = dict(source=s.digest(Path(visibility.__file__)), base=s.digest(BASE/"protocol.json"))
    lock = OUT/"probe_protocol.json"
    if lock.exists() and s.read(lock)!=cfg:
        raise ValueError("Protocol changed")
    s.save(lock,cfg)
    with ThreadPoolExecutor(max_workers=3) as pool:
        rows=list(pool.map(probe,items))
    print("usd",sum(r["usd"] for r in rows))
    for row in rows:
        if "STOP" in row.values():
            print(row)
    s.save(OUT/"probe_results.json",rows)


if __name__=="__main__":
    main()
