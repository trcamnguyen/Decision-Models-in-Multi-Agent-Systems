"""Offline inspection of recorded API-Bank requests and ToolSandbox controls. No model calls."""
import csv
from collections import Counter, defaultdict
from hashlib import sha256
import json
from pathlib import Path

import control_toolsandbox as ts
import control_ts_skill as skill
from audit_sandbox_v2 import episode_hash
from run_bank_controls import UPSTREAM

ROOT=ts.ROOT
D=ts.bank.OUT
read=ts.bank.data.read


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def audit_api():
    report=D/"magentic_results"
    for name,expected in read(report/"hashes.json").items():
        assert digest(report/name)==expected
    with (report/"episodes.csv").open(encoding="utf-8-sig") as f:
        rows=list(csv.DictReader(f))
    assert len(rows)==242 and {x["task"] for x in rows}==set(read(ROOT/"manifests/apibank_etp_s42_242.json"))
    counts=Counter()
    for row in rows:
        folder=D/"test"/ts.MAG/row["task"]
        assert digest(folder/row["hash_source"])==row["sha"]
        record=read(folder/"attempt.json")["ledger"]
        assert record["context"]["task"]==row["task"]
        for a in record["attempts"]:
            if not a["used"]:
                continue
            if a["role"]=="expert":
                assert (a["actual"],a["provider"],a["tier"])==(ts.WORKER,"PrimeIntellect","flex")
            else:
                assert a["role"]=="orchestrator" and a["actual"]==ts.MODEL
            counts[a["role"]]+=1
    summary=read(report/"summary.json")
    assert sum(counts.values())==summary["calls"]
    assert sum(int(r["quality"]) for r in rows)==summary["passed"]
    return dict(tasks=len(rows),calls=dict(counts),passed=summary["passed"],status=summary["status"])


def volume():
    historical=read(ROOT/"reports/litemas_v2/sandbox_evidence.json")
    estimates={}
    for name in (ts.MAG,ts.SKILL):
        group=[x for x in historical if x["method"]==name]
        assert len(group)==73 and {x["uid"] for x in group}==ts.splits()["test"]
        files={x["path"] for x in group}
        assert len(files)==1
        path=ROOT/next(iter(files))
        def index(p):
            with p.open(encoding="utf-8-sig") as f:
                return {x["task_id"]:x for x in map(json.loads,f)}
        traces=index(path)
        evaluations=index(path.with_name("private_eval.jsonl"))
        usage=defaultdict(Counter)
        for item in group:
            uid=item["uid"]
            trace=traces[uid]
            assert episode_hash([trace,evaluations[uid]])==item["sha"]
            for role,v in trace["usage_by_component"].items():
                usage[role].update(v)
        # Same historical price assumptions as estimate_bank_controls.py.
        def cost(di,do,qi,qo,multiplier):
            def component(role,price_in,price_out):
                c=usage[role]
                return (price_in*c["input_tokens"]+price_out*c["output_tokens"])/1e6
            return multiplier*(component("orchestrator",di,do)+component("worker",qi,qo)+usage["user"]["cost_usd"])
        estimates[name]=dict(n=73,historical_volume=usage,
            test_only_usd_at_reference_rates=cost(.04,.08,.0425,.0625,1),
            stress_usd=cost(.06,.40,.05,.07,2))
    return estimates


def main():
    if not __debug__:
        raise RuntimeError("Assertions required")
    cfg=ts.check()
    assert cfg["skillorchestra"]["upstream_revision"]==UPSTREAM
    assert skill.policy.LAMBDA==cfg["skillorchestra"]["lambda_cost"]==.1
    assert cfg["models"]["user"]==ts.systems.native_config()["models"]["user"]
    recorded=ts.bank.data.read(D/"magentic_protocol.json")
    assert all(digest(ROOT/n)==v for n,v in recorded["files"].items())
    import skillorchestra
    assert Path(skillorchestra.__file__).resolve().parent.parent==cfg["skillorchestra"]["upstream"].resolve()
    names=["bank_controls","bank_skill_control","bank_skill_learning","run_bank_controls",
           "control_toolsandbox","control_ts_skill","control_ts_learning","check_control_parity"]
    files=[ROOT/"scripts"/(x+".py") for x in names]+[ROOT/"tests/test_control_parity.py",
        ROOT/"configs/litemas/toolsandbox.review1.release.json",ROOT/"configs/toolsandbox/native_systems.yaml"]
    result=dict(source=ts.RUN,api_magentic=audit_api(),controller=ts.MODEL,worker=ts.WORKER,
        upstream=UPSTREAM,auto_gen=ts.bank.CONFIG["auto_gen"],split={k:len(v) for k,v in ts.splits().items()},
        caps=ts.CAP,worker_tokens=ts.bank.CONFIG["worker_tokens"],budget=cfg["budget"],batch=7,
        test_sensitivity_only=volume(),files={p.relative_to(ROOT).as_posix():digest(p) for p in files})
    print(json.dumps(result,indent=2))


if __name__=="__main__":
    main()
