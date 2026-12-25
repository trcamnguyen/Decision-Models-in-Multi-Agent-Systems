"""Paired SkillOrchestra-DM on API-Bank Train-100. No native service calls or ETP."""
import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
from math import isfinite
import os
from pathlib import Path
from threading import Lock, Event, local
from time import monotonic, sleep
import requests

from run_apibank_skill import (OUT, ROOT, BOOK, dev, so, read, save, digest, episode,
                               handbook, load_dotenv, backend, FLOOR, Client, DecisionHTTPError)
import run_apibank_skill as runner

RUN = OUT / "dm-dev100-s42"
ROUTERS = ("jev", "nemotron")
TLS = local()
_write = save


def save(path, value):
    # A Windows reader can briefly prevent atomic replacement of the ledger.
    for attempt in range(50):
        try:
            return _write(path, value)
        except PermissionError:
            if attempt == 49:
                raise
            sleep(.05)


def transport(url, body, headers, timeout):
    if url not in (so.CHAT, so.DECIDE) or body["model"] not in (so.EXPERT, *(so.ROUTERS[k] for k in ROUTERS)):
        raise ValueError("Unexpected request")
    if not hasattr(TLS, "http"):
        TLS.http = requests.Session()
    response = TLS.http.post(url, json=body, headers=headers, timeout=timeout, allow_redirects=False)
    if response.status_code != 200:
        raise DecisionHTTPError(response.status_code, url, "Request failed")
    result = response.json()
    if "error" in result:
        raise DecisionHTTPError(int(result["error"].get("code") or 500), url, "API error")
    return result


class Batch:
    def __init__(self, limit):
        self.lock = Lock()
        self.limit = limit
        self.stop = Event()
        self.path = RUN/"meter.json"
        self.available = backend.balance()
        self.last = monotonic()
        self.state = read(self.path) if self.path.exists() else dict(
            initial=self.available, usd=0, requests=0, pending={})
        if self.state["pending"]:
            raise RuntimeError("Reconcile unsettled requests before resume")
        print("OpenRouter USD", self.available, "batch stop", limit)

    def persist(self):
        save(self.path, self.state)

    def reserve(self, key, model):
        with self.lock:
            if self.stop.is_set():
                raise RuntimeError("Batch paused")
            if monotonic()-self.last > 60:
                self.available = backend.balance()
                self.last = monotonic()
            reserve = .003*(1+len(self.state["pending"]))
            if self.state["usd"] + reserve > self.limit or self.available < FLOOR + reserve:
                self.stop.set()
                raise RuntimeError("Spending stop")
            self.state["pending"][TLS.slot] = key
            self.persist()

    def finish(self, usage):
        with self.lock:
            cost = usage.get("cost", usage.get("cost_usd"))
            if not isinstance(cost, (int,float)) or not isfinite(cost) or cost < 0:
                self.stop.set()
                raise RuntimeError("Unknown usage")
            self.state["usd"] += cost
            self.available -= cost
            self.state["requests"] += 1
            del self.state["pending"][TLS.slot]
            self.persist()


class PairedClient(Client):
    def request(self, kind, url, payload):
        path = self.folder/f"{len(self.events):03d}.json"
        key = episode.fingerprint([kind, url, payload])
        if path.exists():
            event = read(path)
            if event["key"] != key:
                raise RuntimeError("Prefix drift")
        else:
            start = monotonic()
            for attempt in range(6):
                self.ledger.reserve(key, payload["model"])
                try:
                    data = transport(url, payload, backend.headers(), 90)
                    break
                except DecisionHTTPError as exc:
                    with self.ledger.lock:
                        del self.ledger.state["pending"][TLS.slot]
                        self.ledger.state["http_errors"] = self.ledger.state.get("http_errors",0)+1
                        self.ledger.persist()
                    if exc.status not in (408,429,500,502,503,504) or attempt==5:
                        raise
                    sleep(min(30, 2**(attempt+1)))
            u = data["usage"]
            event = dict(key=key, kind=kind, model=data["model"], requested=payload["model"],
                         seconds=monotonic()-start, input=u.get("prompt_tokens", u.get("input_tokens")),
                         output=u.get("completion_tokens", u.get("output_tokens")),
                         usd=u.get("cost",u.get("cost_usd")), response=data, payload=payload)
            save(path, event)
            self.ledger.finish(u)
        self.events.append(event)
        return event["response"]


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--execute",action="store_true")
    cli.add_argument("--jobs",type=int,default=12)
    cli.add_argument("--stop-usd",type=float,default=.32)
    args=cli.parse_args()
    if not 1<=args.jobs<=16 or not 0<args.stop_usd<=1:
        cli.error("Invalid concurrency or stop")
    book = handbook()
    tasks, banks, fixtures = dev.load()
    ids = sorted(tasks, key=lambda uid: digest(("paired42"+uid).encode()))
    if set(ids)!=set(book["fit"]+book["validation"]) or len(ids)!=100:
        raise ValueError("Cohort drift")
    protocol = dict(ids=ids, routers={k:so.ROUTERS[k] for k in ROUTERS}, expert=so.EXPERT,
                    inputs=episode.fingerprint(tasks), handbook=digest(BOOK.read_bytes()),
                    source={p.name:digest(p.read_bytes()) for p in map(Path, (
                        so.__file__, episode.__file__, so.etp30.__file__, dev.__file__, runner.__file__))})
    meta=RUN/"protocol.json"
    if meta.exists() and read(meta)!=protocol:
        raise ValueError("Protocol drift")
    jobs = [(uid,r) for i,uid in enumerate(ids) for r in ROUTERS[::(-1 if i%2 else 1)]
            if not (RUN/r/(uid+".json")).exists()]
    print("Pending",len(jobs),"of 200")
    if not args.execute or not jobs:
        return
    for root in (ROOT,ROOT.parent):
        load_dotenv(root/".env")
    if not os.environ.get("OPENROUTER_API_KEY"):
        raise ValueError("Missing API key")
    save(meta,protocol)
    meter = Batch(args.stop_usd)

    def one(uid,router):
        if meter.stop.is_set():
            return
        TLS.slot = router+"/"+uid
        t = tasks[uid]
        env = dev.Replay(t,banks.get(str(t["level"]),{}),fixtures[uid])
        journal = RUN/"journal"/router/uid
        resumed = journal.exists()
        client = PairedClient(meter,journal)
        result = so.run(env,t["initial"],router,book["prompt"],client)
        if len(client.events)!=len(list(journal.glob("*.json"))):
            raise RuntimeError("Unused prefix")
        result.update(episode=uid,mode=router,split="dev100",handbook_sha256=book["prompt_sha256"],
                      etp=None,prefix_replayed=resumed,usd=sum(e["usd"] for e in client.events),
                      proxy=dev.summarize(result,fixtures[uid]))
        save(RUN/router/(uid+".json"), result)
        return True

    count = 200-len(jobs)
    errors = 0
    with ThreadPoolExecutor(max_workers=args.jobs) as pool:
        futures={pool.submit(one,*pair):pair for pair in jobs}
        for f in as_completed(futures):
            try:
                ok = f.result()
                if ok:
                    count+=1
                    if count%10==0:
                        print(count,"completed",round(meter.state["usd"],6))
            except Exception as exc:
                errors+=1
                print("Unscored",futures[f],type(exc).__name__,str(exc)[:110])
                if errors>=4 or isinstance(exc,requests.RequestException):
                    meter.stop.set()
    print("Completed",count,"logged USD",meter.state["usd"])
    if count!=200:
        raise SystemExit(2)


if __name__=="__main__":
    main()
