"""Offline by default. Opt-in collection only. Use the API-Bank venv."""
import argparse
from contextlib import contextmanager
from math import isfinite
import os
from pathlib import Path
import re
from time import monotonic, sleep

from dotenv import load_dotenv

import apibank_etp242 as bench
from fit_apibank_skill import ROOT, BOOK, BASE, dev, so, split, read, save, digest
from routerlab.apibank import backend, episode
from routerlab.decision_models import DecisionHTTPError, post_json

OUT = BASE/"skillorchestra"
FLOOR = 0.16


def handbook():
    data = read(BOOK)
    if digest(data["prompt"].encode()) != data["prompt_sha256"] or not data["prompt"].strip():
        raise ValueError("Changed prompt")
    if (data["fit"], data["validation"]) != split(dev.load()[0]):
        raise ValueError("Split drift")
    return data


@contextmanager
def inputs(part):
    if part == "validation":
        tasks, banks, fixtures = dev.load()
        ids = split(tasks)[1]
        def make(uid):
            t = tasks[uid]
            return dev.Replay(t, banks.get(str(t["level"]), {}), fixtures[uid])
        yield {k: tasks[k]["initial"] for k in ids}, make, fixtures
    elif part == "test":
        batch = bench.cohort()
        with bench.environment() as catalog:
            tasks = {k: episode.public(ps, catalog) for k, ps in sorted(batch.items())}
            if {k:episode.fingerprint(v) for k,v in tasks.items()} != read(BASE/"etp_s42_single30_242/inputs.json"):
                raise ValueError("Unexpected ETP-242 public inputs")
            yield tasks, lambda k: episode.Environment(batch[k][0].level, tasks[k]), None
    else:
        raise ValueError(part)


class Ledger:
    """Serial dispatch. Pause on unknown usage. This is a soft stop, not a provider cap."""
    def __init__(self, path, limit):
        self.path, self.limit = path, limit
        self.state = read(path) if path.exists() else dict(usd=0, requests=0, pending=None)
        if self.state["pending"]:
            raise RuntimeError("Unsettled request. Reconcile ledger before resuming.")
        self.updated = None

    def reserve(self, key, model):
        if self.updated is None or monotonic()-self.updated > 30:
            self.available, self.updated = backend.balance(), monotonic()
        margin = .04 if model == so.GEMINI else .005
        if self.state["usd"] + margin > self.limit or self.available < FLOOR + margin:
            raise RuntimeError("Batch or account reserve reached")
        self.state["pending"] = key
        save(self.path, self.state)

    def finish(self, usage):
        cost = usage.get("cost", usage.get("cost_usd"))
        if not isinstance(cost, (float, int)) or not isfinite(cost) or cost < 0:
            raise RuntimeError("Unknown usage")
        self.available -= cost
        self.state["usd"] += cost
        self.state["requests"] += 1
        self.state["pending"] = None
        save(self.path, self.state)


class Client:
    def __init__(self, ledger, folder):
        self.ledger, self.folder = ledger, folder
        self.events = []

    def request(self, kind, url, payload):
        path = self.folder/f"{len(self.events):03d}.json"
        key = episode.fingerprint([kind, url, payload])
        if path.exists():
            event = read(path)
            if key != event["key"]:
                raise RuntimeError("Saved prefix differs from live state")
        else:
            start = monotonic()
            for attempt in range(4):
                self.ledger.reserve(key, payload["model"])
                try:
                    response = post_json(url, payload, backend.headers(), 90)
                    break
                except DecisionHTTPError as exc:
                    if exc.status in (400, 401, 402, 403, 404, 429):
                        self.ledger.state["pending"] = None
                        save(self.ledger.path, self.ledger.state)
                    if exc.status != 429 or attempt == 3:
                        raise
                    sleep(5 * 2**attempt)
            usage = response.get("usage") or {}
            event = dict(key=key, kind=kind, model=response.get("model"), requested=payload["model"],
                         seconds=monotonic()-start, input=usage.get("prompt_tokens", usage.get("input_tokens")),
                         output=usage.get("completion_tokens", usage.get("output_tokens")),
                         usd=usage.get("cost",usage.get("cost_usd")), response=response, payload=payload)
            save(path, event)
            self.ledger.finish(usage)
        self.events.append(event)
        return event["response"]


