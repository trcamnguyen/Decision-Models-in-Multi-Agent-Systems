"""Exercise the combined adapter with outbound sockets disabled."""
import json
import os
import socket
from collections import Counter
from unittest.mock import patch
import check_ts_user_turn as tape
import pilot_ts_sr_adapter as pilot
from check_ts_sr_adapter import NativeFixture
from routerlab import ts_combined as combined, ts_sr_journal
from routerlab.litemas_v2 import ROOT, systems

OUT = ROOT / "reports/toolsandbox_sr_v21/combined"


def main(*, combined=combined, out=OUT, extra=None):
    if not __debug__:
        raise RuntimeError("Enable assertions")
    connect = socket.socket.connect

    def guard(sock, address):
        if not isinstance(address, tuple) or address[0] not in ("127.0.0.1", "::1"):
            raise AssertionError("Offline only")
        return connect(sock, address)

    with patch.dict(os.environ, OPENROUTER_API_KEY="fixture"), patch.object(socket.socket, "connect", guard), \
            patch.object(tape.ChatCompletion, "model_validate", classmethod(pilot.compatible)):
        locked = pilot.locks()
        print(locked, flush=True)
        assert combined.MANIFEST == pilot.MANIFEST
        scenarios, tasks = pilot._prepare(systems.native_config(), pilot.MANIFEST, None, offline=True)
        specs = {t["task_id"]:t for t in tasks}
        assert set(specs) == pilot.splits()["validation"]
        if extra:
            results = extra(specs, scenarios)
        counts = Counter()
        for job in pilot.queue():
            ctx = dict(job, phase="offline", run=combined.RUN)
            fixture = NativeFixture(ctx)
            (t,e), ledger, replies = combined.unit(ctx,specs[ctx["task"]],fixture,scenarios=scenarios)
            assert len(ledger.attempts) == len(replies) == fixture.count and not ledger.failed
            assert t["termination_reason"] not in ("executor_error","invalid_router_output","simulator_error")
            assert t["task_id"] == e["task_id"] == ctx["task"] and "similarity" in e["metrics"]
            assert t["executor_steps"] <= 12 and len(ts_sr_journal.events(t)) <= 16
            fw = t["framework"]
            assert fw["sr_adapter"] == combined.VERSION and fw["sr_requests"] == fixture.reviews == 1
            assert fw["checks"][-1]["sr_schema_match"] and not fw["checks"][-1]["sr_error"]
            schema, = [b["response_format"]["json_schema"]["schema"] for b in fixture.bodies
                       if b.get("response_format",{}).get("json_schema",{}).get("name")=="toolsandbox_sr"]
            assert len(schema.get("anyOf",[schema])) <= 2
            counts[ctx["router"]] += 1
            if sum(counts.values())%4 == 0:
                print(counts, flush=True)
        assert len(counts)==4 and set(counts.values())=={13}
        if not extra:
            with patch.object(tape, "turns", combined):
                results = dict(paired=tape.check(specs, scenarios))
        out.mkdir(parents=True, exist_ok=True)
        pilot.data.save(out/"offline.json", dict(version=combined.VERSION, locked=locked,
                              fixtures=counts, **results))
        print("Offline OK", flush=True)


if __name__ == "__main__":
    main()
