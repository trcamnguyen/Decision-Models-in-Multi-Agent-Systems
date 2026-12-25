"""Continue unstarted M1 jobs. Isolate unavailable routers, preserve the shared meter."""
import multiprocessing
import msvcrt
import re
from concurrent.futures import ProcessPoolExecutor, wait, FIRST_COMPLETED
from pathlib import Path
import rq2_m1_v1 as v
from rq2_m1_v1 import base, batch, OUT, p, CAP


def initialize(gates):
    v.init(gates)
    # Record provider explanations for denied requests, never headers, prompts or responses.
    def status(response, *args, **kwargs):
        if response.status_code == 403:
            try:
                msg = response.json()["error"]["message"]
                print("Denied:", re.sub(r"sk-[^ ]+", "<hidden>", str(msg))[:200], flush=True)
            except Exception:
                print("HTTP 403", flush=True)
    base.billing.SESSION.hooks["response"].append(status)


def run():
    plan = batch.snapshot()
    assert plan == base.read(batch.SEAL) and CAP == .94 and p.FLOOR == .16
    base.OUT = base.billing.OUT = OUT
    assert base.read(v.MIGRATION) == v.record(plan)
    assert base.read(OUT/"protocol.json") == dict(plan, cap=CAP, seal=p.sha(batch.SEAL.read_bytes()))
    jobs = list(enumerate(plan["queue"], 1))
    queue = [(i,c) for i,c in jobs if not v.folder(i,c).exists()]
    info = base.usage()
    assert info["cap"] == CAP and not info["halt"] and not info["pending"]
    path = OUT/"availability.json"
    checkpoint = dict(sha=p.sha(Path(__file__).read_bytes()), parent=p.sha(v.MIGRATION.read_bytes()),
                      start=info, remaining=[i for i,_ in queue])
    if path.exists():
        raise RuntimeError("Already started")
    p.load_dotenv(batch.ROOT/".env")
    print("Balance",p.balance(),flush=True)
    base.save(path,checkpoint)
    blocked, ready = set(), {"nemotron", "deepseek"}
    mp = multiprocessing.get_context("spawn")
    with mp.Manager() as manager:
        gates = manager.Lock(), manager.Value("d",0.), manager.Lock()
        with ProcessPoolExecutor(max_workers=6, mp_context=mp, initializer=initialize, initargs=(gates,)) as pool:
            active = {}
            halt = False
            while True:
                while not halt and len(active) < 6:
                    info = base.usage()
                    if info["halt"] or info["committed"] + p.RESERVE > CAP:
                        break
                    job = next(((i,c) for i,c in queue if c["router"] not in blocked and
                                (c["router"] in ready or c["router"] not in active.values())), None)
                    if not job:
                        break
                    queue.remove(job)
                    active[pool.submit(base.episode, *job)] = job[1]["router"]
                if not active:
                    break
                for future in wait(active, return_when=FIRST_COMPLETED)[0]:
                    router = active.pop(future)
                    name, reason, fatal = future.result()
                    if fatal and "HTTP 403" in str(reason):
                        blocked.add(router)
                    elif fatal:
                        halt = True
                    elif not isinstance(reason, list):
                        ready.add(router)
                    print(name, reason, round(base.usage()["paid_usd"],6), flush=True)
                base.save(OUT/"available_status.json",dict(base.usage(), blocked=sorted(blocked),
                          waiting=len(queue), active=len(active)))
    done = sum((v.folder(i,c)/"locked.json").exists() for i,c in jobs)
    summary = dict(base.usage(), complete=done, blocked=sorted(blocked), unstarted=len(queue))
    base.save(OUT/"available_summary.json", summary)
    print(summary, flush=True)


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Enable assertions")
    with (OUT/"run.lock").open("a+b") as guard:
        guard.seek(0)
        msvcrt.locking(guard.fileno(),msvcrt.LK_NBLCK,1)
        run()