def collect(args, tasks, make, fixtures, book):
    folder = OUT/args.run_id
    metadata = dict(split=args.split, routers=args.routers, ids=list(tasks), expert=so.EXPERT,
                    handbook=digest(BOOK.read_bytes()), inputs=episode.fingerprint(tasks),
                    files={p.name:digest(p.read_bytes()) for p in map(Path, (
                        __file__, so.__file__, bench.__file__, bench.prior.__file__, dev.__file__,
                        episode.__file__, so.etp30.__file__))})
    config = folder/"protocol.json"
    if config.exists():
        if metadata != read(config):
            raise ValueError("Protocol drift")
    else:
        save(config, metadata)
    for root in (ROOT,ROOT.parent):
        load_dotenv(root/".env")
    if not os.environ.get("OPENROUTER_API_KEY"):
        raise ValueError("Missing OpenRouter key")
    meter = Ledger(folder/"ledger.json", args.stop_usd)
    for i, (uid, initial) in enumerate(tasks.items()):
        offset = i % len(args.routers)
        for router in args.routers[offset:]+args.routers[:offset]:
            path = folder/router/(uid+".json")
            if path.exists():
                prev = read(path)
                if prev["initial"] != initial or prev["mode"] != router or prev["episode"] != uid:
                    raise ValueError("Trace mismatch")
                continue
            journal = folder/"journal"/router/uid
            replayed = journal.exists()
            client = Client(meter, journal)
            result = so.run(make(uid), initial, router, book["prompt"], client)
            if len(list(journal.glob("*.json"))) != len(client.events):
                raise ValueError("Unused response prefix")
            result.update(episode=uid, mode=router, split=args.split, handbook_sha256=book["prompt_sha256"],
                          etp=None, prefix_replayed=replayed, usd=sum(e["usd"] for e in client.events))
            if fixtures is not None:
                result["proxy"] = dev.summarize(result, fixtures[uid])
            save(path, result)
            print(uid, router, result["stop"], round(meter.state["usd"], 6), flush=True)
    summary = {}
    for router in args.routers:
        rows = [read(folder/router/(uid+".json")) for uid in tasks]
        summary[router] = dict(tasks=len(rows), generations=sum(t["generations"] for t in rows),
                               usd=sum(t["usd"] for t in rows), etp=None,
                               router_usd=sum(e["usd"] for t in rows for e in t["events"] if e["kind"]=="router"),
                               resumed=sum(t["prefix_replayed"] for t in rows))
        if fixtures is not None:
            summary[router]["reference_covered"] = sum(t["proxy"]["reference_covered"] for t in rows)
    save(folder/"summary.json", summary)


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--split", choices=("validation", "test"), default="validation")
    cli.add_argument("--routers", nargs="+", choices=so.ROUTERS, default=list(so.ROUTERS))
    cli.add_argument("--execute", action="store_true")
    cli.add_argument("--run-id")
    cli.add_argument("--stop-usd", type=float)
    args = cli.parse_args()
    if not __debug__ or len(set(args.routers)) != len(args.routers):
        cli.error("Use assertions and unique routers")
    if args.execute and not (re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]*", args.run_id or "")
                             and args.stop_usd and isfinite(args.stop_usd) and args.stop_usd > 0):
        cli.error("Paid runs need a safe --run-id and positive --stop-usd")
    book = handbook()
    with inputs(args.split) as (tasks, make, fixtures):
        for task in tasks.values():
            contract = so.contract(dict(task, actions_remaining=episode.ACTION_LIMIT), so.etp30.PER_ACTION)
            if not task["user"] or not task["tools"] or not contract.options:
                raise ValueError("Missing public input")
        print(args.split, len(tasks), args.routers, "episodes", len(tasks)*len(args.routers))
        if args.execute:
            collect(args, tasks, make, fixtures, book)


if __name__ == "__main__":
    main()
