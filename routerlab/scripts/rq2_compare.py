"""Offline per-task RQ2 analysis. No access to inference services or live environments."""
from collections import Counter, defaultdict
from itertools import combinations
from pathlib import Path
from statistics import mean
import argparse
import csv
import hashlib
import json
import math
import sqlite3
from contextlib import closing

from routerlab.litemas_v2.analysis import behavior, holm, paired
from routerlab.ts_sr_journal import events
from report_toolsandbox_grouped_inference import VARIANTS

RUNS, REPORTS = Path("runs"), Path("reports")
OUT = REPORTS/"rq2_s42"
OLD = REPORTS/"litemas_v2"
BANK = RUNS/"apibank"
NEW = REPORTS/"apibank/v2_remaining"
ROUTERS = ("jev", "nemotron", "gemini", "deepseek")
METRICS = ("quality", "similarity", "tokens", "seconds", "usd", "paid_usd")


def read(file):
    return json.loads(file.read_bytes())


def csvrows(file):
    with file.open(encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def save(name, rows):
    fields = list(dict.fromkeys(k for row in rows for k in row))
    with (OUT/name).open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fields)
        writer.writeheader()
        writer.writerows(rows)


def check(path, digest):
    blob = path.read_bytes()
    if hashlib.sha256(blob).hexdigest() != digest:
        raise ValueError(f"Trace changed {path}")
    return blob


def trace_counts(trace, protocol, passed):
    if protocol == "toolsandbox":
        fw = trace["framework"]
        decisions = [(d["stage"], d["choice"]) for d in fw["decisions"]]
        reviews = [c["review_raw"] for c in fw["checks"] if "review_raw" in c]
        actions = events(trace)
        experts = [s["action"] for s in trace["trajectory"] if s.get("executor")]
    else:
        log = trace["events"]
        decisions = [(e["kind"], e.get("choice")) for e in log if e["kind"] in ("next_action", "screen")]
        reviews = [e["raw"] for e in log if e["kind"] == "review"]
        experts = [e["kind"] for e in log if e["kind"] in ("proposer", "verifier", "binder")]
        actions = [s["action"] for s in trace.get("steps", []) if s["action"].get("name") != "Finish"]
    screens = [v for k, v in decisions if k == "screen"]
    routes = [v for k, v in decisions if k == "next_action"]
    verdicts = []
    for v in reviews:
        try:
            verdicts.append(json.loads(v)["verdict"])
        except (ValueError, KeyError, TypeError):
            verdicts.append("invalid")
    executed = [a for a in actions if not a.get("cached_from")]
    stats = behavior(experts, screens, verdicts, executed, passed)
    stats["repeat_including_cache"] = behavior([], [], [], actions, passed)["repeat"]
    stats["cache"] = (len(actions)-len(executed), len(actions))
    stats["stop"] = (routes.count("STOP"), len(routes))
    return {key+suffix: pair[i] for key, pair in stats.items()
            for i, suffix in enumerate(("_num", "_den"))}


def unit(protocol, method, router, uid, source, group, row, trace, origin):
    quality = int(row.get("candidate", row.get("quality")))
    assert quality in (0, 1) and int(row.get("seed", 42)) == 42
    values = {k: float(row[k]) if row.get(k) not in ("", None) else None for k in METRICS[1:]}
    return dict(protocol=protocol, method=method, router=router, uid=uid, source_id=source,
                group=group, sha=row["sha"], origin=origin, quality=quality, **values,
                **trace_counts(trace, protocol, quality))


