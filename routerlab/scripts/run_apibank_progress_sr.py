"""Portable Strict-447 and ETP-242 runner. Offline unless --run is explicit."""
import argparse
from contextlib import contextmanager, redirect_stdout
from copy import deepcopy
import io
import math
from pathlib import Path
import time
from unittest.mock import patch

from dotenv import load_dotenv

import run_apibank_nemotron as n
import run_apibank_public as public
from routerlab.apibank import backend, data, episode, etp30, progress, workflow
from routerlab.apibank import structured_regeneration as sr
from routerlab.apibank.native import native
from routerlab.config import DecisionModelConfig
from routerlab.decision_models import build_decision_adapter
from routerlab.litemas import frozen

ROOT = public.pilot.ROOT
ROUTERS = {
    "jev": (public.base.MODEL, "https://openrouter.ai/api/alpha/decisions", 32768, 45),
    "nemotron": (n.MODEL, n.ENDPOINT, 131072, 60),
}
QWEN = dict(only=["primeintellect/flex"], allow_fallbacks=False,
            max_price=dict(prompt=.05, completion=.07))
DEEPSEEK = dict(sort="price", max_price=dict(prompt=.06, completion=.40))


class Meter(n.Ledger):
    def reserve(self):
        with self.cond:
            if self.state["unknown"]:
                raise RuntimeError("Check unresolved charges")
            super().reserve()
            self.persist()


class Transport(n.Transport):
    """Preserve the provider policies and the append-only request journal."""
    @staticmethod
    def select():
        return n.MODEL

    def __call__(self, url, payload, headers, timeout):
        if url == n.CHAT:
            payload = dict(payload)
            if payload["model"] == backend.REVIEWER:
                payload["provider"] = DEEPSEEK
            else:
                assert payload["model"] == backend.EXPERT
                payload.update(provider=QWEN, service_tier="flex")
            if sr.edit.COMMON in payload["messages"][0]["content"]:
                payload["response_format"] = {"type": "json_object"}
            timeout = max(180, timeout)
        else:
            assert url == n.ENDPOINT and payload["model"] == n.MODEL
        return super().__call__(url, payload, headers, timeout)


class Client(n.Client):
    def __init__(self, transport, router, strict):
        self.events, self.transport = [], transport
        self.guard = lambda: None  # Transport reserves each attempt individually.
        model, url, limit, timeout = ROUTERS[router]
        cfg = DecisionModelConfig(name="jev", provider="openrouter", checkpoint=model,
                                  base_url=url, context_limit=limit, timeout_seconds=timeout)
        contracts = workflow if strict else episode
        self.adapters = {}
        for contract in (contracts.SCREEN, contracts.ROUTE):
            adapter = build_decision_adapter(cfg, contract=contract)[1]
            adapter.transport = transport
            self.adapters[contract.name] = adapter


@contextmanager
def inputs(strict, online):
    if strict:
        manifest, points = data.build(ROOT)
        if manifest != data.read(public.MANIFEST / "apibank_jev_s42.json"):
            raise ValueError("Strict manifest mismatch")
        with native(ROOT) as (catalog, judge):
            yield {p.key: sr.visible(p, catalog) for p in points}, {p.key:p for p in points}, judge
    else:
        batches = public.batches()
        def disabled(name, args):
            raise RuntimeError("External service disabled")
        options = {} if online else {"service": disabled}
        with public.cohort.environment(**options) as catalog:
            yield {k: episode.public(v, catalog) for k, v in batches.items()}, None, None


