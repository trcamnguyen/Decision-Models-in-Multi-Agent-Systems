"""Documented OpenRouter Decisions v1 URL migration for the two alpha routes only."""
from contextlib import closing
from pathlib import Path
from unittest.mock import patch
import argparse
import sys
import rq2_m1 as batch
from rq2_m1 import base, p, OUT, CAP, SEAL

MIGRATION = OUT/"migration.json"
ORIGINAL = base.folder
EMPTY = {1, 3, 5, 7}
ALPHA = "https://openrouter.ai/api/alpha/decisions"
V1 = "https://openrouter.ai/api/v1/decisions"


def folder(i, ctx):
    d = ORIGINAL(i, ctx)
    return d.with_name(d.name+"_v1") if i in EMPTY else d


def endpoints():
    for key in ("jev", "gemini"):
        model = base.SPEC["routers"][key]
        assert model[1] == ALPHA
        model[1] = V1


def init(gates):
    endpoints()
    base.folder = folder
    batch.initialize_worker(gates)


def record(plan):
    pending = {}
    with closing(base.billing.db()) as conn:
        for i in sorted(EMPTY):
            ctx = plan["queue"][i-1]
            d = ORIGINAL(i, ctx)
            assert ctx["router"] in ("jev", "gemini") and base.read(d/"context.json") == ctx
            error = base.read(d/"pending.json")
            assert not error["responses"] and not (d/"responses.jsonl").exists()
            assert conn.execute("select status,cost from calls where folder=?", (d.name,)).fetchall() == [(403, 0.)]
            pending[d.name] = p.sha((d/"pending.json").read_bytes())
    return dict(parent=p.sha(SEAL.read_bytes()), code=p.sha(Path(__file__).read_bytes()),
                old=ALPHA, new=V1, routers=["jev","gemini"], cap_total=CAP, empty_attempts=pending)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=["resume", "score", "check"])
    args, rest = parser.parse_known_args()
    plan = batch.snapshot()
    assert plan == base.read(SEAL) and p.FLOOR == .16 and CAP == .94
    base.OUT = base.billing.OUT = OUT
    amendment = record(plan)
    endpoints()
    if not MIGRATION.exists() and args.action == "resume":
        batch.preflight(plan)
        base.save(MIGRATION, amendment)
    assert base.read(MIGRATION) == amendment
    with patch.multiple(base, SEAL=SEAL, LIMIT=CAP, init=init, folder=folder, verify=lambda:plan):
        if args.action == "resume":
            assert not rest
            p.load_dotenv(batch.ROOT/".env")
            print("Remaining USD", p.balance(), flush=True)
            base.run(plan, CAP, True)
        elif args.action == "score":
            import score_ts_review1 as score
            with patch.object(score, "REPORT", batch.REPORT), patch.object(sys,"argv",[sys.argv[0],*rest]):
                score.main()
        else:
            print(base.usage())


if __name__ == "__main__":
    main()
