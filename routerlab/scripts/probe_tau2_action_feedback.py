"""Compare original feedback, independent reconsideration and an actionable end-of-input review."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path

from probe_tau2_feedback import BASE, OUT as PRIOR, history, action, core, s

OUT = BASE.parent / "jev-action-feedback-s42"
ARMS = ("original", "rethink", "action")


def cases():
    profiles = core.base.profiles(s.bundles("dual"))
    for source, directory in (("core", BASE), ("prior", PRIOR)):
        config = s.read(directory/"protocol.json")
        for path in sorted((directory/"dual").glob("*/trajectory.json")):
            t = s.read(path)
            routes = t["routes"]
            if not any(r.get("outcome") == "returned" for r in routes):
                continue
            h = history(t)
            seen = set()
            for i, r in enumerate(routes, 1):
                if r.get("outcome") != "returned":
                    continue
                draft = r["screen"]["state"]["unexecuted_proposal"]
                key = r["at"], json.dumps(draft["calls"], sort_keys=True)
                if key in seen:
                    continue
                seen.add(key)
                record = routes[i]
                assert record["repair_of"] == i and record["at"] == r["at"]
                assert record["received"] == dict(proposal=draft, **r["review"])
                role = r["choice"]
                prompt, tools = profiles[role]
                assert config["profiles"][role] == [prompt, [t.name for t in tools]]
                visible = h[:r["at"]]
                state = r["screen"]["state"]
                assert core.rich.view(visible, role, state["remaining_native_steps"])["public_events"] == state["public_events"]
                yield dict(key=f"{source}-{t['id']}-{i}", source=source, id=t["id"], at=r["at"],
                           route=i, record=record, history=visible, tools=tools, prompt=prompt,
                           digest=s.digest(path))


def process(item, arms=ARMS):
    index, job = item
    row = {k:job[k] for k in ("key","source","id","at","route")}
    record = job["record"]
    shift = index % len(arms)
    for arm in arms[shift:] + arms[:shift]:
        path = OUT/"probe"/job["key"]/(arm+".json")
        messages = core.expert_messages(job["prompt"], job["history"], record, arm)
        if not path.exists():
            reply = core.base.generate(model="openai/"+s.MODEL, tools=list(job["tools"]),
                call_name="agent_response", messages=messages, **s.WORKER)
            s.save(path, reply.model_dump(mode="json"))
        reply = s.read(path)
        raw = reply["raw_data"]
        assert raw["model"] == s.MODEL
        row[arm] = action(reply, record["received"]["proposal"]["calls"])
        row[arm+"_tokens"] = raw["usage"]["total_tokens"]
        row[arm+"_finish"] = raw["choices"][0]["finish_reason"]
    print(row["key"], *(row[a] for a in arms), flush=True)
    return row


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--run",action="store_true")
    parser.add_argument("--prerequisite",action="store_true")
    args = parser.parse_args()
    for path in (s.ROOT/".env",s.ROOT.parent/".env"):
        s.load_dotenv(path,override=False)
    jobs = list(cases())
    assert sum(j["source"] == "core" for j in jobs) == 18
    assert len({j["id"] for j in jobs}) == 10
    arms = ("prerequisite",) if args.prerequisite else ARMS
    prefix = "prerequisite" if args.prerequisite else "probe"
    print(len(jobs), "first repairs", len(arms)*len(jobs), "calls", flush=True)
    if not args.run:
        return
    cfg = dict(sources={Path(p).name:s.digest(Path(p)) for p in (core.__file__,__file__)},
               worker=s.WORKER, model=s.MODEL, arms=list(arms), traces={j["key"]:j["digest"] for j in jobs})
    lock = OUT/(prefix+"_protocol.json")
    if lock.exists() and s.read(lock) != cfg:
        raise ValueError("Changed protocol")
    s.save(lock, cfg)
    rows = [process((0,jobs[0]),arms)]
    with ThreadPoolExecutor(max_workers=4) as pool:
        rows.extend(pool.map(lambda item:process(item,arms),enumerate(jobs[1:],1)))
    s.save(OUT/(prefix+"_results.json"),rows)


if __name__ == "__main__":
    main()
