"""Additive ETP cohort. The CLI checks reference actions without model inference.

Use cohort(restored_only=True) for the 45 additions. Inside environment() as catalog,
pass episode.public(ps, catalog), ps[0].level, backend, mode to etp30.run_episode.
Record new traces outside the locked 164-task run. Use restored_evidence only
after locking traces. No model, workflow or original scorer is changed.
"""
import argparse
import asyncio
import json
from collections import Counter, defaultdict
from contextlib import contextmanager
from unittest.mock import patch
from urllib.parse import quote

from run_apibank_b30 import ROOT, OUT, pilot
from routerlab.apibank import episode, etp30
from routerlab.apibank.data import build, digest, points, read, save
from routerlab.apibank.native import native
from routerlab.apibank.validated import ONLINE, convert, gold_call, parse

MANIFEST = pilot.BASE / "manifests/apibank_etp_s42_209.json"
SCORER_ONLY = {
    "equivalent_rejected", "equivalent_padded_name_rejected",
    "equivalent_parentheses_rejected", "equivalent_measurement_order_rejected",
    "null_input_incompatible_with_validated_v1",
}
RESTORED_READS = ONLINE | {"Calculator", "GetToday", "QueryRegistration", "EmergencyKnowledge",
                          "LikeCount", "UserPosts", "ToolSearcher"}


def inventory():
    base, original = build(ROOT)
    if base != read(pilot.BASE / "manifests/apibank_jev_s42.json"):
        raise ValueError("Pilot source drift")
    batches = defaultdict(list)
    for p in original:
        batches[p.episode].append(p)
    sources = {x["id"]: x["source"] for x in base["episodes"]}
    flags = {x["episode"]: x["excluded"] for x in read(pilot.MANIFEST)["episodes"]}
    samples = ROOT / "upstream/api-bank/lv1-lv2-samples"
    remaining = read(OUT / "eligibility.json")
    online = []
    for f in sorted(samples.glob("*/*.jsonl"), key=lambda x: x.as_posix()):
        rows = [json.loads(s) for s in f.read_text(encoding="utf8").splitlines()]
        names = {x["api_name"] for x in rows if x["role"] == "API"}
        if names & ONLINE:
            if not names <= ONLINE or not f.parent.name.startswith("level-1-"):
                raise ValueError(f"Unexpected service task {f.name}")
            online.append((f.relative_to(samples).as_posix(), rows))
    for ep, meta in remaining.items():
        f = samples / meta["source"]
        if not f.resolve().is_relative_to(samples.resolve()) or digest(f.read_bytes()) != meta["sha256"]:
            raise ValueError(f"Source drift in {ep}")
        sources[ep] = meta["source"]
        flags[ep] = meta["excluded"]
        rows = [json.loads(s) for s in f.read_text(encoding="utf8").splitlines()]
        batches[ep] = list(points(ep, int(ep[1]), rows))
    for i, (source, rows) in enumerate(online, start=303):
        ep = f"L1-{i:03}"
        if ep in flags:
            raise ValueError(f"Episode ID collision {ep}")
        sources[ep] = source
        flags[ep] = ["online"]
        batches[ep] = list(points(ep, 1, rows))

    selected, records = {}, {}
    for ep, reasons in flags.items():
        if reasons and reasons != ["online"] and not set(reasons) <= SCORER_ONLY:
            continue
        ps = batches[ep]
        origin = "original" if not reasons else "online" if reasons == ["online"] else "scorer"
        selected[ep] = ps
        records[ep] = dict(source=sources[ep], origin=origin, previous_flags=reasons,
                           steps=len(ps), secondary="validated-v1" if not reasons else "NA",
                           sha256=episode.fingerprint([vars(p) for p in ps]))
    counts = Counter(r["origin"] for r in records.values())
    if counts != {"original": 164, "scorer": 37, "online": 8} or len(set(sources.values())) != 311:
        raise ValueError(f"Unexpected cohort {counts}")
    frozen = {**read(OUT / "pilot_inputs.json"), **read(OUT / "extension_inputs.json")}
    if set(frozen) != {k for k, r in records.items() if r["origin"] == "original"}:
        raise ValueError("Original cohort changed")
    return selected, records


def cohort(restored_only=False):
    batch, records = inventory()
    if records != read(MANIFEST):
        raise ValueError("ETP-209 manifest mismatch")
    return {k: ps for k, ps in batch.items() if not restored_only or records[k]["origin"] != "original"}


