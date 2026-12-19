"""Optional router state for internal results that the customer has not seen."""
from . import tau2_jev_litemas as core


def after_write(view):
    events = view["public_events"]
    return (len(events) >= 2 and events[-1]["source"] == "tool" and
            any(c["name"] in core.WRITES for c in events[-2].get("calls", [])))


def annotate(view):
    if after_write(view):
        view["delivery"] = (
            "Only the service team has seen this tool response. The customer has not been "
            "told the outcome or any next steps. STOP sends nothing. If a response, recovery "
            "or verification remains due, select the expert to handle it before closing.")


class RouteAdapter:
    def __init__(self, adapter):
        self.adapter = adapter

    def decide(self, view):
        # Each route gets a fresh view. The dispatched state is recorded in the trace.
        annotate(view)
        return self.adapter.decide(view)


def attach(obj, bundle):
    obj = core.attach(obj, bundle, revision_mode="prerequisite")
    obj.agent.adapter = RouteAdapter(obj.agent.adapter)
    return obj
