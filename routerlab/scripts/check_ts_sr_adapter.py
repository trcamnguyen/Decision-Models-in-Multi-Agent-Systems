"""Offline only. Exercise the native workflow and replay pre-existing repairs separately."""
import csv
import hashlib
import json
import os
import socket
from collections import Counter
from unittest.mock import patch

from jsonschema import Draft202012Validator
from audit_sandbox_v2 import N, splits
from preflight_litemas_v2 import Fixture
from routerlab import ts_sr_adapter as adapter
from routerlab.litemas import frozen
from routerlab.litemas_v2 import ROOT, SPEC, systems, toolsandbox as v2
from routerlab.toolsandbox.native_cli import _prepare
from routerlab.toolsandbox.official import OfficialEnvironment

OLD = ROOT / "runs/litemas_v2/ts_option2_s42"
MANIFEST = N / "manifests/validation.json"


def locks():
    v1 = frozen.verify()
    source = json.loads((ROOT / "configs/litemas/v2.offline.lock.json").read_bytes())
    for file, expected in source["files"].items():
        assert hashlib.sha256((ROOT / file).read_bytes().replace(b"\r\n", b"\n")).hexdigest() == expected, file
    return dict(v1=len(v1["files"]), v2_pinned=len(source["files"]))


def replay(scenarios):
    counts = Counter()
    with (OLD / "reports/episodes.csv").open(encoding="utf-8-sig") as f:
        rows = [x for x in csv.DictReader(f) if x["arm"].startswith("M4_")]
    assert len({(x["arm"], x["task"]) for x in rows}) == len(rows) == 292
    for item in rows:
        folder = OLD / "episodes" / item["arm"] / item["task"]
        if (folder / "resumed/locked.json").is_file():
            folder /= "resumed"
        data = (folder / "trace.json").read_bytes()
        assert hashlib.sha256(data).hexdigest() == item["sha"]
        trace = json.loads(data)
        checks = trace["framework"]["checks"]
        for i, check in enumerate(checks):
            if "sr_raw" not in check:
                continue
            assert i and json.loads(checks[i-1]["review_raw"])["verdict"] == "REVISE"
            raw = check["sr_raw"]
            proposal = check["proposal"]
            tool = json.loads(raw).get("type") == "tool_calls"
            tools = []
            if tool:
                env = OfficialEnvironment(scenarios, trace["task_id"])
                env.operation_pool = env.operation_grounding = True
                tools = env.tool_schemas(proposal["author"])
                schema = adapter.output_format(tools, 7)["json_schema"]["schema"]
                Draft202012Validator.check_schema(schema)
                assert Draft202012Validator(schema).is_valid(json.loads(raw)) == (check["sr_error"] is None)
            # The historical trace omits the precise remaining budget. At cap 7 compare
            # against actual recorded outcomes, including full call arguments and order.
            def attempt(fn):
                try:
                    return fn(raw, tools, 7, i)
                except ValueError:
                    return None
            before, after = attempt(v2.decode), attempt(adapter.decode)
            assert bool(before) == (check["sr_error"] is None), (item["task"], i)
            if before:
                assert before == after
                assert before[:2] == (proposal["text"], proposal["calls"]), item["task"]
                counts["unchanged_batch" if tool else "unchanged_question"] += 1
            elif after:
                assert not tool and json.loads(after[0]) == json.loads(raw)
                counts["recovered_native"] += 1
                if i == len(checks)-1 and "InvalidRepair" in str(trace["trajectory"][-1]):
                    counts["recovered_at_previous_stop"] += 1
            else:
                counts["rejected_batch" if tool else "rejected_response"] += 1
            counts["repairs"] += 1
    assert counts["repairs"] == 184
    return dict(counts)


class NativeFixture(Fixture):
    def __init__(self, context):
        super().__init__(context)
        self.bodies = []

    def __call__(self, url, body, headers, timeout):
        self.bodies.append(body)
        response = super().__call__(url, body, headers, timeout)
        if body.get("response_format", {}).get("json_schema", {}).get("name") == "toolsandbox_sr":
            message = response["choices"][0]["message"]
            report = json.loads(message["content"])["content"]
            schema = body["response_format"]["json_schema"]["schema"]
            Draft202012Validator.check_schema(schema)
            Draft202012Validator(schema).validate(json.loads(report))
            message["content"] = report
        return response


def smoke(scenarios, specs):
    counts = Counter()
    for task in specs:
        for router in SPEC["routers"]:
            ctx = dict(task=task["task_id"], benchmark="toolsandbox", method="M4", router=router,
                       phase="offline", seed=42, run="sr-fixture", split="validation")
            old, new = Fixture(ctx), NativeFixture(ctx)
            bodies = []

            def original(url, body, headers, timeout):
                bodies.append(body)
                return old(url, body, headers, timeout)

            (base, _), _, _ = systems.unit(ctx, task, original, scenarios=scenarios)
            (public, private), ledger, responses = adapter.unit(ctx, task, new, scenarios=scenarios)
            assert new.reviews == old.reviews == 1
            assert len(ledger.attempts) == len(responses) == old.count == new.count
            assert public["termination_reason"] == base["termination_reason"]
            assert public["termination_reason"] not in ("executor_error", "invalid_router_output")
            assert "similarity" in private["metrics"] and "similarity" not in public
            assert public["executor_steps"] == base["executor_steps"] <= 12
            assert public["tool_calls"] == base["tool_calls"] <= 16
            assert public["framework"]["sr_adapter"] == adapter.VERSION
            assert public["framework"]["sr_requests"] == 1
            assert public["framework"]["checks"][-1]["sr_schema_match"]
            assert public["framework"]["checks"][-1]["sr_error"] is None
            assert sum(a != b for a, b in zip(bodies, new.bodies)) == 1
            for a, b in zip(bodies, new.bodies):
                assert a == b or (a == dict(b, response_format={"type": "json_object"})
                                  and b["response_format"]["json_schema"]["name"] == "toolsandbox_sr")
            counts[router] += 1
    return dict(counts)


def main():
    if not __debug__:
        raise RuntimeError("Assertions required")
    connect = socket.socket.connect

    def guard(sock, address):
        if not isinstance(address, tuple) or address[0] not in ("127.0.0.1", "::1"):
            raise AssertionError("Offline only")
        return connect(sock, address)

    with patch.dict(os.environ, OPENROUTER_API_KEY="fixture"), patch.object(socket.socket, "connect", guard):
        print("Locks", locks(), flush=True)
        scenarios, specs = _prepare(systems.native_config(), MANIFEST, None, offline=True)
        assert {s["task_id"] for s in specs} == splits()["validation"]
        print("Static replay", replay(scenarios), flush=True)
        print("Paired offline fixtures", smoke(scenarios, specs), flush=True)


if __name__ == "__main__":
    main()
