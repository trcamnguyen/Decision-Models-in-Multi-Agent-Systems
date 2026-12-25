"""Offline audit of ts-sr-v2.1 validation. No model, scoring or test calls."""
import csv
import hashlib
import json
from pathlib import Path
from collections import Counter, defaultdict

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "runs/litemas_v2_1/ts_m4_validation_s42"
OUT = ROOT / "reports/toolsandbox_sr_v21/pilot"
MANIFEST = ROOT / "runs/toolsandbox/native-systems/paired-s42/manifests/validation.json"


def read(p):
    return json.loads(p.read_bytes())


def lines(p):
    return [json.loads(s) for s in p.read_bytes().splitlines()]


def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def write(name, rows):
    with (OUT / (name + ".csv")).open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)


def show(p):
    return json.dumps([dict(name=x["name"], arguments=x["arguments"]) for x in p["calls"]],
                      ensure_ascii=False) if p["calls"] else p["text"]


def inspect(folder, ctx, *, expected_version="ts-sr-v2.1"):
    hashes = read(folder / "locked.json")
    assert all(sha(folder / k) == h for k, h in hashes.items())
    assert ctx == read(folder / "context.json")
    trace, ev, attempt = [read(folder / f"{k}.json") for k in ("trace", "evaluation", "attempt")]
    assert ctx["task"] == trace["task_id"] == ev["task_id"]
    assert trace["executor_steps"] <= 12 and trace["tool_calls"] <= 16
    fw = trace["framework"]
    assert fw["sr_adapter"] == expected_version
    checks = fw["checks"]
    ledger = attempt["ledger"]
    assert not ledger["failed"] and ledger["context"] == ctx
    used = [a for a in ledger["attempts"] if a["used"]]
    wire = lines(folder / "responses.jsonl")
    assert [x["reply"] for x in wire] == attempt["responses"]
    assert len(used) == len(wire)
    by_role = defaultdict(list)
    for a, x in zip(used, wire):
        r = x["reply"]
        assert a["request_id"] == r["id"]
        by_role[a["role"]].append(r)
    assert len(by_role["expert"]) == len(by_role["screen"]) == len(checks)
    reviews = iter(by_role["review"])
    route_roles = {"next_toolsandbox_action", "next_action"}
    index = -1
    steps = []
    for a in used:
        if a["role"] in route_roles:
            index += 1
        if a["role"] == "expert":
            steps.append(index)
    trajectory = trace["trajectory"]
    errors = [a["executor_error"] for a in trajectory if "executor_error" in a]
    common = dict(episode=folder.name, router=ctx["router"], task=ctx["task"])
    counts = Counter()
    rows = []
    unpaired = []
    for i, c in enumerate(checks):
        step = steps[i]
        assert step >= 0 and trajectory[step]["action"] == c["proposal"]["author"], (folder, i, step)
        if "review_raw" in c:
            review = next(reviews)
            assert review["choices"][0]["message"]["content"].strip() == c["review_raw"].strip()
            counts["reviews"] += 1
            v = json.loads(c["review_raw"])
            if v.get("verdict") not in ("ACCEPT", "REVISE"):
                counts["invalid_verdict"] += 1
                unpaired.append(dict(**common, index=i, reason="invalid_verdict", raw=c["review_raw"]))
            if v.get("verdict") == "REVISE":
                counts["revise"] += 1
                if i + 1 == len(checks):
                    assert trace["termination_reason"] == "revision_limit"
                    counts["no_revision_left"] += 1
                    unpaired.append(dict(**common, index=i, reason="revision_limit", raw=c["review_raw"]))
                else:
                    assert "sr_raw" in checks[i+1]
        if "sr_raw" not in c:
            continue
        prev = checks[i-1]
        v = json.loads(prev["review_raw"])
        assert i and v["verdict"] == "REVISE" and step == steps[i-1]
        assert prev["proposal"]["author"] == c["proposal"]["author"]
        reply = by_role["expert"][i]
        raw = reply["choices"][0]
        assert raw["message"]["content"].strip() == c["sr_raw"].strip()
        verdict = c["choice"]
        if verdict == "ESCALATE":
            verdict = json.loads(c["review_raw"]).get("verdict", "invalid_verdict")
        released = verdict in ("PASS", "ACCEPT") and not c["sr_error"]
        executor = trajectory[step].get("executor") or {}
        artifact = executor.get("artifact") or {}
        p = c["proposal"]
        status = ""
        if c["sr_error"]:
            kind = "incomplete"
        elif p["calls"]:
            kind = "batch"
        else:
            try:
                status = json.loads(p["text"]).get("status", "")
            except (ValueError, AttributeError):
                pass
            kind = "question" if status == "needs_input" else "report"
        effect = "withheld"
        if released:
            effect = "unconfirmed"
            if p["calls"]:
                calls = [(a["name"], a["arguments"]) for a in p["calls"]]
                events = executor.get("tool_calls", [])
                actual = [(a.get("agent_facing_tool", a["tool"]), a["arguments"]) for a in events]
                if any(actual[j:j+len(calls)] == calls for j in range(len(actual))):
                    effect = "matching_batch_in_step"
            elif executor.get("raw_output") == p["text"]:
                effect = artifact.get("outcome_check") or artifact.get("task_outcome") or "parsed"
        counts["sr"] += 1
        counts["rejected"] += int(bool(c["sr_error"]))
        rows.append(dict(key=f"{folder.name[:2]}.{i-1}", **common, step=step, role=p["author"],
                         before=show(prev["proposal"]), feedback=v["feedback"], after=show(p),
                         kind=kind, status=status, schema_match=c["sr_schema_match"],
                         error=c["sr_error"], decision=verdict, released=released, observed=effect,
                         delivery=executor.get("message_delivery") if released and not p["calls"] else "",
                         finish=raw["finish_reason"], provider=reply.get("provider"),
                         output_tokens=reply["usage"].get("completion_tokens"),
                         feedback_index=i-1, repair_index=i))
    assert next(reviews, None) is None
    assert counts["sr"] == fw["sr_requests"] == counts["revise"] - counts["no_revision_left"]
    return dict(**common, **{k: counts[k] for k in (
        "reviews","revise","no_revision_left","sr","rejected","invalid_verdict")},
        termination=trace["termination_reason"], error=errors[0]["message"] if errors else "",
        final_emitted=trace["finalization"].get("response_emitted"),
        similarity=ev["metrics"]["similarity"], steps=trace["executor_steps"], tools=trace["tool_calls"],
        calls=len(used), reused_writes=trace["diagnostics"]["reused_writes"],
        trace_sha256=hashes["trace.json"]), rows, unpaired


