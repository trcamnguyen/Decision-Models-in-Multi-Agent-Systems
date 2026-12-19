"""Offline protocol audit. Feed recorded outputs, never synthesize new model decisions."""
import json
from collections import Counter
from hashlib import sha256
from pathlib import Path
from unittest.mock import patch

import apibank_dev100 as dev
from routerlab.litemas import apibank
from routerlab.apibank import episode

ROOT = Path(__file__).resolve().parents[1]


class Replay:
    def __init__(self, events, counts):
        self.events = []
        self.source = events
        self.counts = counts

    def next(self, role, state):
        e = self.source[len(self.events)]
        assert e["kind"] == role
        original = e["state"]
        if "progress" in state and state["progress"]["previous_execution_failed"] is None:
            assert original["progress"]["previous_execution_failed"] is False
            state = dict(state,progress=dict(state["progress"],previous_execution_failed=False))
            self.counts["false_to_unknown"] += 1
        assert state == original, (self.counts, role, len(self.events))
        self.events.append(e)
        return e

    def generate(self, role, prompt, state):
        assert "progress" not in state
        return self.next(role,episode.EpisodeBackend.adapt(state))["raw"]

    def decide(self, contract, state):
        self.counts["decisions"] += 1
        return self.next(contract.name,episode.EpisodeBackend.adapt(state))["choice"]


def check():
    if not __debug__:
        raise RuntimeError("Enable assertions")
    run = ROOT/"runs/apibank/dev100_nemotron_v1"
    lock = json.loads((ROOT/"reports/apibank/nemotron_train100/locked.json").read_bytes())
    tasks, banks, fixtures = dev.load()
    for key, mode in [("jev","litemas"),("jev_progress","litemas_progress")]:
        counts = Counter()
        for uid, task in tasks.items():
            raw = (run/key/(uid+".json")).read_bytes()
            assert sha256(raw).hexdigest()==lock["traces"][key][uid]
            original = json.loads(raw)
            client = Replay(original["events"],counts)
            env = dev.Replay(task,banks.get(str(task["level"]),{}),fixtures[uid])
            with patch.object(episode,"Environment",return_value=env):
                result = apibank.run_episode(task["initial"],task["level"],client,mode)
            assert len(client.events)==len(client.source)
            for field in ("initial","steps","answer","stop"):
                assert result[field]==original[field], (uid,field)
            assert dev.summarize(result,fixtures[uid])==original["proxy"]
            counts["episodes"]+=1
        print(mode,dict(counts))


if __name__ == "__main__":
    check()
