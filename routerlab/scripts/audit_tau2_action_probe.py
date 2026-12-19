"""Verify matched prompt probes and tabulate explicit, exploratory trace labels."""
import csv
from collections import Counter
from audit_tau2_action_feedback import OUT, read, audit

ARMS=("original","rethink","action","prerequisite")
LABELS=audit.ROOT/"docs/TAU2_JEV_ACTION_TRACE_LABELS_VI.csv"


def main():
    cfg=read(OUT/"probe_protocol.json")
    second=read(OUT/"prerequisite_protocol.json")
    for k in ("model","worker","traces"):
        assert cfg[k]==second[k]
    assert audit.digest(OUT/"reference/action_v1.py")==cfg["sources"]["tau2_jev_litemas.py"]
    assert audit.digest(audit.ROOT/"src/routerlab/tau2_jev_litemas.py")==second["sources"]["tau2_jev_litemas.py"]
    rows={r["key"]:r for r in read(OUT/"probe_results.json")}
    updates={r["key"]:r for r in read(OUT/"prerequisite_results.json")}
    with LABELS.open(encoding="utf-8-sig") as stream:
        labels={r["key"]:r for r in csv.DictReader(stream)}
    assert len(rows)==22 and rows.keys()==updates.keys()==labels.keys()==cfg["traces"].keys()
    for key,r in rows.items():
        r.update(updates[key])
        root = audit.OUT if r["source"]=="core" else OUT.parent/"jev-feedback-qwen35-2b-s42"
        path=root/"dual"/r["id"]/"trajectory.json"
        assert audit.digest(path)==cfg["traces"][key]
        old=read(path)["routes"][r["route"]-1]
        assert old["outcome"]=="returned"
        draft=old["screen"]["state"]["unexecuted_proposal"]["calls"]
        for arm in ARMS:
            m=read(OUT/"probe"/key/(arm+".json"))
            raw=m["raw_data"]
            assert raw["model"]==cfg["model"]
            assert raw["usage"]["total_tokens"]==r[arm+"_tokens"]
            assert raw["choices"][0]["finish_reason"]==r[arm+"_finish"]
            calls=[dict(name=c["name"],args=c["arguments"]) for c in m.get("tool_calls") or []]
            assert (calls==draft)==(r[arm]=="identical")
            if arm in labels[key]:
                assert labels[key][arm] in ("aligned","partial","miss")
                if labels[key][arm]=="aligned":
                    assert r[arm]!="identical" and r[arm+"_finish"]!="length"
    for source in ("core","prior"):
        group=[r for r in rows.values() if r["source"]==source]
        print(source,len(group),"states",len({r["id"] for r in group}),"tasks")
        for arm in ARMS:
            print(arm,dict(Counter(r[arm] for r in group)),
                  "truncated",sum(r[arm+"_finish"]=="length" for r in group),
                  "tokens",sum(r[arm+"_tokens"] for r in group))
        for arm in ("original","prerequisite"):
            print(arm,dict(Counter(labels[r["key"]][arm] for r in group)))


if __name__=="__main__":
    main()