def bank_units():
    for filename, sha in read(NEW/"hashes.json").items():
        check(NEW/filename, sha)
    manifest = read(Path("manifests/apibank_etp_s42_242.json"))
    strict_manifest = read(Path("manifests/apibank_jev_s42.json"))["episodes"]
    assert len(manifest) == len({r["source"] for r in manifest.values()}) == 242
    assert len(strict_manifest) == 150
    groups = {r["episode"]: r["group"] for r in csvrows(REPORTS/"apibank/episodes.csv")}
    offline = {(r["protocol"], r["method"], r["router"], r["uid"]): r
               for r in csvrows(OLD/"paired_inputs.csv")}
    inputs = {}
    for variant in ("archive", "series"):
        data = (read(OLD/"api_evidence.json") if variant == "archive" else
                csvrows(NEW/"etp_units.csv") + csvrows(NEW/"strict_units.csv"))
        for row in data:
            method, router = row["method"], row["router"]
            if method not in ("M1", "M2", "M3", "M4"):
                continue
            if variant == "archive":
                protocol, uid = row["protocol"], row["uid"]
                path = Path(row["path"])
                if path.parts[0] == "archive":
                    path = Path("../../paper-apibank/routerlab").joinpath(*path.parts[1:])
                prior = offline.get((protocol, method, router, uid))
                if prior:
                    assert prior["sha"] == row["sha"] and int(prior["quality"]) == row["quality"]
                    row.update(usd=prior["usd"], seconds=prior["seconds"])
                else:
                    assert (method, router) in {("M1", "jev"), ("M2", "jev")}
            else:
                protocol, uid = row["benchmark"], row["task"]
                path = BANK/"v2_remaining"/protocol/(method+"_"+router)/uid
                if int(row["recovered"]):
                    path /= "recovered"
                path /= "trace.json"
            trace = json.loads(check(path, row["sha"]))
            if protocol == "strict":
                source, group = uid.rsplit("-", 1)[0], uid[:2]
                assert row["source"] == source
                visible = trace["events"][0]["state"]["task"]
            else:
                source, group = manifest[uid]["source"], groups[uid]
                assert row["source"] == (uid if variant == "series" else source)
                visible = trace["initial"]
            assert inputs.setdefault((protocol, uid), visible) == visible, (protocol, uid, method, router)
            yield unit(protocol, method, router, uid, source, group, row, trace, variant)


def ts_units(include_m1):
    specs = read(RUNS/"toolsandbox/native-systems/paired-s42/manifests/test.json")
    ids = {s["task_id"] for s in specs["episodes"]}
    assert len(ids) == 73
    files = [(REPORTS/"toolsandbox_sr_v21/test_review1", "ts_review1_test_s42")]
    if include_m1:
        files.append((OUT/"m1", "ts_m1_rq2_s42"))
    for folder, run in files:
        for row in csvrows(folder/("partial_episodes.csv" if folder == OUT/"m1" else "episodes.csv")):
            if row["method"] == "Single":
                continue
            uid = row["task"]
            path = RUNS/"litemas_v2_1"/run/row["episode"]
            ctx = read(path/"context.json")
            assert ctx["task"] == uid and uid in ids and ctx["seed"] == 42
            assert ctx["method"] == row["method"] and ctx["router"] == row["router"]
            trace = json.loads(check(path/"trace.json", row["sha"]))
            assert trace["task_id"] == uid and trace["dialogue_adapter"] == "ts-user-turn-1"
            yield unit("toolsandbox", row["method"], row["router"], uid, VARIANTS.sub("", uid),
                       row["group"], row, trace, run)


def comparisons(key, arms):
    protocol, method = key
    expected = ("jev", "nemotron") if method == "M3" else ROUTERS
    if key == ("toolsandbox", "M1"):
        assert set(arms) == {"nemotron", "deepseek"}
    else:
        assert set(arms) == set(expected)
    for metric in METRICS:
        family = []
        for left, right in combinations(expected, 2):
            if left not in arms or right not in arms:
                continue
            a, b = arms[left], arms[right]
            if any(r[metric] is None for r in a + b):
                continue
            # Repeated variants in ToolSandbox and points in Strict share source clusters.
            stat = paired(a, b, metric, strict=protocol != "etp")
            lo, hi = stat.pop("ci95")
            family.append(dict(protocol=protocol, method=method, metric=metric, left=left, right=right,
                               ci_low=lo, ci_high=hi, **stat))
        if not family:
            continue
        n = len(expected)*(len(expected)-1)//2
        # Missing cells cannot reduce the multiple testing penalty.
        adjusted = holm([x["p"] for x in family] + [1.]*(n-len(family)))
        for row, q in zip(family, adjusted):
            yield dict(**row, p_holm=q, planned=n, available=len(family))


