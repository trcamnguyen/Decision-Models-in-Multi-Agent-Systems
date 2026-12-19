"""Matched next-action replay. No reviewer, simulator or router calls."""
import argparse
import json
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from run_tau2_jev_litemas import OUT as BASE, s, core
from tau2.data_model.message import AssistantMessage, UserMessage, ToolMessage, SystemMessage

OUT = BASE.parent / "jev-feedback-qwen35-2b-s42"
KINDS = {"assistant": AssistantMessage, "user": UserMessage, "tool": ToolMessage}


def history(trace):
    names = {c["id"]: c["name"] for c in trace["dispatches"]}
    visible = []
    for m in trace["simulation"]["messages"]:
        if m.get("requestor") == "user" or (m["role"] == "user" and m.get("tool_calls")):
            continue
        msg = KINDS[m["role"]].model_validate(m)
        if msg.role == "assistant":
            for call in msg.tool_calls or []:
                call.name = names[call.id]
        visible.append(msg)
    return core.base.clean(visible)


def cases():
    config = s.read(BASE / "protocol.json")
    profiles = core.base.profiles(s.bundles("dual"))
    for eid in config["paired"]["order"]:
        trace = s.read(BASE / "dual" / eid / "trajectory.json")
        routes = trace["routes"]
        if not any(r.get("outcome") == "withdrawn" for r in routes):
            continue
        visible = history(trace)
        for i, (r, after) in enumerate(zip(routes, routes[1:]), 1):
            if r.get("outcome") != "withdrawn":
                continue
            role = after["choice"]
            record = dict(choice=role, at=after["at"])
            core.deliver_withdrawal(record, r, i)
            assert record["received"] == after["state"]["last_private_review_of_unexecuted_draft"]
            assert "received" not in after and "repair_of" not in after
            h = visible[:record["at"]]
            assert len(h) == record["at"]
            state = after["state"]
            assert core.rich.view(h, role, state["remaining_native_steps"])["public_events"] == state["public_events"], eid
            prompt, tools = profiles[role]
            assert config["profiles"][role] == [prompt, [t.name for t in tools]]
            old = after["screen"]["state"]["unexecuted_proposal"]["calls"]
            assert record["received"]["proposal"]["calls"] == old
            yield dict(id=eid, source=i, at=r["at"], record=record, h=h, prompt=prompt, tools=tools,
                       control_tokens=after["proposal"]["raw_data"]["usage"]["prompt_tokens"])


def action(reply, old):
    calls = [dict(name=c["name"], args=c["arguments"]) for c in reply.get("tool_calls") or []]
    if calls == old:
        return "identical"
    if not calls:
        return "text" if reply.get("content") else "empty"
    return "changed_write" if any(c["name"] in core.WRITES for c in calls) else "read"


def pair(item):
    index, job = item
    record = job["record"]
    row = {k: job[k] for k in ("id", "source", "at")}
    key = f"{job['id']}-{job['source']}"
    for arm in (("before", "after") if index % 2 == 0 else ("after", "before")):
        prompt = core.expert_prompt(job["prompt"], record if arm == "after" else {})
        assert (core.REPAIR in prompt) == (arm == "after")
        path = OUT / "pairs" / key / (arm + ".json")
        if not path.exists():
            reply = core.base.generate(model="openai/" + s.MODEL, tools=list(job["tools"]),
                call_name="agent_response", messages=[SystemMessage(role="system", content=prompt)]
                + job["h"], **s.WORKER)
            s.save(path, reply.model_dump(mode="json"))
        reply = s.read(path)
        assert reply["raw_data"]["model"] == s.MODEL
        usage = reply["raw_data"]["usage"]
        if arm == "before":
            assert usage["prompt_tokens"] == job["control_tokens"], (key, usage["prompt_tokens"], job["control_tokens"])
        row[arm] = action(reply, record["received"]["proposal"]["calls"])
        row[arm + "_tokens"] = usage["total_tokens"]
    return row


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--run", action="store_true")
    args = parser.parse_args()
    for env in (s.ROOT/".env", s.ROOT.parent/".env"):
        s.load_dotenv(env, override=False)
    jobs = list(cases())
    assert len(jobs) == 59 and len({j["id"] for j in jobs}) == 7
    print("verified", Counter(j["id"] for j in jobs), flush=True)
    if not args.run:
        return
    protocol = dict(sources={Path(p).name: s.digest(Path(p)) for p in (__file__, core.__file__)},
                    model=s.MODEL, config=s.WORKER, original=s.digest(BASE / "protocol.json"),
                    archive={j["id"]: s.digest(BASE/"dual"/j["id"]/"trajectory.json") for j in jobs})
    lock = OUT / "pairs_protocol.json"
    if lock.exists() and s.read(lock) != protocol:
        raise ValueError("Replay protocol changed")
    s.save(lock, protocol)
    rows = [pair((0, jobs[0]))]
    with ThreadPoolExecutor(max_workers=4) as pool:
        for row in pool.map(pair, enumerate(jobs[1:], 1)):
            rows.append(row)
            if len(rows) % 10 == 0:
                print("pairs", len(rows), flush=True)
    s.save(OUT / "pairs_summary.json", rows)
    print(Counter((r["before"], r["after"]) for r in rows))


if __name__ == "__main__":
    main()
