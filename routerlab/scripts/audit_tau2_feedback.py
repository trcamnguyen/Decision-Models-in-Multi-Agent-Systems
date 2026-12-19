"""Offline audit. Matched next-action replay and native conversations stay separate."""
import json
from collections import Counter
import audit_tau2_jev_litemas as audit

BASE = audit.OUT
OUT = BASE.parent / "jev-feedback-qwen35-2b-s42"
read = audit.read


def report_replay():
    protocol = read(OUT/"pairs_protocol.json")
    assert audit.digest(BASE/"protocol.json") == protocol["original"]
    for eid, digest in protocol["archive"].items():
        assert audit.digest(BASE/"dual"/eid/"trajectory.json") == digest
    archived = read(BASE/"protocol.json")["sources"]["src/routerlab/tau2_jev_litemas.py"]
    if (OUT/"reference"/"tau2_jev_litemas.py").exists():
        assert audit.digest(OUT/"reference"/"tau2_jev_litemas.py") == archived
    writes = set(read(BASE/"protocol.json")["writes"])
    rows = read(OUT/"pairs_summary.json")
    seen = set()
    unique = []
    tasks = {}
    for r in rows:
        eid = r["id"]
        trace = read(BASE/"dual"/eid/"trajectory.json")
        prev = trace["routes"][r["source"]-1]
        assert prev["outcome"] == "withdrawn" and prev["at"] == r["at"]
        calls = prev["screen"]["state"]["unexecuted_proposal"]["calls"]
        for arm in ("before", "after"):
            reply = read(OUT/"pairs"/f"{eid}-{r['source']}"/(arm+".json"))
            raw = reply["raw_data"]
            assert raw["model"] == protocol["model"]
            assert raw["usage"]["total_tokens"] == r[arm+"_tokens"]
            proposal = [dict(name=c["name"], args=c["arguments"]) for c in reply.get("tool_calls") or []]
            if not proposal:
                expected = "text" if reply.get("content") else "empty"
            elif proposal == calls:
                expected = "identical"
            else:
                expected = "changed_write" if any(c["name"] in writes for c in proposal) else "read"
            assert r[arm] == expected
        key = eid, r["at"], json.dumps(calls, sort_keys=True)
        if key not in seen:
            seen.add(key)
            unique.append(r)
        tasks.setdefault(eid, []).append(r)
    assert len(rows) == len({(r["id"],r["source"]) for r in rows}) == 59 and len(tasks) == 7
    result = {}
    for name, group in [*tasks.items(), ("first", unique), ("all", rows)]:
        result[name] = dict(n=len(group),
            transitions=dict(Counter(r["before"]+"->"+r["after"] for r in group)),
            before_tokens=sum(r["before_tokens"] for r in group),
            after_tokens=sum(r["after_tokens"] for r in group))
    return result


def events(t, updated):
    replies = iter(m for m in t["simulation"]["messages"] if m["role"] == "assistant"
                   and (m.get("raw_data") or m.get("tool_calls")))
    routes = t["routes"]
    names = {c["id"]: c["name"] for c in t["dispatches"]}
    actions = []
    for r in routes:
        msg = None
        if r["choice"] != "STOP":
            msg = r.get("proposal")
            if r.get("outcome") in (None, "executed"):
                public = next(replies)
                if msg:
                    assert public["tool_calls"][0]["id"] == msg["tool_calls"][0]["id"]
                else:
                    msg = public
        actions.append(msg)
    assert not list(replies)
    rows = []
    for i, (prev, nxt) in enumerate(zip(routes, routes[1:]), 1):
        kind = prev.get("outcome")
        if kind not in ("returned", "withdrawn"):
            continue
        eligible = prev["at"] == nxt["at"] and prev["choice"] == nxt["choice"]
        expected = eligible and (updated or kind == "returned")
        received = nxt.get("received")
        assert bool(received) == expected
        if not eligible:
            continue
        source = "repair_of" if kind == "returned" else "withdrawal_of"
        proposal = prev["screen"]["state"]["unexecuted_proposal"]
        if received:
            assert received == dict(proposal=proposal, **prev["review"]) and nxt[source] == i
        reply = actions[i]
        calls = [dict(name=names.get(c["id"], c["name"]), args=c["arguments"])
                 for c in reply.get("tool_calls") or []]
        if not calls:
            action = "text" if reply.get("content") else "empty"
        elif calls == proposal["calls"]:
            action = "identical"
        elif "proposal" in nxt:
            action = "changed_write"
        else:
            action = "read"
        rows.append(dict(source=i, kind=kind, at=prev["at"], received=bool(received),
                         action=action, tokens=reply["raw_data"]["usage"]["total_tokens"]))
    return rows


def report_native():
    results = {}
    ids = read(OUT/"protocol.json")["selection"]
    assert set(ids) == {"airline-021", "telecom-035", "retail-038"}
    for root, label in ((BASE, "before"), (OUT, "after")):
        audit.ARMS["core"] = root
        for eid in ids:
            folder = root/"dual"/eid
            if not (folder/"result.json").exists():
                continue
            t = read(folder/"trajectory.json")
            details = []
            stat = audit.stat(eid, "core", read(root/"protocol.json"), details)
            rows = events(t, root == OUT)
            results[label+"/"+eid] = dict(stat=stat, events=rows,
                reason=t["simulation"]["termination_reason"],
                revise=sum(r.get("review",{}).get("verdict")=="REVISE" for r in t["routes"]),
                delivered=sum(r["received"] for r in rows),
                reactions=dict(Counter(r["kind"]+"/"+r["action"] for r in rows)))
    return results


if __name__ == "__main__":
    data = {}
    if (OUT/"pairs_summary.json").exists():
        data["pairs"] = report_replay()
        print(json.dumps(data["pairs"], indent=2))
    if (OUT/"protocol.json").exists():
        data["native"] = report_native()
        for k, r in data["native"].items():
            stat = r["stat"]
            print(k, stat["score"], r["reason"], stat["reviews"], r["revise"], r["delivered"],
                  r["reactions"], stat["service_tokens"], round(stat["api_usd"], 6))
    if data:
        (OUT/"audit.json").write_text(json.dumps(data, indent=2), encoding="utf8")