def summarize(key, router, data):
    p, m = key
    assert len(data) == len({r["uid"] for r in data}) == {"etp": 242, "strict": 447, "toolsandbox": 73}[p]
    if p == "strict":
        assert Counter(r["source_id"] for r in data) == {
            x["id"]: x["points"] for x in read(Path("manifests/apibank_jev_s42.json"))["episodes"]}
    summary = dict(protocol=p, method=m, router=router, n=len(data),
                   clusters=len({r["source_id"] for r in data}), passed=sum(r["quality"] for r in data))
    for metric in METRICS:
        vals = [r[metric] for r in data if r[metric] is not None]
        summary[metric+"_n"] = len(vals)
        summary[metric] = mean(vals) if len(vals) == len(data) else None
    for k in data[0]:
        if k.endswith(("_num", "_den")):
            summary[k] = sum(r[k] for r in data)
    return summary


def legacy(matrix):
    # Reference only. Never substitute a previous dialogue protocol for an absent cell.
    old = defaultdict(list)
    for row in csvrows(REPORTS/"toolsandbox_sr_v21/pretest/inventory.csv"):
        if row["cohort"] == "historical" and row["method"].startswith("M1_"):
            router = row["method"][3:]
            old[router].append(dict(uid=row["task"], source_id=VARIANTS.sub("", row["task"]),
                                    quality=int(row["etp_before"])))
    for cell in matrix:
        if cell["benchmark"] == "ToolSandbox" and cell["method"] == "M1":
            arm = old[cell["router"]]
            assert len(arm) == 73 and sum(x["quality"] for x in arm) == int(cell["historical_passed"])
    pairs = []
    for left, right in combinations(ROUTERS, 2):
        result = paired(old[left], old[right], "quality", strict=True)
        pairs.append(dict(left=left, right=right, **result))
    for item, q in zip(pairs, holm([x["p"] for x in pairs])):
        item["p_holm"] = q
    save("historical_m1_only.csv", pairs)


def sensitivity(arms):
    results = []
    for n in (1, 5):
        omitted = {f"L3-{i}" for i in range(115, 115+n)}
        for (p, m), cells in arms.items():
            if p != "etp":
                continue
            models = {r: [dict(uid=x["uid"], source_id=x["source_id"], quality=x["quality"],
                              **{k: None for k in METRICS[1:]}) for x in data if x["uid"] not in omitted]
                      for r,data in cells.items()}
            for item in comparisons((p,m), models):
                results.append(dict(**item, omitted=" ".join(sorted(omitted)),
                                    left_pass=sum(x["quality"] for x in models[item["left"]]),
                                    right_pass=sum(x["quality"] for x in models[item["right"]])))
    save("sensitivity.csv", results)


def account_m1():
    folder = RUNS/"litemas_v2_1/ts_m1_rq2_s42"
    status = read(folder/"available_summary.json")
    assert status["complete"] == 146 and status["unstarted"] == 138
    assert not status["pending"] and not status["halt"] and status["cap"] == .94
    assert set(status["blocked"]) == {"jev", "gemini"}
    episodes = csvrows(OUT/"m1/partial_episodes.csv")
    assert len(episodes) == len({r["sha"] for r in episodes}) == 146
    assert {r["sha"] for r in episodes if r["review"]} == {r["sha"] for r in csvrows(OUT/"m1/screen.csv")}
    with closing(sqlite3.connect(folder.resolve().joinpath("billing.sqlite").as_uri()+"?mode=ro",
                                 uri=True)) as db:
        billed = db.execute("select folder,model,status,cost,rid from calls").fetchall()
    ok = [r for r in billed if r[2] == 200]
    assert {r[0] for r in ok} == {r["episode"] for r in episodes}
    assert all(r[-1] for r in ok) and len({r[-1] for r in ok}) == len(ok)
    refused = [r for r in billed if r[2] == 403]
    assert len(ok) + len(refused) == len(billed) == status["attempts"]
    assert all(r[3] == 0 and not r[4] for r in refused)
    amount = math.fsum(x[3] for x in ok)
    assert math.isclose(amount, status["paid_usd"]) and amount <= status["cap"]
    assert math.isclose(amount, math.fsum(float(r["paid_usd"]) for r in episodes))
    by_model = Counter((r[1], r[2]) for r in billed)
    save("m1/billing.csv", [dict(model=m, http=code, requests=count,
                                 usd=math.fsum(r[3] for r in billed if r[1:3] == (m,code)))
                            for (m,code),count in sorted(by_model.items())])


