"""Read-only baseline verification. No handbook, model credentials or network needed."""
from collections import Counter, deque
from hashlib import sha256
from inspect import getsource
from math import isclose
from pathlib import Path
from unittest.mock import patch
import json

import apibank_dev100 as dev
from routerlab.apibank import skill_grounding as shared, episode, validated

ROOT = Path(__file__).resolve().parents[1]
REPORT = ROOT/"reports/apibank_skillorchestra"
LOCK = REPORT/"single_matched_v1.lock.json"
RUN = ROOT/"runs/apibank/skillorchestra/matched-dev100-s42"


def digest(blob):
    return sha256(blob).hexdigest()


def load(path):
    return json.loads(path.read_bytes())


def require(condition, message):
    if not condition:
        raise ValueError(f"Single matched v1 freeze violation: {message}")


def components():
    # Independent of the handbook and the MAS controller, including future changes to routing.
    funcs = [shared.so.chat, shared.so.call, validated.parse, validated.literal,
             dev.Replay, dev.canon, dev.search, dev.tokens, dev.summarize]
    result = {f.__module__+"."+f.__name__:digest(getsource(f).encode()) for f in funcs}
    result["skill_grounding.py"] = digest(Path(shared.__file__).read_bytes().replace(b"\r\n", b"\n"))
    result["system"] = digest(shared.SYSTEM.encode())
    return result


class Playback:
    def __init__(self, row):
        self.queue = deque(row["events"])
        self.events = []

    def request(self, kind, url, payload):
        e = self.queue.popleft()
        require(kind == e["kind"] == "proposer" and url == shared.so.CHAT, "worker or endpoint")
        require(payload == e["payload"] and e["key"] == episode.fingerprint([kind,url,payload]),
                "model request changed")
        require(payload["model"] == e["model"] == e["response"]["model"], "resolved model")
        self.events.append(e)
        return e["response"]


def verify():
    frozen = load(LOCK)
    require(components() == frozen["components"], "prompt, worker or replay source changed")
    require(digest((RUN/"protocol.json").read_bytes()) == frozen["protocol_sha256"], "protocol")
    proto = load(RUN/"protocol.json")
    require(proto["variant"]=="matched" and proto["worker"]==shared.so.EXPERT==frozen["worker"]
            and proto["actions"]==frozen["actions"]==30 and proto["handbook"] is None, "configuration")
    tasks,banks,fixtures = dev.load()
    require(digest((dev.DATA/"manifest.json").read_bytes())==frozen["manifest_sha256"], "dataset")
    require(set(tasks)==set(frozen["traces"])=={p.stem for p in (RUN/"single").glob("*.json")}
            and len(tasks)==100 and episode.fingerprint(tasks)==proto["inputs"], "task set")
    totals = Counter()
    cost = 0
    with patch.object(episode,"ACTION_LIMIT",30):
        for uid,t in tasks.items():
            raw = (RUN/"single"/(uid+".json")).read_bytes()
            require(digest(raw)==frozen["traces"][uid],uid+" trace hash")
            row=json.loads(raw)
            client=Playback(row)
            result=shared.single(dev.Replay(t,banks.get(str(t["level"]),{}),fixtures[uid]),
                                 t["initial"],"single",None,client)
            require(not client.queue and all(result[k]==row[k] for k in
                    ("initial","steps","answer","stop","generations","dispatches")),uid+" trajectory")
            proxy=dev.summarize(result,fixtures[uid])
            require(row["proxy"]==proxy,uid+" score")
            totals.update(coverage=int(proxy["reference_covered"]),finish=int(proxy["finish"]),
                          both=int(proxy["reference_covered"] and proxy["finish"]),
                          repeat=int(row["stop"]=="repeat"), requests=len(client.events))
            cost+=sum(e["usd"] for e in client.events)
    require(dict(totals)==frozen["results"] and isclose(cost,frozen["usd"],abs_tol=1e-10), "summary")
    return dict(totals,usd=cost)


if __name__=="__main__":
    print(verify())
