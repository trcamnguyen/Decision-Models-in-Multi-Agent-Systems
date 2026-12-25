"""Separate M4 validation entry point. No inference without an explicit new cap."""
import argparse
import json
from pathlib import Path

import validate_ts_combined as runner
from routerlab import ts_sr_aligned as adapter

OFFLINE = runner.ROOT/"reports/toolsandbox_sr_v21/aligned/offline.json"
OUT = runner.p.OUT.parent/adapter.RUN


def check_ready():
    report=json.loads(OFFLINE.read_bytes())
    if report["adapter_sha256"]!=runner.p.sha(Path(adapter.__file__).read_bytes()):
        raise ValueError("Recheck changed adapter offline")
    cases={"tool_to_report","report_to_tool","tool_to_question"}
    expected={(c,r) for c in cases for r in runner.SPEC["routers"]}
    if {(x["case"],x["router"]) for x in report["mixed"]}!=expected or len(report["mixed"])!=12:
        raise ValueError("Incomplete mixed branch checks")
    if {(x["router"],x["followup"]) for x in report["paired"]}!={
            (r,b) for r in runner.SPEC["routers"] for b in (False,True)}:
        raise ValueError("Incomplete simulator checks")
    if (report["version"]!=adapter.VERSION or report["locked"]!=runner.p.locks()
            or report["fixtures"]!=dict.fromkeys(runner.SPEC["routers"],13)):
        raise ValueError("Offline checks do not match this experiment")


# Windows spawn imports this entry point as __mp_main__. Bind the same configuration
# in each dedicated process without editing the old runner or its recorded hashes.
if __name__ in ("__main__","__mp_main__"):
    runner.adapter,runner.OUT,runner.OFFLINE=adapter,OUT,OFFLINE

if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--paid-cap-usd",type=float)
    args=parser.parse_args()
    check_ready()
    runner.run(args.paid_cap_usd)