def main(include_m1, reuse):
    if not __debug__:
        raise RuntimeError("Assertions required")
    OUT.mkdir(exist_ok=True, parents=True)
    matrix = csvrows(REPORTS/"skill_paper_s42/matrix.csv")
    skill = read(OUT/"skill_audit.json")
    summary = read(BANK/"skillorchestra_ds_80_v1/etp_results/summary.json")
    skill_cell, = [x for x in matrix if x["benchmark"] == "API-Bank" and x["method"] == "SkillOrchestra"]
    assert skill["etp"]["passed"] == summary["passed"] and skill["etp"]["units"] == summary["n"] == 242
    skill_cell.update(status="provisional", passed=summary["passed"], rate=summary["accuracy"],
                      source="skillorchestra_ds_80_v1", tokens_mean=summary["mean_tokens"],
                      seconds_mean=summary["mean_seconds"])
    cache = OUT/"api_verified.json"
    if reuse:
        units = json.loads(check(cache, (OUT/"api_verified.sha256").read_text().strip()))
    else:
        units = list(bank_units())
        cache.write_bytes(json.dumps(units, separators=(",", ":")).encode())
        (OUT/"api_verified.sha256").write_text(hashlib.sha256(cache.read_bytes()).hexdigest())
    units += list(ts_units(include_m1))
    legacy(matrix)
    if include_m1:
        account_m1()
        import ts_review1_packets as packets
        from unittest.mock import patch
        with patch.multiple(packets, REPORT=OUT/"m1", SOURCE=RUNS/"litemas_v2_1/ts_m1_rq2_s42"):
            packets.export("partial_")
        for cell in matrix:
            if cell["benchmark"]=="ToolSandbox" and cell["method"]=="M1" and cell["router"] in ("jev","gemini"):
                cell.update(status="blocked", source="HTTP 403 region")
    arms = defaultdict(lambda: defaultdict(list))
    strata = defaultdict(list)
    for r in units:
        key = r["protocol"], r["method"]
        arms[key][r["router"]].append(r)
        strata[(*key, r["router"], "group", r["group"])].append(r["quality"])
        if key[0] == "etp":
            strata[(*key, r["router"], "level", r["uid"][:2])].append(r["quality"])
    assert len(arms) == (9 if include_m1 else 8)
    summaries, pairs = [], []
    for key, models in sorted(arms.items()):
        p, m = key
        for router, data in models.items():
            s = summarize(key, router, data)
            cell, = [c for c in matrix if c["method"] == m and c["router"] == router and
                     ("toolsandbox" if c["benchmark"] == "ToolSandbox" else c["protocol"]) == p]
            if p == "toolsandbox" and m == "M1":
                cell.update(status="provisional", passed=s["passed"], rate=s["quality"],
                            similarity=s["similarity"], source="ts_m1_rq2_s42")
            assert int(cell["passed"]) == s["passed"], (key, router)
            for field, metric in [("tokens_mean","tokens"), ("seconds_mean","seconds"),
                                  ("paid_usd_total","paid_usd")]:
                if s[metric] is not None:
                    cell[field] = s[metric] * (s["n"] if metric == "paid_usd" else 1)
            summaries.append(dict(**s, status=cell["status"]))
        print(p, m, len(models), flush=True)
        pairs.extend(comparisons(key, models))
    save("units.csv", units)
    save("models.csv", summaries)
    save("pairs.csv", pairs)
    save("matrix.csv", matrix)
    sensitivity(arms)
    save("groups.csv", [dict(protocol=p, method=m, router=r, dimension=d, group=g,
                             n=len(v), passed=sum(v), rate=mean(v))
                        for (p,m,r,d,g),v in sorted(strata.items())])
    print(len(units), "units", len(summaries), "cells", len(pairs), "comparisons")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--without-m1-ts", action="store_true")
    parser.add_argument("--reuse-verified-bank", action="store_true")
    args = parser.parse_args()
    main(not args.without_m1_ts, args.reuse_verified_bank)
