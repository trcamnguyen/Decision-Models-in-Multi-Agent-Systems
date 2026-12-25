"""Check SR transfers without executing tools, reading secrets, or generating new answers."""
from pathlib import Path
from collections import Counter
import csv
import json

from audit_ts_sr_pilot import ROOT, OUT, read, sha
from routerlab.apibank import action_edit as edit


def rows(file):
    with file.open(encoding="utf-8-sig") as f:
        return list(csv.DictReader(f))


def archives(paper):
    for router in ("deepseek", "gemini"):
        root = ROOT / "runs/apibank/v2_remaining/etp" / ("M4_"+router)
        for p in root.glob("*/**/trace.json"):
            yield router,p.relative_to(root).parts[0],p,read(p.parent/"locked.json")["trace.json"]
    for v in rows(ROOT / "reports/apibank/jev_sr242/paired.csv"):
        if v["arm"]=="structured":
            p=ROOT/"runs/apibank/etp242_jev114_qwen_sr/traces/structured"/(v["episode"]+".json")
            yield "jev",v["episode"],p,v["sha"]
    for v in rows(paper/"reports/apibank/independent242/episodes.csv"):
        if v["row"]=="qwen_structured":
            p=paper/"runs/apibank/independent242_v1/episodes/qwen_structured"/(v["episode"]+".json")
            yield "nemotron",v["episode"],p,v["sha"]


def main(paper):
    assert __debug__
    ids = set()
    totals = {k: Counter() for k in ("jev","nemotron","deepseek","gemini")}
    for router, uid, path, expected in archives(paper):
        assert (router,uid) not in ids and sha(path)==expected,path
        ids.add((router,uid))
        t = read(path)
        count = totals[router]
        count["episodes"]+=1
        events = t["events"]
        for i,e in enumerate(events):
            if e["kind"]=="review":
                try:
                    if json.loads(e["raw"]).get("verdict")=="REVISE":
                        count["revise"]+=1
                except (ValueError,AttributeError):
                    count["invalid_review"]+=1
            if "sr_rendered" not in e:
                continue
            count["sr"]+=1
            s=e["state"]
            prev=s["drafts"][-1]
            assert prev["verdict"]=="REVISE" and prev["author"]==e["kind"]
            assert events[i-1]["kind"]=="review"
            assert json.loads(events[i-1]["raw"])["feedback"].strip()==prev["feedback"]
            assert s["action_names"]==edit.names(s, strict=False)
            assert events[i+1]["kind"]=="screen"
            assert edit.REPAIR in e["prompt"] and edit.STRUCTURED in e["prompt"]
            rendered=None
            if e["finish"]=="stop":
                try:
                    rendered=edit.render(*edit.decode(s,e["raw"],strict=False))
                except (ValueError,RecursionError):
                    pass
            assert rendered==e["sr_rendered"]
            draft=events[i+1]["state"]["drafts"][-1]
            assert draft["call"]==(rendered if rendered is not None else e["raw"]).strip()
            count["decoded" if rendered is not None else "invalid"]+=1
            if rendered is None:
                count["invalid_"+str(events[i+1]["choice"])]+=1
            if events[i+1]["state"].get("progress",{}).get("schema_valid") is False:
                count["schema_false"]+=1
            if draft["call"]==prev["call"]:
                count["unchanged_text"]+=1
    assert len(ids)==968 and len({u for m,u in ids})==242
    print(totals)
    (OUT/"api_transfer.json").write_text(json.dumps(totals,indent=2)+"\n",encoding="utf8")


if __name__=="__main__":
    import sys
    main(Path(sys.argv[1]) if len(sys.argv)>1 else ROOT.parents[1]/"paper-apibank/routerlab")
