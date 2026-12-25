"""Redacted view for independent readers. Does not touch frozen traces or decisions."""
import argparse
import csv
import json
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
REPORT=ROOT/"reports/toolsandbox_sr_v21/test_review1"
SOURCE=ROOT/"runs/litemas_v2_1/ts_review1_test_s42"


def redact(packet,trace):
    first=trace["trajectory"][0]["router_state"]
    tools=sorted({name for group in first["available_tools_by_role"].values() for name in group})
    return dict(sha=packet["sha"],task=packet["task"],group=packet["group"],
        request=first["user_dialogue"],available_tools=tools,gold=packet["gold"],minefield=packet["minefield"],
        delivered=[{k:d[k] for k in ("text","reply")} for d in packet["delivered"]],
        events=[{k:e.get(k) for k in ("event_id","tool","arguments","result","error","mutation","cached_from")}
                for e in packet["events"]])


def export(prefix):
    read=lambda p:json.loads(p.read_bytes())
    with (REPORT/(prefix+"episodes.csv")).open(encoding="utf-8-sig") as src:
        index={r["sha"]:r for r in csv.DictReader(src)}
    dest=REPORT/(prefix+"readers")
    dest.mkdir(exist_ok=True)
    rows=[]
    for packet in read(REPORT/(prefix+"blind.json")):
        row=index.pop(packet["sha"])
        trace=read(SOURCE/row["episode"]/"trace.json")
        rows.append(redact(packet,trace))
    assert not index
    (dest/"evidence.jsonl").write_text("".join(json.dumps(r,ensure_ascii=False)+"\n" for r in rows),encoding="utf-8")
    (dest/"template.csv").write_bytes((REPORT/(prefix+"template.csv")).read_bytes())
    print(len(rows),"packets")


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--partial",action="store_true")
    export("partial_" if parser.parse_args().partial else "")
