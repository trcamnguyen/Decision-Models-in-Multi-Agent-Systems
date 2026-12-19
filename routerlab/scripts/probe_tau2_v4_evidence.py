"""Exploratory review prompt on the same 55 stored drafts. Never an independent test."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch
import probe_tau2_v4 as p

PROMPT = """Audit one unexecuted tool call. Read the proposed arguments at the very end first.
Compare those exact arguments with the records, customer authorization and applicable policy.
Past attempts are not the current draft. A customer may authorize several separate actions in one answer.
Check the current call only. Do not reject it because a later action is still needed.
Use original tool results rather than prior assistant summaries. Compute totals from source values.
Cite up to three public event IDs. Write one short factual comparison (actual versus required) in finding
before deciding. ACCEPT with issue NONE if supported. REVISE only for a concrete discrepancy or an unmet
mandatory condition. UNCERTAIN if evidence is inconclusive. Do not suggest a next role."""
ORDER = ["evidence","finding","issue","verdict"]
SCHEMA = dict(p.SCHEMA,properties={k:p.SCHEMA["properties"][k] for k in ORDER},required=ORDER)


def process(item):
    key,state,_=item
    file=p.OUT/key/"evidence4B.json"
    if not file.exists():
        data=p.reviewer("4B",state)
        p.s.save(file,data)
    print(key,p.s.read(file)["review"]["verdict"],flush=True)


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--run",action="store_true")
    args=parser.parse_args()
    for path in (p.s.ROOT/".env",p.s.ROOT.parent/".env"):
        p.s.load_dotenv(path,override=False)
    jobs=list(p.replay.prepare())
    assert len(jobs)==55 and all(p.s.read(p.OUT/k/"pre.json")["state"]==st for k,st,_ in jobs)
    if args.run:
        lock=p.OUT/"evidence_protocol.json"
        protocol=dict(schema=SCHEMA,prompt=PROMPT,source=p.s.digest(Path(__file__)),original=p.s.digest(p.OUT/"protocol.json"))
        if lock.exists() and p.s.read(lock)!=protocol:
            raise RuntimeError("Protocol drift")
        p.s.save(lock,protocol)
        with patch.object(p,"PROMPT",PROMPT),patch.object(p,"SCHEMA",SCHEMA),ThreadPoolExecutor(max_workers=6) as pool:
            list(pool.map(process,jobs))
