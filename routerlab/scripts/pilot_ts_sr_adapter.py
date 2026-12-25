"""Validation-only pilot. No outbound call or credential access without --paid-cap-usd."""
import argparse
from collections import Counter
from dataclasses import asdict
import hashlib
import json
import math
import os
from pathlib import Path
import threading
import time
from types import SimpleNamespace
from unittest.mock import patch

from dotenv import load_dotenv
from openai.types.chat import ChatCompletion
from pydantic import ValidationError
import requests

from audit_sandbox_v2 import splits
from check_ts_sr_adapter import MANIFEST, locks
from routerlab import ts_sr_adapter as adapter
from routerlab.apibank import data
from routerlab.apibank.backend import balance, headers
from routerlab.litemas_v2 import ROOT, SPEC, systems
from routerlab.litemas_v2.transport import Temporary
from routerlab.toolsandbox.native_cli import _prepare

OUT = ROOT / "runs/litemas_v2_1/ts_m4_validation_s42"
RESERVE = 0.025
FLOOR = 0.16
SDK_VALIDATE = ChatCompletion.model_validate


def sha(payload):
    return hashlib.sha256(payload).hexdigest()


def compatible(cls, obj, *args, **kwargs):
    # Same SDK compatibility as the previous TS runner. Preserve raw billing metadata.
    try:
        return SDK_VALIDATE(obj, *args, **kwargs)
    except ValidationError as exc:
        if not isinstance(obj, dict) or "service_tier" not in obj or not all(
                e["loc"] == ("service_tier",) and e["type"] == "literal_error" for e in exc.errors()):
            raise
        return SDK_VALIDATE({k: v for k, v in obj.items() if k != "service_tier"}, *args, **kwargs)


def queue():
    routers = list(SPEC["routers"])
    for i, uid in enumerate(sorted(splits()["validation"])):
        k = i % len(routers)
        for router in routers[k:] + routers[:k]:
            yield dict(task=uid, router=router, run=OUT.name, benchmark="toolsandbox", method="M4",
                       phase="pilot", split="validation13", seed=42)


class Meter:
    """Single writer, single run, reserve before POST. Never retry an unknown charge."""
    def __init__(self, cap, folder):
        if not 0 < cap <= 0.50:
            raise ValueError("Expected a positive pilot cap up to USD 0.50")
        self.cap, self.paid, self.available, self.last = cap, 0., 0., None
        self.path = folder / "billing.jsonl"
        self.path.touch(exist_ok=False)
        self.session = requests.Session()

    def log(self, record):
        with self.path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(record) + "\n")
            f.flush()
            os.fsync(f.fileno())

    def sender(self, folder, ctx):
        def send(url, body, auth, timeout):
            model = body["model"]
            allowed = [(SPEC["routers"]["deepseek"][1], SPEC[k]) for k in ("expert", "reviewer")]
            router, endpoint = SPEC["routers"][ctx["router"]][:2]
            if (url, model) not in allowed + [(endpoint, router)]:
                raise RuntimeError("Unexpected endpoint or checkpoint")
            start = time.monotonic()
            if self.last is None or start - self.last > 60:
                self.available, self.last = balance(), start
            if (not math.isfinite(self.available) or self.available < FLOOR + RESERVE
                    or self.paid + RESERVE > self.cap):
                raise RuntimeError("Pilot budget guard")
            key = sha(json.dumps([url, body], sort_keys=True, ensure_ascii=False).encode())
            remaining = timeout - (time.monotonic() - start)
            if remaining <= 0:
                raise RuntimeError("Deadline before POST")
            self.log(dict(request=key, folder=folder.name, model=model, reserve=RESERVE))
            response = self.session.post(url, json=body, headers=headers(), timeout=remaining,
                                         allow_redirects=False)
            code = response.status_code
            raw = response.json()
            if raw.get("error"):
                code = int(raw["error"].get("code", 500))
            usage = raw.get("usage") or {}
            cost = usage.get("cost", usage.get("cost_usd"))
            if code in (400, 401, 402, 403, 404, 405, 422, 429) and cost is None:
                cost = 0.
            if type(cost) not in (float, int) or not math.isfinite(cost) or not 0 <= cost <= RESERVE:
                raise RuntimeError("Unverified charge. Reconcile before continuing.")
            self.paid += cost
            self.available -= cost
            self.log(dict(request=key, status=code, cost=cost, paid=self.paid, rid=raw.get("id")))
            if code != 200:
                error = Temporary if code in (408, 425, 429, 500, 502, 503, 504) else RuntimeError
                raise error(f"HTTP {code} on {model}")
            with (folder / "responses.jsonl").open("a", encoding="utf-8") as f:
                f.write(json.dumps(dict(request=key, reply=raw)) + "\n")
            return raw
        return send


