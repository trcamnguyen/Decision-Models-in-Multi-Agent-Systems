"""Check public tau2 tables with the Python standard library, without any model or trace."""
import csv
import json
import math
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DOCS = ROOT / "docs"


def rows(name):
    with (DOCS / f"TAU2_{name}.csv").open(encoding="utf-8-sig", newline="") as stream:
        return list(csv.DictReader(stream))


def require(ok, label):
    if not ok:
        raise ValueError(label)


def main():
    manifest = json.loads((ROOT / "manifests/tau2_global200_s42.json").read_text(encoding="utf8"))
    summary = json.loads((DOCS / "TAU2_GLOBAL200_SUMMARY.json").read_text(encoding="utf8"))
    data = rows("GLOBAL200_MATCHED")
    keys = {(r["domain"], r["episode_id"]) for r in manifest["episodes"]}
    canonical = {(r["domain"], r["canonical_task_id"]) for r in manifest["episodes"]}
    require(len(keys) == len(canonical) == len(data) == len(manifest["episodes"]) == 200, "Global200 size")
    require(keys == {(r["domain"], r["id"]) for r in data}, "Global200 members")
    require(Counter(r["domain"] for r in data) == manifest["counts"], "Domain counts")
    for group in ("all", *manifest["counts"]):
        subset = [r for r in data if group == "all" or r["domain"] == group]
        require(len(subset) == summary[group]["n"], group)
        for arm in ("single", "prerequisite"):
            for field in ("score", "agent_errors", "service_tokens", "reviews", "delivered",
                          "identical", "multiple_experts", "api_usd"):
                total = sum(float(r[f"{arm}_{field}"]) for r in subset)
                require(math.isclose(total, summary[group][arm][field], abs_tol=1e-8), (group, arm, field))
    pairs = Counter((int(r["single_score"]), int(r["prerequisite_score"])) for r in data)
    require(pairs == {(0, 1): 36, (1, 0): 22, (0, 0): 22, (1, 1): 120}, "Paired outcomes")
    w, l = pairs[0, 1], pairs[1, 0]
    p = min(1, 2 * sum(math.comb(w + l, i) for i in range(min(w, l) + 1)) / 2**(w + l))
    print(f"Global200: Single {l + pairs[1,1]}, Jev-LiteMAS {w + pairs[1,1]}, wins {w}, losses {l}, p={p:.5f}")

    pilot = rows("V4_MATCHED54")
    frozen = json.loads((ROOT / "manifests/tau2_global_single_dual_frozen_s42.json").read_text(encoding="utf8"))
    require(len(pilot) == len({r["id"] for r in pilot}) == 54, "Pilot54 size")
    require({r["id"]: int(r["single"]) for r in pilot} == frozen["scores"], "Frozen Single")
    require(sum(int(r["v4"]) for r in pilot) == 39, "V4 score")
    drafts = rows("V4_DRAFTS")
    reviewed = Counter(r["task"] for r in drafts if r["verdict"])
    require(len(drafts) == 142 and sum(reviewed.values()) == 98, "V4 draft counts")
    require(all(reviewed[r["id"]] == int(r["reviews"]) for r in pilot), "V4 per-task reviews")
    require(len(rows("V4_PROBE55")) == 55, "Probe size")
    print("V4 (archived): 39/54, 98 reviews. OK")


if __name__ == "__main__":
    main()
