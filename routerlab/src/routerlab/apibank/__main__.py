"""Run from routerlab with PYTHONPATH=src and UTF-8 enabled."""
import argparse
import json
import math
import time
from pathlib import Path

from dotenv import load_dotenv

from .backend import Backend, balance, EXPERT, JEV, REVIEWER
from .data import build, digest, read, save, smoke
from .gate import require_validation
from .native import native, reference
from .report import summarize
from .validated import VERSION, Validated, cohort, gold_call
from .workflow import MODES, predict


class SpendLimit(Exception):
    pass


def guard_for(out, limit):
    if not math.isfinite(limit) or limit <= 0:
        raise ValueError("Set a positive --limit-usd")
    path = out / "balance.json"
    first = balance()
    ledger = read(path) if path.exists() else dict(initial=first, checks=[])
    floor = max(0.16, ledger["initial"] - limit)

    def guard():
        current = balance()
        ledger["checks"].append([time.time(), current])
        save(path, ledger)
        if current <= floor:
            raise SpendLimit("OpenRouter spending threshold reached")

    return guard


def run(args):
    root = Path("runs/apibank").resolve()
    manifest, batch = build(root)
    if manifest != read(Path("manifests/apibank_jev_s42.json")):
        raise ValueError("Frozen manifest mismatch")
    replay = args.mode == "replay"
    audited = args.scorer == VERSION
    certificate = None
    if audited:
        batch = cohort(batch, read(Path("configs/apibank/quarantine.json")))
        if args.mode != "plan":
            certificate = require_validation(root, batch)
    elif not replay and args.mode != "plan":
        raise ValueError("Legacy scoring is for offline diagnostics only")
    if not args.full:
        batch = smoke(batch)
    if args.mode == "plan":
        print(args.scorer, len({p.episode for p in batch}), "episodes,", len(batch), "points")
        return 0
    if not replay and (not args.run or not args.limit_usd):
        raise ValueError("Paid inference requires --run and --limit-usd")
    out = root / args.tag / args.mode
    sources = Path(__file__).parent
    protocol = dict(mode=args.mode, scorer=args.scorer, certificate=certificate,
                    budget=args.budget, expert=EXPERT, reviewer=REVIEWER, jev=JEV,
                    manifest=digest(json.dumps(manifest, sort_keys=True).encode()), keys=[p.key for p in batch],
                    code={p.name: digest(p.read_bytes()) for p in [*sources.glob("*.py"),
                                                                   sources.parent / "decision_models.py"]})
    path = out / "protocol.json"
    if path.exists() and read(path) != protocol:
        raise ValueError("Different run protocol. Use another --tag")
    save(path, protocol)
    records = {p.key: read(out / (p.key + ".json")) for p in batch if (out / (p.key + ".json")).exists()}
    pending = [p for p in batch if p.key not in records]
    if pending:
        load_dotenv(Path(".env"))
        backend = None if replay else Backend(guard_for(out, args.limit_usd))
        failures = 0
        with native(root) as (catalog, score):
            if audited:
                score = Validated(catalog)
            for p in pending:
                start = time.monotonic()
                events = []
                if backend:
                    backend.events = events
                row = dict(key=p.key, episode=p.episode, level=p.level, events=events)
                try:
                    if replay:
                        prediction = dict(call=gold_call(p) if audited else reference(p),
                                          termination="reference", drafts=[])
                    else:
                        prediction = predict(p.public(catalog), backend, args.mode, args.budget)
                    row.update(prediction=prediction, seconds=time.monotonic() - start)
                    row.update(score=score(p, prediction["call"]), target=p.target)
                except Exception as exc:
                    failures += 1
                    error = dict(type=type(exc).__name__, message=str(exc)[:350])
                    save(out / "errors" / f"{p.key}-{time.time_ns()}.json", dict(row, error=error))
                    print(p.key, error, flush=True)
                    if isinstance(exc, SpendLimit) or failures >= 2:
                        break
                    continue
                save(out / (p.key + ".json"), row)
                records[p.key] = row
                if not replay:
                    print(p.key, prediction["termination"], row["score"]["reason"], flush=True)
    report = summarize(batch, records)
    report["mode"] = args.mode
    report["scorer"] = args.scorer
    report["failed_attempts"] = len(list((out / "errors").glob("*.json")))
    save(out / "summary.json", report)
    print(json.dumps(report, indent=2))
    return int(len(records) != len(batch))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("plan", "replay", *MODES))
    parser.add_argument("--full", action="store_true", help="All episodes in the selected cohort")
    parser.add_argument("--scorer", choices=(VERSION, "legacy"), default=VERSION)
    parser.add_argument("--tag", default="validated_smoke")
    parser.add_argument("--budget", type=int, choices=(2, 3, 4, 6), default=6)
    parser.add_argument("--run", action="store_true")
    parser.add_argument("--limit-usd", type=float)
    args = parser.parse_args()
    if not args.tag.isidentifier():
        parser.error("Use a simple run tag")
    raise SystemExit(run(args))


if __name__ == "__main__":
    main()
