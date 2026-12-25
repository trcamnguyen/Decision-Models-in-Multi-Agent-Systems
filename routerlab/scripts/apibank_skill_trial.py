"""Paired replay experiment. Reuse identical request prefixes, pay only for changed suffixes."""
import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
from math import isclose
from pathlib import Path
from unittest.mock import patch
from apibank_skill_compare import (OUT, ROOT, BOOK, dev, so, read, save, digest, episode,
                                  handbook, load_dotenv, TLS, PairedClient, ROUTERS, batch)
from routerlab.apibank import skill_recovery_v3 as policy
from verify_apibank_single_matched import verify

REPORT = ROOT/"reports/apibank_skillorchestra"
OLD = OUT/"recovery-dev100-s42"
RUN = OUT/"v3-dev100-s42"


class Missing(Exception):
    pass


class Branch:
    def __init__(self, prefix, meter, journal):
        self.prefix = prefix
        self.fresh = PairedClient(meter, journal)
        self.events = []
        self.reused = 0

    def request(self, kind, url, payload):
        n = len(self.events)
        if not self.fresh.events and n < len(self.prefix):
            e = self.prefix[n]
            if (e["key"] == episode.fingerprint([kind,url,payload])
                    and e["kind"] == kind and e["payload"] == payload):
                self.events.append(e)
                self.reused += 1
                return e["response"]
        if self.fresh.ledger is None and not (self.fresh.folder/f"{len(self.fresh.events):03d}.json").exists():
            raise Missing(kind)
        result = self.fresh.request(kind,url,payload)
        self.events.append(self.fresh.events[-1])
        return result


def trial(execute, jobs, limit, refine=False):
    from routerlab.apibank import skill_refinement
    folder = OUT/"v31-dev100-s42" if refine else RUN
    parent_dir = RUN if refine else OLD
    controller = skill_refinement if refine else policy
    print("Single verified",verify(),flush=True)
    book = handbook()
    tasks, banks, fixtures = dev.load()
    old = read(OLD/"protocol.json")
    locks = read(REPORT/"comparison100/locked.json")
    assert old["handbook"]==digest(BOOK.read_bytes()) and episode.fingerprint(tasks)==old["inputs"]
    assert set(old["ids"])==set(tasks) and len(tasks)==100 and episode.ACTION_LIMIT==10
    files = [Path(m.__file__) for m in (policy,policy.base,policy.shared,so,episode,dev,batch)]
    protocol = dict(parent=old, sources={p.name:digest(p.read_bytes()) for p in files},
                    router_models={r:so.ROUTERS[r] for r in ROUTERS}, worker=so.EXPERT,
                    book=book["prompt_sha256"], branch="exact request prefix")
    if refine:
        trial(False, jobs, limit)
        locks = {"recovery_"+r+"/"+i:digest((RUN/r/(i+".json")).read_bytes())
                 for r in ROUTERS for i in old["ids"]}
        protocol["parent"] = read(RUN/"protocol.json")
        protocol["prefix_hashes"] = locks
        module = Path(controller.__file__)
        protocol["sources"][module.name] = digest(module.read_bytes())
        limit = min(limit, .10-read(RUN/"meter.json")["usd"])
    meta = folder/"protocol.json"
    if meta.exists() and read(meta)!=protocol:
        raise ValueError("Protocol drift")
    meter = None
    if execute:
        for root in (ROOT, ROOT.parent):
            load_dotenv(root/".env")
        with patch.object(batch,"RUN",folder):
            meter = batch.Batch(limit)
        save(meta,protocol)

    def one(uid,r):
        TLS.slot = r+"/"+uid
        path = parent_dir/r/(uid+".json")
        if digest(path.read_bytes())!=locks["recovery_"+r+"/"+uid]:
            raise ValueError("Parent trace drift")
        parent = read(path)
        journal = folder/"journal"/r/uid
        out = folder/r/(uid+".json")
        client = Branch(parent["events"],None if out.exists() else meter,journal)
        t = tasks[uid]
        env = dev.Replay(t,banks.get(str(t["level"]),{}),fixtures[uid])
        try:
            row = controller.run(env,t["initial"],r,book["prompt"],client)
        except Missing as e:
            if execute or out.exists():
                raise ValueError("Missing saved request") from e
            return None
        new = client.fresh.events
        assert len(new)==len(list(journal.glob("*.json")))
        assert len(row["steps"])<=10 and row["generations"]<=30
        assert all(len(s["prediction"]["drafts"])<=6 for s in row["steps"])
        assert sum(e["kind"]!="router" for e in row["events"])==row["generations"]
        row.update(episode=uid,mode=r,split="dev100",etp=None,reused=client.reused,
                   usd=sum(e["usd"] for e in client.events),paid=sum(e["usd"] for e in new),
                   proxy=dev.summarize(row,fixtures[uid]))
        assert row["proxy"]["reference_covered"]==(len(env.done)==len(env.calls))
        if out.exists():
            saved = read(out)
            assert dict(row,seconds=saved["seconds"])==saved
        elif execute:
            save(out,row)
        return row

    pairs = [(i,r) for k,i in enumerate(old["ids"]) for r in ROUTERS[::(-1 if k%2 else 1)]]
    rows = []
    with ThreadPoolExecutor(max_workers=jobs) as pool:
        futures = {pool.submit(one,*pair):pair for pair in pairs}
        for f in as_completed(futures):
            try:
                result = f.result()
            except Exception:
                if meter:
                    meter.stop.set()
                for other in futures:
                    other.cancel()
                print("Stopped at",futures[f],flush=True)
                raise
            if result is not None:
                rows.append(result)
                if execute and len(rows)%20==0:
                    print(len(rows),"complete",round(meter.state["usd"],6),flush=True)
    print("Pending",200-len(rows),"complete",len(rows))
    if len(rows)==200:
        ledger = read(folder/"meter.json")
        assert not ledger["pending"] and isclose(ledger["usd"],sum(x["paid"] for x in rows))
        ids = [e["response"]["id"] for x in rows for e in x["events"]]
        assert len(set(ids))==len(ids)==ledger["requests"]+sum(x["reused"] for x in rows)
        print("Checked",len(ids),"events,",ledger["requests"],"new",ledger["usd"],"USD")
        for r in ROUTERS:
            group = [x for x in rows if x["mode"]==r]
            print(r,sum(x["proxy"]["reference_covered"] for x in group),
                  sum(bool(x["answer"]) for x in group),sum(x["usd"] for x in group))
    elif execute:
        raise RuntimeError("Incomplete trial")


if __name__=="__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--execute",action="store_true")
    parser.add_argument("--refine",action="store_true")
    parser.add_argument("--jobs",type=int,default=8)
    parser.add_argument("--stop-usd",type=float,default=.10)
    args = parser.parse_args()
    if not 1<=args.jobs<=12 or not 0<args.stop_usd<=.10:
        parser.error("Invalid concurrency or limit")
    trial(args.execute,args.jobs,args.stop_usd,args.refine)
