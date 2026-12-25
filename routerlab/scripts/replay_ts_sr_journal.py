"""Replay recorded validation replies offline. No new inferences or changes to pilot artifacts."""
import hashlib
import json
import os
import socket
from unittest.mock import patch
from openai.types.chat import ChatCompletion

from audit_ts_sr_pilot import SRC, OUT, MANIFEST, read, lines, sha
from pilot_ts_sr_adapter import compatible
from routerlab import ts_sr_journal
from routerlab.litemas_v2 import systems
from routerlab.toolsandbox.native_cli import _prepare


def replay(folder, scenarios, specs):
    hashes = read(folder / "locked.json")
    assert all(sha(folder/k) == h for k,h in hashes.items())
    ctx = read(folder / "context.json")
    t = read(folder / "trace.json")
    wire = lines(folder / "responses.jsonl")
    used = [a for a in read(folder / "attempt.json")["ledger"]["attempts"] if a["used"]]
    assert len(wire) == len(used)
    matches, sr_inputs = [], []
    def sender(url, body, headers, timeout):
        i = len(matches)
        assert used[i]["requested"] == body["model"]
        m = hashlib.sha256(json.dumps([url, body], sort_keys=True, ensure_ascii=False).encode()).hexdigest()
        matches.append(m == wire[i]["request"])
        if body.get("response_format", {}).get("json_schema", {}).get("name") == "toolsandbox_sr":
            messages = body["messages"]
            assert "Private review of an unexecuted draft." in messages[-2]["content"]
            prompt = messages[-2]["content"].split("tool observation. ", 1)[1]
            feedback = json.loads(prompt)
            info = json.loads(messages[-1]["content"][len(ts_sr_journal.ts_sr_adapter.v2.REPAIR):])
            sr_inputs.append((feedback, info["max_calls"], len(info["visible_tools"])))
        return wire[i]["reply"]

    (new, ev), ledger, _ = ts_sr_journal.unit(
        dict(ctx, phase="offline"), specs[ctx["task"]], sender, scenarios=scenarios)
    assert len(matches) == len(wire), (folder.name, len(matches),len(wire),new["trajectory"][-1].get("executor_error"))
    assert [a["role"] for a in used] == [a["role"] for a in ledger.attempts]
    assert new["termination_reason"] == t["termination_reason"]
    assert new["framework"]["checks"] == t["framework"]["checks"]
    inputs = iter(sr_inputs)
    for i,c in enumerate(t["framework"]["checks"]):
        if "sr_raw" not in c:
            continue
        prev = t["framework"]["checks"][i-1]
        f, limit, n = next(inputs)
        assert f["feedback"] == json.loads(prev["review_raw"])["feedback"].strip()
        assert f["proposal"] == prev["proposal"]
        assert 0 <= limit <= 7 and (n or not limit)
    assert next(inputs, None) is None
    events = ts_sr_journal.events(new)
    return dict(episode=folder.name, source=hashes["trace.json"], replies=len(matches),
                identical_requests=sum(matches), sr_inputs=len(sr_inputs),
                total=len(events), replay_metrics=ev["metrics"],
                missing=[{k:e.get(k) for k in ("event_id","tool","arguments","mutation","error","cached_from")}
                         for e in new["framework"]["event_journal"]["missing_events"]])


def main():
    if not __debug__:
        raise RuntimeError("Assertions required")
    original = socket.socket.connect
    def guard(sock, address):
        if not isinstance(address,tuple) or address[0] not in ("127.0.0.1","::1"):
            raise AssertionError("Offline only")
        return original(sock,address)
    with patch.dict(os.environ, OPENROUTER_API_KEY="fixture"), patch.object(socket.socket,"connect",guard), \
            patch.object(ChatCompletion, "model_validate", classmethod(compatible)):
        scenarios, tasks = _prepare(systems.native_config(), MANIFEST, None, offline=True)
        specs = {x["task_id"]:x for x in tasks}
        results = []
        folders = sorted([p.parent for p in SRC.glob("*/locked.json")],
                         key=lambda f:(f.name[:2] not in ("29","30"),f.name))
        assert len(folders) == 52
        for f in folders:
            row = replay(f,scenarios,specs)
            print(f.name,row["identical_requests"],row["replies"],len(row["missing"]),flush=True)
            results.append(row)
        (OUT/"journal_replay.json").write_text(json.dumps(results,indent=2)+"\n",encoding="utf8")


if __name__ == "__main__":
    main()
