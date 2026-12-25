"""Offline transport experiment. Do not grade generated outcomes from fixtures."""
import json
import socket
import os
from types import SimpleNamespace
from unittest.mock import patch
from collections import Counter

from jsonschema import Draft202012Validator
import check_ts_sr_adapter as check
from audit_ts_sr_pilot import SRC, OUT, read, sha
from routerlab import ts_sr_flat as flat, ts_sr_adapter as sr


def compatibility():
    counts=Counter()
    schema=flat.flat_format(sr.output_format([],0))["json_schema"]["schema"]
    valid=Draft202012Validator(schema).is_valid
    for lock in SRC.glob("*/locked.json"):
        path=lock.parent/"trace.json"
        assert sha(path)==read(lock)["trace.json"]
        for c in read(path)["framework"]["checks"]:
            if "sr_raw" not in c:
                continue
            if c["sr_error"]:
                counts["not_recoverable"]+=1
                assert json.JSONDecoder().raw_decode(c["sr_raw"].split(":",1)[1].lstrip())[0]=="response"
            elif c["proposal"]["calls"]:
                counts["batch_unchanged"]+=1
            else:
                text=c["proposal"]["text"]
                assert valid(json.loads(text))
                assert json.loads(sr.decode(text,[],0,0)[0])==json.loads(text)
                counts["representable_native"]+=1
                counts["already_native" if valid(json.loads(c["sr_raw"])) else "would_need_different_generation"]+=1
    return dict(counts)


def main():
    assert __debug__
    report=compatibility()
    print(report,flush=True)
    connect=socket.socket.connect
    def guard(sock,address):
        if not isinstance(address,tuple) or address[0] not in ("127.0.0.1","::1"):
            raise AssertionError("Offline only")
        return connect(sock,address)
    with patch.dict(os.environ,OPENROUTER_API_KEY="fixture"),patch.object(socket.socket,"connect",guard):
        check.locks()
        scenarios, specs=check._prepare(check.systems.native_config(),check.MANIFEST,None,offline=True)
        assert {s["task_id"] for s in specs}==check.splits()["validation"]
        with patch.object(check,"adapter",SimpleNamespace(unit=flat.unit,VERSION="ts-sr-flat-offline")):
            report["paired_fixtures"]=check.smoke(scenarios,specs)
    print(report,flush=True)
    (OUT/"flat_offline.json").write_text(json.dumps(report,indent=2)+"\n",encoding="utf8")


if __name__=="__main__":
    main()
