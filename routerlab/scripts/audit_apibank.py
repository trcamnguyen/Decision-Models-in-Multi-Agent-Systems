"""Paired comparisons on completed, protocol-matched API-Bank runs."""
import argparse
import csv
import json
from collections import Counter
from pathlib import Path

from routerlab.apibank.data import build, read, save, smoke
from routerlab.apibank.report import summarize
from routerlab.apibank.validated import VERSION, cohort
from routerlab.apibank.workflow import MODES


def audit(root, folder, full):
    _, batch = build(root)
    protocol = read(folder / "jev/protocol.json")
    if protocol.get("scorer") == VERSION:
        batch = cohort(batch, read(Path("configs/apibank/quarantine.json")))
    if not full:
        batch = smoke(batch)
    keys = [p.key for p in batch]
    common = None
    results = {}
    for mode in MODES:
        path = folder / mode
        config = read(path / "protocol.json")
        if config.pop("mode") != mode or config["keys"] != keys or (common and config != common):
            raise ValueError(f"Protocol mismatch: {mode}")
        common = config
        records = {}
        for p in batch:
            row = read(path / (p.key + ".json"))
            if (row["key"], row["episode"], row["level"], row["target"]) != (p.key, p.episode, p.level, p.target):
                raise ValueError(f"Bad row: {mode} {p.key}")
            records[p.key] = row
        results[mode] = records
    paired, comparison = [], {}
    for key in keys:
        rows = [results[m][key] for m in MODES]
        if any(r["events"][0]["state"] != rows[0]["events"][0]["state"] for r in rows):
            raise ValueError(f"Different initial observations: {key}")
        paired.append(dict(key=key, api=rows[0]["target"]["api_name"],
                           **{m: results[m][key]["score"]["correct"] for m in MODES}))
    for m in MODES:
        report = summarize(batch, results[m])
        report["authors"] = Counter(d["author"] for row in results[m].values() for d in row["prediction"]["drafts"])
        decided = [r for r in paired if None not in (r["jev"], r[m])]
        report["scorer"] = protocol.get("scorer", "legacy")
        report["decided_pairs"] = len(decided)
        report["jev_wins"] = [r["key"] for r in decided if r["jev"] > r[m]]
        report["jev_losses"] = [r["key"] for r in decided if r["jev"] < r[m]]
        comparison[m] = report
    with (folder / "paired.csv").open("w", encoding="utf-8", newline="") as out:
        w = csv.DictWriter(out, fieldnames=list(paired[0]))
        w.writeheader()
        for row in paired:
            w.writerow({k: int(v) if isinstance(v, bool) else v for k, v in row.items()})
    save(folder / "comparison.json", comparison)
    return comparison


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--tag", default="smoke")
    cli.add_argument("--full", action="store_true")
    args = cli.parse_args()
    if not args.tag.isidentifier():
        cli.error("Use a simple run tag")
    root = Path("runs/apibank").resolve()
    reports = audit(root, root / args.tag, args.full)
    for mode, r in reports.items():
        print(mode, r["correct"], r["authors"], r["jev_wins"], r["jev_losses"])
        print(json.dumps(r["mean_per_episode"]))
