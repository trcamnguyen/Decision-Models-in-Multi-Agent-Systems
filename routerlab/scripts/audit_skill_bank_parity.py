"""Read-only comparison of archived API-Bank decisions with the ToolSandbox ranking policy.

No worker calls, scoring changes, or inference. Run from routerlab.
"""
import csv
import hashlib
import json
import math
from collections import Counter
from pathlib import Path

import bank_skill_control as bank
from skillorchestra.core.handbook import SkillHandbook

BASE = Path("runs/apibank/skillorchestra_ds_80_v1")
OUT = Path("reports/rq2_s42")


def read(path):
    return json.loads(path.read_bytes())


def checked(path, digest):
    raw = path.read_bytes()
    if hashlib.sha256(raw).hexdigest() != digest:
        raise ValueError(f"Hash mismatch {path}")
    return raw


def rows(path):
    with path.open(encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def export(path, data):
    with path.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(data[0]))
        w.writeheader()
        w.writerows(data)


def rank(decision, state, strict=False):
    """API-Bank workers in a given mode share permissions. Never infer an extra tool."""
    mode = decision["mode"]
    if not isinstance(decision["instruction"], str) or not decision["instruction"].strip():
        raise ValueError("Missing instruction")
    remaining = state["remaining_generations"]
    task = state["task"]
    if strict:
        legal = {"act"}
        if remaining > 1:
            legal.add("verify")
        if any(t["name"] == "ToolSearcher" for t in task["tools"]):
            legal.add("search")
        if mode not in legal:
            raise ValueError("Illegal Strict mode")
        roles = bank.so.ROLES[mode]
    else:
        roles = [key.split("__")[1] for key, _ in bank.so.contract(task, remaining).options
                 if key.startswith(mode + "__")]
    if not roles:
        raise ValueError("Unavailable mode")
    entry = state["handbook"][mode]
    entry = dict(entry, profiles={role: entry["profiles"][role] for role in roles})
    raw = decision.get("weights")
    weights = {k: v for k, v in raw.items() if k in entry["skills"]
               and type(v) in (int, float) and math.isfinite(v) and v > 0} if isinstance(raw, dict) else {}
    how = "weighted"
    if not weights:
        if decision.get("worker") in roles:
            return decision["worker"], {}, {}, "proposed"
        if len(roles) == 1:
            return roles[0], {}, {}, "single_eligible"
        how = "uniform"
        weights = dict.fromkeys(entry["skills"], 1)
    return (*bank.choose(entry, weights), how)


def replay(trace, strict, stats, label, changes, learned=None):
    decisions = [e for e in trace["events"] if e["kind"] == "orchestrator"]
    actual = trace["dispatches"]
    invalid = (trace["prediction"]["termination"] if strict else trace["stop"]) == "invalid_route"
    assert len(decisions) == len(actual) + invalid
    assert len(actual) <= (6 if strict else 30)
    if not strict:
        assert len(trace["steps"]) <= 10
    stats["units"] += 1
    for i, event in enumerate(decisions):
        obj = json.loads(event["response"]["choices"][0]["message"]["content"])
        state = json.loads(event["payload"]["messages"][-1]["content"])
        if learned is not None:
            for m, item in state["handbook"].items():
                for k in ("profiles", "skills"):
                    assert item[k] == learned[m][k], (label, m, k)
        role, weights, scores, how = rank(obj, state, strict)
        stats[how] += 1
        if i == len(actual):
            stats["previously_invalid"] += 1
            changes.append(dict(unit=label, index=i, mode=obj["mode"], fallback=how,
                                worker=role, outcome="unobserved"))
            continue
        old = actual[i]
        assert (role, weights, scores, obj["mode"]) == (old["worker"], old["weights"],
                                                       old["scores"], old["mode"]), label
        stats["same_dispatch"] += 1
        stats["tied_competence"] += len({s["competence"] for s in scores.values()}) == 1
        stats["cheapest"] += scores[role]["usd"] == min(s["usd"] for s in scores.values())


def audit():
    if not __debug__:
        raise RuntimeError("Assertions required")
    protocol = read(BASE/"protocol.json")
    for name, digest in protocol["files"].items():
        checked(Path(name), digest)
    for folder, lock in (("learn", "locked"), ("select", "locked"),
                         ("etp_results", "hashes"), ("strict_results", "hashes")):
        for name, digest in read(BASE/folder/(lock + ".json")).items():
            checked(BASE/folder/name, digest)
    checked(BASE/"select/locked.json", read(BASE/"test_policy.json")["selection"])
    selection = read(BASE/"select/selection.json")
    checked(BASE/"learn/book.json", selection["parent"])
    meta = read(BASE/"learn/book.json")["metadata"]["learning_stats"]
    fit, val = set(meta["fit"]), set(selection["validation"])
    assert len(fit) == 80 and len(val) == 20 and not fit & val
    assert set(meta["profile_ids"]) <= fit
    training = read(BASE/"learn/calls.json")["events"]
    for name, digest in sorted(meta["continuation"]["chunks"].items()):
        part = json.loads(checked(BASE/"learn/history"/name, digest))
        assert len(training) == part["prefix"]
        training.extend(part["events"])
    assert len(training) == meta["continuation"]["events"]
    merges = [json.loads(e["response"]["choices"][0]["message"]["content"]) for e in training
              if e["learning_role"] == "skill_refiner"]
    assert not any(m["should_merge"] for m in merges)
    assert not any(r["merges_applied"] for r in meta["refinement_rounds"])
    assert selection["selected"] == max(selection["scores"], key=lambda r: r["score"])["name"]
    book = SkillHandbook.load(BASE/"select/book.json")
    assert book.learning_stats["selected"] == selection["selected"]
    learned = bank.catalog(book, bank.so.MODES)
    result = dict(merge_checks=len(merges), applied=0, contrasts=meta["contrasts"],
                  selected=selection["selected"], skills=len(book.skills), validation_scores=selection["scores"])
    changes = []
    for option in selection["scores"]:
        stats = Counter()
        for uid in sorted(val):
            folder = BASE/"select"/option["name"]/uid
            t = json.loads(checked(folder/"trace.json", read(folder/"locked.json")["trace.json"]))
            replay(t, False, stats, "val/"+option["name"]+"/"+uid, changes,
                   learned if option["name"] == selection["selected"] else None)
        result["val_"+option["name"]] = stats
    for protocol, file, folder, size in (("etp", "episodes", "test", 242), ("strict", "points", "strict", 447)):
        items = rows(BASE/(protocol+"_results")/(file+".csv"))
        assert len(items) == len({r["task"] for r in items}) == size
        stats = Counter()
        for r in items:
            path = BASE/folder/r["task"]/r.get("hash_source", "trace.json")
            t = json.loads(checked(path, r["sha"]))
            replay(t, protocol == "strict", stats, protocol+"/"+r["task"], changes, learned)
            stats["passed"] += int(r["quality"])
            if protocol == "strict" and r["reason"] == "invalid_format":
                stats["invalid_format"] += 1
                stats["invalid_format_after_dispatch"] += t["prediction"]["termination"] == "dispatch"
        result[protocol] = stats
    OUT.mkdir(parents=True, exist_ok=True)
    export(OUT/"fallback.csv", changes)
    (OUT/"skill_audit.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    return result


if __name__ == "__main__":
    print(audit())
