"""Load the 209 frozen episodes and the 33 independently reviewed ETP additions.

The CLI freezes or validates data only. It does not collect model traces.
Use cohort(new_only=True) for the 33 additions, restored_only=True for all 78.
"""
import argparse
import json
from collections import Counter, defaultdict

import apibank_etp209 as prior
from routerlab.apibank import episode
from routerlab.apibank.data import build, digest, points, read, save

MANIFEST = prior.MANIFEST.with_name("apibank_etp_s42_242.json")
environment = prior.environment

# Review metadata stays outside episode.public(). Groups reflect the request,
# even when an official reference action is wrong or missing.
GROUPS = {
    "lookup": (
        "L1-025 L1-063 L1-064 L1-099 L1-235 L1-237 L1-238 "
        "L2-050 L2-291 L2-293 L2-294 L3-115 L3-116 L3-117 L3-118 L3-119 L3-127"
    ),
    "state": (
        "L1-047 L1-062 L1-072 L2-073 L2-271 L2-286 L3-101 L3-102 "
        "L3-110 L3-111 L3-112 L3-113 L3-114"
    ),
    "mixed": "L1-079 L2-287 L2-296",
}
NEW = {ep: group for group, ids in GROUPS.items() for ep in ids.split()}


def inventory():
    batch = prior.cohort()
    records = read(prior.MANIFEST)
    if len(records) != 209 or len(NEW) != 33 or set(NEW).intersection(records):
        raise ValueError("ETP additions must be 33 distinct previously excluded tasks")
    base, original = build(prior.ROOT)
    sources = {x["id"]: x["source"] for x in base["episodes"]}
    flags = {x["episode"]: x["excluded"] for x in read(prior.pilot.MANIFEST)["episodes"]}
    extra = read(prior.OUT / "eligibility.json")
    samples = prior.ROOT / "upstream/api-bank/lv1-lv2-samples"
    batches = defaultdict(list)
    for p in original:
        if p.episode in NEW:
            batches[p.episode].append(p)
    for ep in sorted(NEW):
        if ep in extra:
            meta = extra[ep]
            path = samples / meta["source"]
            if not path.resolve().is_relative_to(samples.resolve()) or digest(path.read_bytes()) != meta["sha256"]:
                raise ValueError(f"Source mismatch for {ep}")
            sources[ep], flags[ep] = meta["source"], meta["excluded"]
            rows = list(map(json.loads, path.read_text(encoding="utf8").splitlines()))
            batches[ep] = list(points(ep, int(ep[1]), rows))
        ps = batches[ep]
        if not ps or not flags[ep]:
            raise ValueError(f"Missing source or prior exclusion for {ep}")
        batch[ep] = ps
        records[ep] = dict(source=sources[ep], origin="etp_review", previous_flags=flags[ep],
                           steps=len(ps), secondary="NA", group=NEW[ep],
                           sha256=episode.fingerprint([vars(p) for p in ps]))
    if (Counter(ep[:2] for ep in batch) != {"L1": 161, "L2": 41, "L3": 40}
            or len({r["source"] for r in records.values()}) != 242):
        raise ValueError("Unexpected ETP-242 composition")
    return batch, records


def cohort(restored_only=False, *, new_only=False):
    batch, records = inventory()
    if records != read(MANIFEST):
        raise ValueError("ETP-242 manifest mismatch")
    if new_only:
        return {ep: batch[ep] for ep in sorted(NEW)}
    return {ep: ps for ep, ps in batch.items() if not restored_only or records[ep]["origin"] != "original"}


def restored_evidence(ps, trace):
    """Defer ETP judgments to post-trace review. Never use gold-call matching."""
    ep = ps[0].episode
    if ep not in NEW:
        return prior.restored_evidence(ps, trace)
    if trace["episode"] != ep:
        raise ValueError("Mismatched trace")
    actions = [s["action"] for s in trace["steps"] if s["action"]["name"] != "Finish"]
    return dict(episode=ep, group=NEW[ep], secondary=None, actions=actions,
                answer=trace["answer"], etp=None, evidence="review")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--freeze", action="store_true", help="Create the manifest once")
    args = parser.parse_args()
    if args.freeze and not MANIFEST.exists():
        save(MANIFEST, inventory()[1])
    batch = cohort()
    with environment() as catalog:
        for ep, ps in batch.items():
            task = episode.public(ps, catalog)
            if not task["user"] or not task["tools"]:
                raise ValueError(f"Incomplete public input for {ep}")
    print("Checked", len(batch), "episodes", Counter(ep[:2] for ep in batch), "new", len(NEW))