def execute(args, folder, tasks, strict):
    model, url, _, _ = ROUTERS[args.router]
    expert = backend.EXPERT if args.expert == "qwen" else backend.REVIEWER
    files = [Path(__file__), *[Path(m.__file__) for m in
             (sr, sr.edit, backend, episode, workflow, etp30, progress, n)]]
    spec = dict(model=model, expert=expert, reviewer=backend.REVIEWER, arm=args.arm,
                example=args.example, strict=strict, cap=args.max_usd, floor=n.FLOOR,
                providers=[QWEN, DEEPSEEK], online=args.online_tools,
                sources={f.name:data.digest(f.read_bytes()) for f in files})
    public.base.freeze(folder / "protocol.json", spec)
    if (folder / "meter.json").exists():
        prior = data.read(folder / "meter.json")
        if prior["inflight"] or prior["unknown"]:
            raise RuntimeError("Reconcile previous charges before resuming")
    load_dotenv(public.pilot.BASE / ".env")
    meter = None
    with patch.object(n, "MODEL", model), patch.object(n, "ENDPOINT", url), patch.object(
            backend, "EXPERT", expert):
        for key, task in tasks.items():
            path = folder / "traces" / (key + ".json")
            if path.exists():
                assert data.read(path)["input_hash"] == episode.fingerprint(task)
                continue
            if meter is None:
                meter = Meter(folder, args.max_usd)
            tr = Transport(folder, args.arm, key, Transport, meter)
            client = Client(tr, args.router, strict)
            started = time.monotonic()
            with patch.object(backend, "post_json", tr):
                if strict:
                    result = dict(prediction=sr.predict(task, client, args.arm, example=args.example))
                else:
                    result = sr.run_episode(deepcopy(task), int(key[1]), client, args.arm)
                    assert len(result["steps"]) <= episode.ACTION_LIMIT
                    assert not any(d["masked"] for d in result.get("decisions", []))
            limit = etp30.PER_ACTION if strict else etp30.MULTI_LIMIT
            assert 1 <= sum("raw" in e for e in client.events) <= limit
            assert not tr.records and len(client.events) == len(tr.entries)
            assert not meter.state["unknown"]
            data.save(path, dict(key=key, arm=args.arm, input_hash=episode.fingerprint(task), events=client.events,
                                 seconds=time.monotonic()-started, **result))
            print(key, round(meter.state["cost"], 6), flush=True)
    public.base.freeze(folder / ("locked-" + (args.key or "all") + ".json"),
                       {k:data.digest((folder / "traces" / (k + ".json")).read_bytes()) for k in tasks})


def score(folder, tasks, points, judge):
    locked = folder / ("locked-" + (next(iter(tasks)) if len(tasks) == 1 else "all") + ".json")
    hashes = data.read(locked if locked.exists() else folder / "locked-all.json")
    records = {}
    for key, task in tasks.items():
        path = folder / "traces" / (key + ".json")
        if data.digest(path.read_bytes()) != hashes[key]:
            raise ValueError("Trace changed after collection: " + key)
        trace = data.read(path)
        assert trace["input_hash"] == episode.fingerprint(task)
        with redirect_stdout(io.StringIO()):
            verdict = judge(points[key], trace["prediction"]["call"])
        records[key] = dict(correct=bool(verdict["correct"]), reason=verdict["reason"])
    correct = sum(r["correct"] for r in records.values())
    print("Strict", correct, len(records), 100 * correct / len(records))
    data.save(folder / ("scores-" + (next(iter(tasks)) if len(tasks)==1 else "all") + ".json"), records)


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--protocol", choices=["strict", "etp"], required=True)
    cli.add_argument("--router", choices=ROUTERS, required=True)
    cli.add_argument("--arm", choices=sr.ARMS, default="structured")
    cli.add_argument("--expert", choices=["qwen", "deepseek"], default="qwen")
    cli.add_argument("--example", action="store_true", help="Strict prompt ablation B6/B7 only")
    cli.add_argument("--key", help="One episode or prediction point")
    cli.add_argument("--online-tools", action="store_true")
    cli.add_argument("--max-usd", type=float)
    group = cli.add_mutually_exclusive_group()
    group.add_argument("--run", action="store_true")
    group.add_argument("--score", action="store_true", help="Offline Strict scoring")
    args = cli.parse_args()
    strict = args.protocol == "strict"
    if not __debug__:
        cli.error("Assertions required")
    if args.run and not (args.max_usd and math.isfinite(args.max_usd) and args.max_usd > 0):
        cli.error("Supply a finite positive --max-usd for this configuration")
    if not strict and (args.example or args.score):
        cli.error("ETP requires a separate outcome audit. Example prompt applies to Strict only.")
    if args.online_tools and (strict or not args.run):
        cli.error("Online tools are only used for ETP collection")
    frozen.verify()
    tag = "_".join([args.protocol, args.router, args.expert, args.arm])
    folder = ROOT / "thesis_sr" / (tag + ("_example" if args.example else ""))
    with inputs(strict, args.online_tools) as (tasks, points, judge):
        if args.key:
            if args.key not in tasks:
                cli.error("Unknown key")
            tasks = {args.key:tasks[args.key]}
        print(folder.name, len(tasks), "inputs")
        if args.score:
            score(folder, tasks, points, judge)
        if args.run:
            if not strict and not args.online_tools:
                manifest = data.read(public.cohort.MANIFEST)
                if any(manifest[k]["origin"] == "online" for k in tasks):
                    cli.error("Online episodes require explicit --online-tools")
            folder.mkdir(parents=True, exist_ok=True)
            lock = folder / "running.lock"
            lock.touch(exist_ok=False)
            try:
                execute(args, folder, tasks, strict)
            finally:
                lock.unlink()


if __name__ == "__main__":
    main()
