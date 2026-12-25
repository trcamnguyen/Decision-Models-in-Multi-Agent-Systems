"""Additional ToolSandbox M1 cells only. Reuse the sealed dialogue, ledger and evaluator."""
import argparse
import os
import socket
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import run_ts_review1 as base
from run_ts_review1 import p, f, ROOT

RUN = "ts_m1_rq2_s42"
OUT = ROOT/"runs/litemas_v2_1"/RUN
REPORT = ROOT/"reports/rq2_s42/m1"
SEAL = ROOT/"configs/litemas/ts_m1_rq2_s42.json"
CAP = .94
OLD_INIT = base.init
OLD_VERIFY = base.verify
ROUTERS = {"jev", "nemotron", "gemini", "deepseek"}


def jobs():
    ids = p.splits()["test"]
    queue = [dict(run=RUN, benchmark="toolsandbox", method=m, router=r, phase="main",
                  seed=42, split="test", task=u)
             for u, m, r in f.schedule("toolsandbox", ids) if m == "M1"]
    assert len(ids) == 73 and len(queue) == 292
    assert {(x["task"], x["router"]) for x in queue} == {(u, r) for u in ids for r in ROUTERS}
    return queue


def snapshot():
    # Verify the original snapshot before installing any per-process overrides.
    sealed = OLD_VERIFY()
    return dict(version=RUN, parent=p.sha(base.SEAL.read_bytes()), files=sealed["files"],
                runner=p.sha(Path(__file__).read_bytes()), queue=jobs(), workers=base.N,
                limit=CAP, floor=p.FLOOR, reserve=p.RESERVE)


def unit(ctx, task, send, *, scenarios, gates=None):
    if (ctx["run"] != RUN or ctx["method"] != "M1" or ctx["router"] not in ROUTERS
            or ctx["phase"] not in ("offline", "main") or ctx["seed"] != 42
            or ctx["benchmark"] != "toolsandbox" or ctx["split"] != "test"
            or ctx["task"] != task["task_id"]):
        raise ValueError("Unexpected M1 episode")
    result, ledger, replies = f.turns._with_turns(ctx, task, send, scenarios=scenarios,
                                                  gates=gates, runner=f._base)
    t = result[0]
    fw = t["framework"]
    assert t["dialogue_adapter"] == f.turns.VERSION
    t["dialogue_adapter"] = "ts-user-turn-1"  # Same public release tag as ts_frozen.unit.
    assert not fw["sr"] and not fw["reviews"] and not fw["checks"]
    assert all(d["stage"] == "next_action" for d in fw["decisions"])
    fw["reviewer_version"] = None
    f.journal.events(t)
    return result, ledger, replies


def initialize_worker(gates):
    base.OUT = OUT
    base.f = SimpleNamespace(systems=f.systems, TEST=f.TEST, unit=unit)
    OLD_INIT(gates)


def preflight(plan):
    from check_ts_review1 import Fixture, assess
    real = socket.socket.connect
    def guard(sock, address):
        if not isinstance(address, tuple) or address[0] not in ("127.0.0.1", "::1"):
            raise RuntimeError("External network disabled")
        return real(sock, address)
    with patch.dict(os.environ, OPENROUTER_API_KEY="fixture"), patch.object(socket.socket, "connect", guard), \
            patch.object(p.ChatCompletion, "model_validate", classmethod(p.compatible)):
        scenarios, specs = p._prepare(f.systems.native_config(), f.TEST, None, offline=True)
        tasks = {t["task_id"]: t for t in specs}
        assert set(tasks) == p.splits()["test"]
        for c in plan["queue"][:4]:
            ctx = dict(c, phase="offline")
            fixture = Fixture(ctx)
            (t, e), ledger, replies = unit(ctx, tasks[ctx["task"]], fixture, scenarios=scenarios)
            assert len(ledger.attempts) == len(replies) == fixture.count and not ledger.failed
            assert not fixture.reviews and t["framework"]["decisions"]
            assert t["termination_reason"] not in ("executor_error", "invalid_router_output", "simulator_error")
            assess(t, e["metrics"])
            print(ctx["router"], t["termination_reason"], fixture.count, flush=True)
        assert {c["router"] for c in plan["queue"][:4]} == ROUTERS


def main():
    if not __debug__:
        raise RuntimeError("Assertions required")
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=("freeze", "check", "live", "resume", "score", "balance"))
    args, rest = parser.parse_known_args()
    if args.action != "score" and rest:
        parser.error("Unknown options")
    plan = snapshot()
    if args.action == "freeze":
        preflight(plan)
        if SEAL.exists() or plan != snapshot():
            raise RuntimeError("Existing seal or source drift")
        base.save(SEAL, plan)
    assert plan == base.read(SEAL) and p.FLOOR == .16
    print("Verified", len(plan["queue"]), "M1 only", p.sha(SEAL.read_bytes()), flush=True)
    if args.action in ("freeze", "check"):
        return
    if args.action in ("live", "resume", "balance"):
        p.load_dotenv(ROOT/".env")
        available = p.balance()
        print("Available USD", available, flush=True)
        if args.action == "balance":
            return
        if available < p.FLOOR + p.RESERVE:
            raise RuntimeError("Insufficient balance")
    with patch.multiple(base, OUT=OUT, SEAL=SEAL, LIMIT=CAP, init=initialize_worker, verify=lambda: plan):
        if args.action == "score":
            import score_ts_review1 as score
            with patch.object(score, "REPORT", REPORT), patch.object(sys, "argv", [sys.argv[0], *rest]):
                score.main()
        else:
            base.run(plan, CAP, args.action == "resume")


if __name__ == "__main__":
    main()