def run(cap):
    if not __debug__:
        raise RuntimeError("Assertions required")
    jobs = list(queue())
    assert len(jobs) == len({(x["router"], x["task"]) for x in jobs}) == 52
    files = [Path(__file__), Path(adapter.__file__), MANIFEST, ROOT / "configs/litemas/v2.offline.lock.json"]
    meta = dict(version=adapter.VERSION, cap=cap, reserve=FLOOR, locked=locks(), queue=jobs,
                files={p.name: sha(p.read_bytes()) for p in files})
    print(adapter.VERSION, "validation", Counter(c["router"] for c in jobs), flush=True)
    if cap is None:
        print("Plan only. No inference.")
        return
    if not 0 < cap <= .50:
        raise ValueError("Invalid pilot cap")
    load_dotenv(ROOT / ".env")
    scenarios, tasks = _prepare(systems.native_config(), MANIFEST, None, offline=False)
    specs = {x["task_id"]: x for x in tasks}
    assert set(specs) == splits()["validation"]
    OUT.mkdir(exist_ok=False, parents=True)
    data.save(OUT / "protocol.json", meta)
    meter = Meter(cap, OUT)
    gates = threading.Lock(), SimpleNamespace(value=0.), threading.Lock()
    counters = Counter()
    for i, ctx in enumerate(jobs, 1):
        folder = OUT / f"{i:02d}_{ctx['router']}"
        folder.mkdir()
        data.save(folder / "context.json", ctx)
        try:
            with patch.object(ChatCompletion, "model_validate", classmethod(compatible)):
                (trace, evaluation), ledger, replies = adapter.unit(
                    ctx, specs[ctx["task"]], meter.sender(folder, ctx), scenarios=scenarios, gates=gates)
        except Exception as exc:
            if hasattr(exc, "ledger"):
                data.save(folder / "pending.json", dict(ledger=asdict(exc.ledger), responses=exc.responses))
            raise
        data.save(folder / "trace.json", trace)
        data.save(folder / "evaluation.json", evaluation)
        data.save(folder / "attempt.json", dict(ledger=asdict(ledger), responses=replies))
        data.save(folder / "locked.json", {p.name: sha(p.read_bytes()) for p in folder.glob("*.json*")})
        assert not ledger.failed and trace["executor_steps"] <= 12 and trace["tool_calls"] <= 16
        assert trace["task_id"] == ctx["task"] == evaluation["task_id"]
        fw = trace["framework"]
        sr = [c for c in fw["checks"] if "sr_raw" in c]
        assert len(sr) == fw["sr_requests"]
        counters.update(episodes=1, sr=len(sr), rejected=sum(bool(c["sr_error"]) for c in sr),
                        outside_schema=sum(not c["sr_schema_match"] for c in sr))
        print(i, ctx["router"], trace["termination_reason"], dict(counters), round(meter.paid, 6), flush=True)
    data.save(OUT / "summary.json", dict(counters, paid_usd=meter.paid))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--paid-cap-usd", type=float)
    run(parser.parse_args().paid_cap_usd)
