"""Opt-in v1 adapter. Preserve original API-Bank wire format, metering, and release rules."""
from ..apibank import episode, etp30, progress, validated
from ..decision_models import build_decision_adapter
from .core import Draft, Mode, Session


class Client(episode.EpisodeBackend):
    """Both checkpoint contracts are bound to one configured model, without a default Jev fallback."""
    def __init__(self, meter, router, *, factory=build_decision_adapter):
        self.meter = meter
        self.guard = meter.reserve
        self.events = []
        self.adapters = {contract.name: factory(router, contract=contract)[1]
                         for contract in (episode.ROUTE, episode.SCREEN)}


def observe(state):
    task = state["task"]
    tools = {t["name"]: t["input_parameters"] for t in task["tools"]}
    failed = []
    for action in task["history"]:
        if action.get("exception") and action.get("name") and "arguments" in action:
            text = validated.render(action["name"], action["arguments"])
            failed.append(progress._inspect(text, tools)[0])
    drafts = []
    for d in state["drafts"]:
        sig, args, error = progress._inspect(d["call"], tools)
        name = sig[0] if sig[0] not in ("Finish", "raw") else None
        drafts.append(Draft(d["author"], sig, name, args, error is None, error,
                            sig in failed if name else None))
    return drafts


class Backend:
    def __init__(self, client, mode):
        self.client = client
        self.events = client.events
        self.session = Session(mode)
        self.remaining = etp30.MULTI_LIMIT

    def generate(self, role, prompt, state):
        result = self.client.generate(role, prompt, state)
        self.remaining -= 1
        self.session.reviews += int(role == "review")
        return result

    def decide(self, contract, state):
        stage = contract.name
        actual = {c.name: c for c in (episode.SCREEN, episode.ROUTE)}[stage]
        drafts = observe(state) if self.session.mode == Mode.PROGRESS else []
        revisions = sum(d.get("verdict") == "REVISE" for d in state["drafts"])
        request = self.session.project(stage, state, drafts, self.remaining, revisions)
        index = len(self.events)
        choice = self.client.decide(actual, request)
        self.session.record(stage, request, choice, dict(actual.options), event=index)
        return choice


def run_episode(initial, level, client, mode):
    backend = Backend(client, mode)
    native = "route_only" if backend.session.mode == Mode.ROUTING else "jev"
    result = etp30.run_episode(initial, level, backend, native)
    return dict(result, framework=backend.session.trace())
