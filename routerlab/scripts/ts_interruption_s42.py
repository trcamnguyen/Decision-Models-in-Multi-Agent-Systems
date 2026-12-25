"""One-time checkpoint of interrupted jobs. Charge the guard the maximum,
and keep uncertain reservations separate from actual cost in the report."""
import msvcrt
import sqlite3
from contextlib import closing
from ts_complete_s42 import OUT, CAP, SEAL, base, p, protocol
from ts_recover_s42 import tape


def main():
    plan=protocol()
    assert plan==base.read(SEAL) and not (OUT/"summary.json").exists()
    base.OUT=base.billing.OUT=OUT
    checkpoint=OUT/"interruption"
    with (OUT/"run.lock").open("a+b") as guard,closing(base.billing.db()) as db:
        guard.seek(0)
        msvcrt.locking(guard.fileno(),msvcrt.LK_NBLCK,1)
        assert base.usage()["cap"]==CAP and base.usage()["pending"]==7
        held=db.execute("select id,folder,reserve from calls where status is null and cost is null order by id").fetchall()
        assert [r[0] for r in held]==[6070,6108,6109,6111,6114,6115,6116]
        assert all(r[2]==p.RESERVE for r in held)
        unfinished={}
        for i,c in enumerate(plan["queue"],1):
            d=base.folder(i,c)
            if not d.exists() or (d/"locked.json").exists() or (d/"pending.json").exists():
                continue
            assert c==base.read(d/"context.json") and c["method"]=="M3"
            unfinished[d.name]=len(tape(d))
        assert len(unfinished)==8 and all(r[1] in unfinished for r in held)
        checkpoint.mkdir()
        with closing(sqlite3.connect(checkpoint/"before.sqlite")) as backup:
            db.backup(backup)
        base.save(checkpoint/"checkpoint.json",dict(unfinished=unfinished,held=held,
                  status=base.read(OUT/"status.json"),db_sha=p.sha((checkpoint/"before.sqlite").read_bytes())))
        for name,n in unfinished.items():
            base.save(OUT/name/"pending.json",dict(errors=[["Interrupted","Missing final trace"]],ledger=None,saved=n))
        with db:
            # -1 means a reservation, never an observed provider response.
            assert db.execute("update calls set status=-1,cost=reserve where cost is null and status is null").rowcount==7
        print(unfinished,base.usage())


if __name__=="__main__":
    if not __debug__:
        raise RuntimeError("Enable assertions")
    main()
