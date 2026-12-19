"""Offline validation. Never make inference requests or change prior run evidence."""
import csv
import json
from collections import Counter, defaultdict
from pathlib import Path

from check_apibank_legacy import controls
from routerlab.apibank.data import build, read, save, smoke
from routerlab.apibank.gate import fingerprint
from routerlab.apibank.native import native
from routerlab.apibank.validated import VERSION, Validated, cohort, gold_call, render
from routerlab.apibank.workflow import MODES


def mutations(p, token):
    for case, call in controls(p, token):
        if case != "gold":
            yield case, call
    name = p.target["api_name"]
    args = p.target["param_dict"]
    yield "extra_field", render(name, dict(args, nonexistent="x"))
    yield "two_calls", gold_call(p) + " " + gold_call(p)
    for field, value in args.items():
        yield "missing_field", render(name, {k: v for k, v in args.items() if k != field})
        if name == "ToolSearcher":
            tool = p.target["result"]["output"]
            selected = (tool[-1] if isinstance(tool, list) else tool)["name"]
            wrong = "Calculator" if selected != "Calculator" else "QueryMeeting"
        elif field == "health_data":
            wrong = [{"name": "heart_rate", "value": "999"}]
        elif field in ("attendees", "preferences"):
            wrong = ["unrelated"]
        elif isinstance(value, (float, int)) or str(value).replace(".", "", 1).isdigit():
            wrong = "999999999"
        else:
            wrong = "unrelated"
        yield "changed_field", render(name, dict(args, **{field: wrong}))


def validate(root):
    manifest, batch = build(root)
    if manifest != read(Path("manifests/apibank_jev_s42.json")):
        raise ValueError("Manifest mismatch")
    exclusions = read(Path("configs/apibank/quarantine.json"))
    kept = cohort(batch, exclusions)
    out = root / "validation"
    old = read(out / "legacy.json")
    if set(old) != {p.key for p in batch}:
        raise ValueError("Incomplete legacy audit")
    tested, accepted, pending, failures = Counter(), Counter(), Counter(), []
    stamp = fingerprint(root)
    rows = []
    paired_controls = defaultdict(Counter)
    tokens = sorted({p.target["param_dict"]["token"] for p in batch if "token" in p.target["param_dict"]})
    smoke_rows = defaultdict(dict)
    with native(root) as (catalog, _):
        score = Validated(catalog)
        for i, p in enumerate(batch):
            if i % 100 == 0:
                print("Validating", i, flush=True)
            corrected = score(p, gold_call(p))
            include = p.episode not in exclusions
            rows.append(dict(key=p.key, api=p.target["api_name"], legacy=int(old[p.key]["gold"]),
                             validated=int(corrected["correct"]), reason=corrected["reason"], kept=int(include),
                             quarantine=exclusions.get(p.episode, "")))
            if include and not corrected["correct"]:
                failures.append([p.key, corrected["reason"]])
            alternate = next(t for t in tokens if t != p.target["param_dict"].get("token"))
            for case, call in mutations(p, alternate):
                if not include and case not in old[p.key]:
                    continue
                decision = score(p, call)["correct"]
                if case in old[p.key]:
                    paired_controls[case][{True:"accepted", False:"rejected", None:"pending"}[decision]] += 1
                if not include:
                    continue
                tested[case] += 1
                if decision is None:
                    pending[case] += 1
                if decision:
                    accepted[case] += 1
                    failures.append([p.key, case])
        # Alternate representations and reverse order check state isolation.
        for p in reversed(kept):
            args = dict(reversed(list(p.target["result"]["input"].items())))
            text = render(p.target["api_name"], args)
            if not score(p, text)["correct"]:
                failures.append([p.key, "reordered_typed"])
        # Old trajectories are immutable. No provider, router or generation here.
        for mode in MODES:
            folder = root / "smoke" / mode
            if not folder.is_dir():
                continue
            for p in smoke(batch):
                if p.episode in exclusions:
                    continue
                record = read(folder / (p.key + ".json"))
                if record["target"] != p.target or record["events"][0]["state"]["task"] != p.public(catalog):
                    raise ValueError(f"Different target or input: {mode}/{p.key}")
                r = score(p, record["prediction"]["call"])
                smoke_rows[mode][p.key] = dict(old=record["score"]["correct"], new=r["correct"], reason=r["reason"])

    if stamp != fingerprint(root):
        raise RuntimeError("Scorer changed during audit")
    summary = dict(version=VERSION, fingerprint=stamp, retained_keys=[p.key for p in kept],
                   total=len(rows), legacy=sum(r["legacy"] for r in rows),
                   legacy_controls={k: dict(tested=sum(k in v for v in old.values()),
                                            accepted=sum(bool(v.get(k)) for v in old.values()))
                                    for k in sorted(set().union(*old.values()))},
                   paired_controls=paired_controls, all_replay=sum(r["validated"] for r in rows),
                   transitions=Counter(f'{r["legacy"]}->{r["validated"]}' for r in rows),
                   excluded_episodes=len(exclusions), retained_episodes=len({p.episode for p in kept}),
                   retained=len(kept), retained_by_level=Counter(p.level for p in kept),
                   retained_replay=sum(r["validated"] for r in rows if r["kept"]),
                   reordered_typed_pass=len(kept)-sum(f[1] == "reordered_typed" for f in failures),
                   negative_tests=tested, negative_pending=pending, false_accepts=sum(accepted.values()),
                   failures=failures,
                   historical_smoke=smoke_rows)
    with (out / "points.csv").open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    save(out / "report.json", summary)
    print(json.dumps({k: v for k, v in summary.items() if k not in ("historical_smoke", "retained_keys")}, indent=2))
    for mode, results in smoke_rows.items():
        print(mode, sum(x["old"] for x in results.values()), "->", Counter(x["new"] for x in results.values()))
    if failures or not kept:
        raise RuntimeError("Validation failed")


if __name__ == "__main__":
    validate(Path("runs/apibank").resolve())
