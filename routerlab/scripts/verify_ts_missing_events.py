"""Offline recovery. Only accept a recovered write when every request matches the pilot."""
from unittest.mock import patch
import ast
import os
import socket
import json
from openai.types.chat import ChatCompletion
from pilot_ts_sr_adapter import compatible
from replay_ts_sr_journal import replay, read, sha, SRC, OUT, MANIFEST, _prepare, systems
from routerlab.toolsandbox import workflow


def restore_time(folder):
    # Epoch in the recorded query from this same episode. Compare *every*
    # generated request with the SHA256 from the original pilot, including after the write.
    t = read(folder / "trace.json")
    calls = [c for c in t["framework"]["checks"] if c["choice"] == "PASS"]
    now = next(x["arguments"]["creation_timestamp_upperbound"]
               for c in calls for x in c["proposal"]["calls"] if x["name"] == "search_messages"
               and 1.7e9 < x["arguments"].get("creation_timestamp_upperbound",0) < 2e9)
    sources = []
    for p in SRC.glob("*/locked.json"):
        if p.parent == folder:
            continue
        path = p.parent / "trace.json"
        assert read(p)["trace.json"] == sha(path)
        ref = read(path)
        if ref["task_id"] != t["task_id"]:
            continue
        for step in ref["trajectory"]:
            for e in step.get("executor",{}).get("tool_calls",[]):
                if e["tool"]=="search_messages" and not e.get("error"):
                    sources.append(ast.literal_eval(e["result"]))
    assert len(sources)==2 and sources[0]==sources[1]
    original = workflow.guarded_tool_call

    def historical_clock(*args, **kwargs):
        event = original(*args, **kwargs)
        if event.get("error") or event.get("mutation"):
            return event
        if event["tool"] == "get_current_timestamp":
            event["result"] = str(now)
        if event["tool"] == "search_messages":
            # The wall clock in a fresh process can move all the records outside
            # the original upper bound. Recompute the filter with the original times.
            query = event["arguments"]
            if set(query)=={"creation_timestamp_lowerbound","creation_timestamp_upperbound"}:
                event["result"] = repr([row for row in sources[0]
                    if query["creation_timestamp_lowerbound"] <= row["creation_timestamp"] <= query["creation_timestamp_upperbound"]])
            else:
                assert set(query) == {"sender_phone_number"}
                event["result"] = repr([r for r in sources[0] if r["sender_phone_number"]==query["sender_phone_number"]])
        return event
    return historical_clock


def main():
    assert __debug__
    real = socket.socket.connect
    def guard(sock,address):
        if not isinstance(address,tuple) or address[0] not in ("127.0.0.1","::1"):
            raise AssertionError("Offline only")
        return real(sock,address)
    with patch.dict(os.environ,OPENROUTER_API_KEY="fixture"), patch.object(socket.socket,"connect",guard), \
            patch.object(ChatCompletion,"model_validate",classmethod(compatible)):
        scenarios, tasks = _prepare(systems.native_config(),MANIFEST,None,offline=True)
        specs = {x["task_id"]:x for x in tasks}
        results = []
        for name in ("29_deepseek","30_jev"):
            folder = SRC/name
            with patch.object(workflow,"guarded_tool_call",restore_time(folder)):
                row = replay(folder,scenarios,specs)
            print(name,row["identical_requests"],row["replies"],row["replay_metrics"],flush=True)
            row["exact"] = row["identical_requests"]==row["replies"]
            if not row["exact"]:
                assert not any(e["mutation"] for e in row["missing"])
                row["missing"] = []  # never import non-identical replay into ETP
            old = read(folder/"evaluation.json")["metrics"]
            assert all(abs(row["replay_metrics"][k]-old[k])<1e-8 for k in old if k!="solve_seconds")
            results.append(row)
        (OUT/"verified_replay.json").write_text(json.dumps(results,indent=2)+"\n",encoding="utf8")


if __name__=="__main__":
    main()
