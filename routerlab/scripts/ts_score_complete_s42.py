"""Feed the frozen scorer an empty in-memory journal only for verified zero-call STOPs."""
import sys
from contextlib import closing
from unittest.mock import patch
import score_ts_review1 as score
import ts_recover_s42 as collect


def journal_view(folder):
    ctx,t,files=locked(folder)
    if "responses.jsonl" not in files:
        assert ctx["method"]=="Random" and not (folder/"responses.jsonl").exists()
        attempt=collect.base.read(folder/"attempt.json")
        assert attempt["responses"]==[] and attempt["ledger"]["attempts"]==[]
        assert t["executor_steps"]==t["tool_calls"]==0 and t["trajectory"][0]["action"]=="STOP"
        with closing(collect.base.billing.db()) as db:
            assert db.execute("select count(*) from calls where folder=?",(folder.name,)).fetchone()==(0,)
        files=dict(files,**{"responses.jsonl":collect.p.sha(b"")})
        print("No request sent",folder.name)
    return ctx,t,files


locked=score.locked
if __name__=="__main__":
    if not __debug__ or len(sys.argv)!=1:
        raise RuntimeError("Offline scoring only")
    with patch.object(score,"locked",journal_view),patch.object(sys,"argv",[sys.argv[0],"score"]):
        collect.main()
    # Suppress replay wall times in the exported screening table as well.
    import csv
    from ts_blind_s42 import rows,write
    path=collect.REPORT/"partial_episodes.csv"
    data=rows(path)
    invalid={d.parent.name for d in (collect.OUT/"recovered").glob("*/recovery.json")
             if not collect.base.read(d)["latency_valid"]}
    for row in data:
        if row["episode"] in invalid:
            row["seconds"]=""
    write(path,data)
    summary=rows(collect.REPORT/"partial_summary.csv")
    for row in summary:
        n=sum(r["episode"] in invalid and r["method"]==row["method"] and r["router"]==row["router"] for r in data)
        if n:
            row.update(seconds="",seconds_n=int(row["seconds_n"])-n)
    write(collect.REPORT/"partial_summary.csv",summary)
