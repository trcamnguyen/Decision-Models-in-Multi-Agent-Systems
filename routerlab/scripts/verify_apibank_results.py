"""Recompute both published tables from per-example scores. Offline, standard library only."""
import csv
from collections import defaultdict
from hashlib import sha256
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BANK = ROOT / "runs/apibank"
REPORT = ROOT / "reports/apibank"


def rows(path):
    with path.open(encoding="utf-8-sig", newline="") as stream:
        return list(csv.DictReader(stream))


def require(ok, detail):
    if not ok:
        raise ValueError(detail)


def key(row):
    return row["protocol"], row["method"], row["router"]


def main():
    directories = {
        ("etp", "Magentic-One", ""): "controls_ds_v1/magentic_results",
        ("strict", "Magentic-One", ""): "magentic_strict447_v1/native_final/results",
        ("etp", "SkillOrchestra", ""): "skillorchestra_ds_80_v1/etp_results",
        ("strict", "SkillOrchestra", ""): "skillorchestra_ds_80_v1/strict_results",
    }
    checks = [BANK / path / "hashes.json" for path in directories.values()]
    checks += [REPORT / "v2_remaining/hashes.json",
               BANK / "magentic_strict447_v1/results/hashes.json",
               BANK / "skillorchestra_ds_80_v1/select/locked.json"]
    for check in checks:
        for name, digest in json.loads(check.read_bytes()).items():
            path = check.parent / name
            require(sha256(path.read_bytes()).hexdigest() == digest, path)

    manifest = sha256((ROOT / "manifests/apibank_jev_s42.json").read_bytes()).hexdigest()
    for protocol in ("skillorchestra_ds_80_v1/strict_protocol.json", "magentic_strict447_v1/protocol.json"):
        require(json.loads((BANK / protocol).read_bytes())["manifest"] == manifest, protocol)

    results = rows(REPORT / "results.csv")
    primary = rows(REPORT / "thesis/API-Bank_Results.csv")
    require(primary == [r for r in results if r["method"] != "M3"], "main table")
    require(len(primary) == 29 and len(set(map(key, results))) == len(results) == 31, "matrix")
    labels = defaultdict(list)
    for arm, path in directories.items():
        filename = "episodes.csv" if arm[0] == "etp" else "points.csv"
        for r in rows(BANK / path / filename):
            labels[arm].append((r["task"], int(r["quality"])))
    for protocol in ("etp", "strict"):
        for r in rows(REPORT / "v2_remaining" / (protocol + "_units.csv")):
            labels[protocol, r["method"], r["router"]].append((r["task"], int(r["quality"])))
    for r in rows(REPORT.parent / "litemas_v2/paired_inputs.csv"):
        if r["protocol"] in ("etp", "strict"):
            labels[key(r)].append((r["uid"], int(r["quality"])))
    historical = {"single30": ("Single", ""), "fixed": ("Fixed", ""),
                  "route_only": ("M1", "jev"), "jev": ("M2", "jev")}
    for r in rows(REPORT / "episodes.csv"):
        if r["mode"] in historical:
            labels[("etp", *historical[r["mode"]])].append((r["episode"], int(r["etp"])))
    for r in rows(REPORT / "core_deepseek242/paired.csv"):
        labels["etp", "A1", "jev"].append((r["episode"], int(r["etp"])))
    for r in rows(BANK / "strict447_jev_a125/scores.csv"):
        if r["arm"] == "A1":
            labels["strict", "A1", "jev"].append((r["key"], int(r["correct"])))
    require(set(labels) == set(map(key, results)), "coverage")
    ids = {}
    for row in results:
        arm = key(row)
        sample = labels[arm]
        n = 242 if arm[0] == "etp" else 447
        group = set(uid for uid, _ in sample)
        require(ids.setdefault(arm[0], group) == group, (arm, "different cohort"))
        require(len(group) == len(sample) == int(row["n"]) == n, (arm, "size"))
        require(all(x in (0, 1) for _, x in sample), arm)
        count = sum(x for _, x in sample)
        require(count == int(row["passed"]) and abs(count/n-float(row["quality"])) < 1e-9, arm)
    print("Verified 29 primary and 2 supplementary cells from", sum(map(len, labels.values())), "scores")


if __name__ == "__main__":
    main()
