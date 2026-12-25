"""Apply unchanged ETP 1.1 to locked evidence, with trace-bound review of uncertain cases."""
from pathlib import Path
import csv,json,hashlib
from ts_etp11 import assess,ref
ROOT=Path(__file__).resolve().parents[1]
RUN="ts_skill_paper_s42"
OLD=ROOT/"runs/litemas_v2_1/ts_controls_ds_v1"
OUT=OLD.parent/RUN
REPORT=ROOT/"reports/skill_paper_s42"
read=lambda p:json.loads(p.read_bytes())
sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()

def export(path,rows):
    with path.open("w",encoding="utf-8-sig",newline="") as f:
        w=csv.DictWriter(f,fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)

def grade(stage,partial=False):
    if not __debug__: raise RuntimeError("Enable assertions")
    assert stage in ("legacy","validation","test")
    base=OLD if stage=="legacy" else OUT
    split="test" if stage=="test" else "validation"
    ids=read(OLD/"protocol.json")["splits"][split]
    keys=["skill"] if split=="test" else list(read(base/"candidates/index.json")["names"])
    REPORT.mkdir(exist_ok=True,parents=True)
    reviews=REPORT/(stage+"_review.json")
    notes=read(reviews) if reviews.exists() else {}
    rows=[]
    flagged={}
    seen=set()
    for key in keys:
        for i,uid in enumerate(ids,1):
            folder=base/f"{key}_{i:03d}"
            if partial and not (folder/"locked.json").exists():continue
            files=read(folder/"locked.json")
            assert all(sha(folder/name)==v for name,v in files.items())
            h=files["trace.json"]
            assert h not in seen
            seen.add(h)
            t=read(folder/"trace.json")
            ev=read(folder/"evaluation.json")
            m=ev["metrics"]
            assert t["task_id"]==ev["task_id"]==uid
            assert t["control_context"]["split"]==split
            identity=read(folder/"identity.json")
            assert identity["book"]==("selected/book.json" if split=="test" else "candidates/"+key+".json")
            assert t["executor_steps"]<=12 and t["tool_calls"]<=16 and len(t["simulator_turns"])<=4
            assert all(sum("tool" in o for o in d["observations"])<=7 for d in t["trajectory"])
            v=assess(t,m)
            result,reason=v["automatic"],v["reason"]
            if v["review"]:
                result=None
                flagged[h]=dict(task=uid,group=v["group"],dialogue=t["dialogue"],tools=t["available_tools"],
                        events=t["tool_events"],reference=ref.GOLD[uid],minefield=m["minefield_similarity"])
            if h in notes:
                result,reason=notes[h]
                assert result in (0,1) and reason.strip()
            if v["route"] in ("minefield_fail","no_delivery_fail"):
                assert not result
            metrics=read(folder/"metrics.json")
            cost=sum(a["billed"] for a in read(folder/"attempt.json")["ledger"]["attempts"] if a["used"])
            rows.append(dict(episode=folder.name,arm=key,task=uid,sha=h,group=v["group"],termination=t["termination_reason"],
                review=v["review"],automatic=v["automatic"],candidate=result,reason=reason,official_etp=None,
                similarity=m["similarity"],tokens=metrics["tokens"],seconds=metrics["seconds"],usd=metrics["usd"],paid_usd=cost))
    assert notes.keys()<=seen
    if rows:
        export(REPORT/(stage+".csv"),rows)
        (REPORT/(stage+"_evidence.json")).write_text(json.dumps(flagged,sort_keys=True,ensure_ascii=False),encoding="utf-8")
    for key in keys:
        values=[x["candidate"] for x in rows if x["arm"]==key]
        print(stage,key,"N",len(values),"review pending",values.count(None),"pass so far",values.count(1),flush=True)
    return rows

if __name__=="__main__":
    import sys
    grade(sys.argv[1],partial="--partial" in sys.argv)
