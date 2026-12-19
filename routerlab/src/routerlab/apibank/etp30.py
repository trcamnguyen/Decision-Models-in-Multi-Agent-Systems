"""Opt-in API-Bank episode policy. The hashed pilot runner remains unchanged."""
from . import episode, workflow

MULTI_LIMIT = 30
PER_ACTION = 6


class _MeteredBackend:
    """Count generation calls, including reviews. Router decisions are billed separately."""
    def __init__(self, backend):
        self.backend = backend
        self.remaining = MULTI_LIMIT

    def generate(self, role, prompt, state):
        if self.remaining <= 0:
            raise RuntimeError("Generation limit exceeded")
        self.remaining -= 1
        return self.backend.generate(role, prompt, state)

    def decide(self, contract, state):
        return self.backend.decide(contract, state)


def run_episode(initial, level, backend, mode):
    # Preserve all public inputs for the deterministic 1- and 2-generation schedules.
    if mode in ("single", "fixed"):
        return episode.run_episode(initial, level, backend, mode)
    if mode not in ("route_only", "jev"):
        raise ValueError(f"Unsupported workflow: {mode}")
    with episode.LOCK:
        env = episode.Environment(level, initial)
    meter = _MeteredBackend(backend)
    steps = []
    stop = "limit"
    for _ in range(episode.ACTION_LIMIT):
        start = len(backend.events)
        pred = workflow.predict(env.view(), meter, mode, min(PER_ACTION, meter.remaining))
        action = env.act(pred["call"])
        steps.append(dict(prediction=pred, action=action, event_range=[start, len(backend.events)]))
        if env.answer is not None:
            stop = "delivered"
            break
        if not pred["call"]:
            stop = "no_release"
            break
        if not meter.remaining:
            stop = "generation_limit"
            break
        if len(steps) == episode.ACTION_LIMIT:
            break
        if len(steps) >= 3 and all(s["prediction"]["call"] == pred["call"] for s in steps[-3:]):
            stop = "repeat"
            break
    return dict(initial=initial, steps=steps, answer=env.answer, stop=stop)
