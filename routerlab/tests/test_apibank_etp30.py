"""Offline boundary checks for the opt-in episode policy."""
import pytest
from routerlab.apibank import episode, etp30


class Environment:
    def __init__(self, level, initial):
        self.answer = None
        self.history = []

    def view(self):
        return {"actions_remaining": 10 - len(self.history)}

    def act(self, call):
        self.history.append(call)
        if call == "[Finish(answer='ok')]":
            self.answer = "ok"
        return {"call": call}


class Backend:
    def __init__(self, finish=False):
        self.events = []
        self.finish = finish
        self.calls = []

    def generate(self, role, prompt, state):
        self.events.append(role)
        self.calls.append((role, state["remaining_generations"]))
        if role == "review":
            return '{"verdict":"ACCEPT"}'
        if self.finish and len(self.calls) == 30:
            return "[Finish(answer='ok')]"
        return f"[Read(i={len(self.calls)})]"

    def decide(self, contract, state):
        self.events.append(contract.name)
        if contract.name == "screen":
            return "ESCALATE"
        # End the first action early to exercise the partial final budget.
        return "STOP" if state["task"]["actions_remaining"] == 10 else "binder"


@pytest.mark.parametrize("mode,actions,gens,reason", [
    ("single", 10, 10, "limit"), ("fixed", 10, 20, "limit"),
    ("route_only", 6, 30, "generation_limit"), ("jev", 6, 30, "generation_limit"),
])
def test_budget(monkeypatch, mode, actions, gens, reason):
    monkeypatch.setattr(episode, "Environment", Environment)
    backend = Backend()
    result = etp30.run_episode({}, 1, backend, mode)
    assert len(result["steps"]) == actions
    assert len(backend.calls) == gens
    assert result["stop"] == reason
    if mode == "jev":
        assert backend.events.count("review") == 15
    if mode in ("route_only", "jev"):
        assert backend.calls[-1][1] == 1
        assert max(n for _,n in backend.calls) == 6
        assert len(backend.events) > gens
    else:
        original = Backend()
        assert result == episode.run_episode({}, 1, original, mode)
        assert original.calls == backend.calls


def test_finish_on_last_generation(monkeypatch):
    monkeypatch.setattr(episode, "Environment", Environment)
    result = etp30.run_episode({}, 1, Backend(finish=True), "route_only")
    assert result["answer"] == "ok" and result["stop"] == "delivered"