def audit(partial=False):
    meta = read(SRC / "protocol.json")
    assert meta["files"][MANIFEST.name] == sha(MANIFEST)
    assert meta["files"]["ts_sr_adapter.py"] == sha(ROOT/"src/routerlab/ts_sr_adapter.py")
    pairs = {(r["task_id"], m) for r in read(MANIFEST)["episodes"]
             for m in ("jev", "nemotron", "gemini", "deepseek")}
    assert len(meta["queue"]) == len(pairs) == 52
    assert {(c["task"], c["router"]) for c in meta["queue"]} == pairs
    episodes, repairs, unpaired = [], [], []
    for i, ctx in enumerate(meta["queue"], 1):
        folder = SRC / f"{i:02d}_{ctx['router']}"
        if partial and not (folder / "locked.json").exists():
            continue
        ep, rows, other = inspect(folder, ctx)
        episodes.append(ep)
        repairs.extend(rows)
        unpaired.extend(other)
    if partial:
        return episodes, repairs
    with (OUT/"assessment.csv").open(encoding="utf-8-sig") as f:
        labels = list(csv.DictReader(f))
    by_key = {x["key"]:x for x in labels}
    assert len(by_key) == len(labels) == len(repairs)
    for r in repairs:
        label = by_key[r["key"]]
        assert label["rating"] in ("F","P","N","U") and label["reason"]
        r.update(label)
    billing = lines(SRC / "billing.jsonl")
    assert len(billing) % 2 == 0
    assert all(a["request"] == b["request"] and b["cost"] >= 0
               for a, b in zip(billing[::2], billing[1::2]))
    paid = sum(x["cost"] for x in billing[1::2])
    summary = read(SRC / "summary.json")
    assert summary["episodes"] == len(episodes) and summary["sr"] == len(repairs)
    assert abs(paid-summary["paid_usd"]) < 1e-9 and paid <= meta["cap"]
    assert sum(x["calls"] for x in episodes) == sum(b["status"] == 200 for b in billing[1::2])
    for ep in episodes:
        charges = [b for a,b in zip(billing[::2],billing[1::2]) if a["folder"] == ep["episode"]]
        wire = lines(SRC / ep["episode"] / "responses.jsonl")
        assert [(b["request"],b["rid"]) for b in charges if b["status"] == 200] == [
            (x["request"],x["reply"]["id"]) for x in wire]
        ep["paid_usd"] = sum(x["cost"] for x in charges)
        scores = Counter(r["rating"] for r in repairs if r["episode"] == ep["episode"])
        for k in "FPNU":
            ep[k] = scores[k]
    assert abs(sum(ep["paid_usd"] for ep in episodes)-paid) < 1e-9
    write("episodes", episodes)
    write("repairs", repairs)
    write("unpaired", unpaired)
    print(summary, Counter(x["rating"] for x in repairs))
    return episodes, repairs


if __name__ == "__main__":
    audit()