def restored_evidence(ps, trace):
    """Route new results to ETP review without invoking validated-v1 or re-querying services."""
    ep = ps[0].episode
    meta = read(MANIFEST)[ep]
    if meta["origin"] == "original" or trace["episode"] != ep:
        raise ValueError("Expected a matching restored episode")
    expected = {p.target["api_name"] for p in ps} - {"ToolSearcher"}
    writes = expected - RESTORED_READS
    group = "lookup" if not writes else "mixed" if expected & RESTORED_READS else "state"
    actions = [s["action"] for s in trace["steps"] if s["action"]["name"] != "Finish"]
    needs_reply = group != "state" and not trace["answer"]
    return dict(episode=ep, group=group, secondary=None, actions=actions, answer=trace["answer"],
                etp=0 if needs_reply else None, evidence="no_reply" if needs_reply else "review")


class ServiceError(RuntimeError):
    """Unavailable infrastructure. Keep the episode pending, never score as a failure."""


async def translate(args):
    from googletrans import Translator
    import httpx
    async with Translator(raise_exception=True, timeout=httpx.Timeout(15)) as client:
        result = await client.translate(args["src"], src=args.get("src_lang", "auto").lower(),
                                        dest=args.get("tgt_lang", "en").lower())
        if not result.text:
            raise ServiceError("Empty translation")
        return result.text


def live(name, args):
    import requests
    try:
        if name == "Translate":
            return asyncio.run(translate(args))
        if name != "Dictionary":
            raise ValueError("Unknown service")
        keyword = args["keyword"].replace("_", " ").strip().lower()
        url = "https://api.dictionaryapi.dev/api/v2/entries/en_US/" + quote(keyword, safe="")
        response = requests.get(url, timeout=15)
        if response.status_code == 404:
            raise ValueError("No dictionary entry")
        response.raise_for_status()
        meanings = response.json()[0]["meanings"]
        if not isinstance(meanings, list) or not meanings:
            raise ServiceError("Missing dictionary meanings")
        return meanings
    except ValueError as exc:
        if str(exc) in {"invalid source language", "invalid destination language", "No dictionary entry"}:
            raise
        raise ServiceError(f"Invalid {name} response") from exc
    except Exception as exc:
        raise ServiceError(f"{name} unavailable ({type(exc).__name__})") from exc


class OnlineEnvironment(episode.Environment):
    def act(self, text):
        try:
            name, args = parse(text)
        except ValueError:
            return super().act(text)
        if self.level != 1 or name not in ONLINE or name not in self.visible:
            return super().act(text)
        try:
            args = convert(self.visible[name]["input_parameters"], args)
            required = "src" if name == "Translate" else "keyword"
            if not args.get(required, "").strip():
                raise ValueError("Missing input")
            output = self.service(name, args)
        except ValueError:
            return self.error("Invalid service arguments or missing dictionary entry.", name)
        event = dict(name=name, arguments=args, output=output, exception=None)
        self.history.append(event)
        return dict(event, before=None, after=None)


@contextmanager
def environment(service=live):
    """Use inside a dedicated native process, including for etp30.run_episode."""
    class ScopedEnvironment(OnlineEnvironment):
        pass
    ScopedEnvironment.service = staticmethod(service)
    with native(ROOT) as (catalog, _), patch.object(episode, "Environment", ScopedEnvironment):
        yield catalog


def check(use_live=False):
    batch = cohort()
    records = read(MANIFEST)
    prior = {**read(OUT / "pilot_inputs.json"), **read(OUT / "extension_inputs.json")}
    def offline_probe(name, args):
        # Transport plumbing only. No benchmark answer is returned to an agent.
        return "test" if name == "Translate" else [{"definitions": []}]
    with environment(live if use_live else offline_probe) as catalog:
        for ep, ps in batch.items():
            initial = episode.public(ps, catalog)
            if ep in prior:
                if episode.fingerprint(initial) != prior[ep]["public_sha"]:
                    raise ValueError(f"Input mismatch {ep}")
                continue
            env = episode.Environment(ps[0].level, initial)
            for p in ps:
                result = env.act(gold_call(p))
                if result.get("exception") or result.get("output") is None:
                    raise ValueError(f"Reference replay failed {p.key}: {result.get('exception')}")
            if records[ep]["origin"] == "online":
                print(ep, "live" if use_live else "transport stub", len(ps), flush=True)
    print("Checked", len(batch), "episodes", Counter(ep[:2] for ep in batch),
          "points", sum(map(len, batch.values())))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--freeze", action="store_true", help="Create the new manifest once")
    parser.add_argument("--live", action="store_true", help="Probe the eight public API-Bank service tasks")
    args = parser.parse_args()
    if args.freeze and not MANIFEST.exists():
        save(MANIFEST, inventory()[1])
    check(args.live)
