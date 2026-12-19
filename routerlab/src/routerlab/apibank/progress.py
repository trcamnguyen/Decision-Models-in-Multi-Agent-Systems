"""Opt-in decision features and one-decision masks for the frozen LiteMAS loop."""
from copy import copy
from dataclasses import replace
from decimal import Decimal, InvalidOperation
import json

from . import episode, etp30
from .backend import Backend
from .validated import parse, render, typed

METHODS = ("jev", "jev_progress", "jev_progress_mask")


def _value(value, kind):
    """Normalize numeric representations only when the visible schema says numeric."""
    if kind in ("int", "integer", "number", "float"):
        n = Decimal(str(value))
        if not n.is_finite() or (kind in ("int", "integer") and n != n.to_integral_value()):
            raise ValueError("Invalid number")
        return ("number", n)
    if kind in ("str", "string", "date", "datetime", "bool", "list", "list(str)"):
        typed(value, {"string":"str", "date":"str", "datetime":"str"}.get(kind, kind))
    return ("literal", json.dumps(value, sort_keys=True, ensure_ascii=False, allow_nan=False))


def _inspect(raw, tools):
    """Return comparable signature, arguments, structural error. Never execute drafts."""
    try:
        name, args = parse(raw.strip())
    except ValueError:
        return ("raw", raw.strip()), {}, "format"
    if name == "Finish":
        valid = set(args) == {"answer"} and isinstance(args["answer"], str) and args["answer"].strip()
        return (name, raw.strip()), args, None if valid else "invalid_finish"
    schema = tools.get(name)
    error = None
    if schema is None:
        error = "unavailable_tool"
        schema = {}
    elif args.keys() - schema.keys():
        error = "unexpected_argument"
    elif any(k not in args and p.get("required") is True for k,p in schema.items()):
        error = "missing_argument"
    normalized = {}
    for k,v in args.items():
        try:
            normalized[k] = _value(v, schema.get(k, {}).get("type"))
        except (ValueError, InvalidOperation, OverflowError):
            error = error or "invalid_type"
            normalized[k] = ("invalid", repr(v))
    return (name, normalized), normalized, error


def _streak(values):
    n = 0
    for value in reversed(values):
        if value != values[-1]:
            break
        n += 1
    return n


def features(state, remaining, reviews):
    task, drafts = state["task"], state["drafts"]
    tools = {t["name"]:t["input_parameters"] for t in task["tools"]}
    inspected = [_inspect(d["call"], tools) for d in drafts]
    sig, args, error = inspected[-1]
    changed = None
    if len(drafts)>1 and inspected[-2][0][0] == sig[0] and sig[0] not in ("raw", "Finish"):
        prev = inspected[-2][1]
        changed = sum(prev.get(k) != args.get(k) for k in prev.keys() | args.keys())
    failed = False
    for ev in task["history"]:
        if ev.get("exception") and ev.get("name")==sig[0] and "arguments" in ev:
            raw = render(ev["name"], ev["arguments"])
            if _inspect(raw, tools)[0] == sig:
                failed = True
    return dict(current_expert=drafts[-1]["author"],
                consecutive_same_drafts=_streak([i[0] for i in inspected]),
                consecutive_same_expert=_streak([d["author"] for d in drafts]),
                argument_change_count=changed, schema_valid=error is None,
                error_type=error, previous_execution_failed=failed,
                remaining_task_budget=remaining, previous_review_count=reviews,
                revision_count=sum(d.get("verdict")=="REVISE" for d in drafts))


def route_options(drafts, progress):
    """Both drafts must have passed screening. Never force STOP or a particular expert."""
    if not (len(drafts)>=2 and all(d.get("released") for d in drafts[-2:])
            and progress["consecutive_same_drafts"]>=2
            and progress["consecutive_same_expert"]>=2):
        return episode.ROUTE.options
    excluded = {progress["current_expert"]}
    if not progress["schema_valid"]:
        excluded.add("STOP")
    return tuple(opt for opt in episode.ROUTE.options if opt[0] not in excluded)


class ProgressBackend:
    """One wrapper per episode. The frozen workflow keeps its own generation counter."""
    def __init__(self, backend, masked):
        self.backend = backend
        self.events = backend.events
        self.masked = masked
        self.remaining = etp30.MULTI_LIMIT
        self.reviews = 0
        self.decisions = []

    def generate(self, role, prompt, state):
        if self.remaining <= 0:
            raise RuntimeError("Generation budget exhausted")
        result = self.backend.generate(role,prompt,state)
        self.remaining -= 1
        self.reviews += int(role=="review")
        return result

    def decide(self, contract, state):
        progress = features(state, self.remaining, self.reviews)
        if contract.name == episode.SCREEN.name:
            base = episode.SCREEN
            options = base.options
        elif contract.name == episode.ROUTE.name:
            base = episode.ROUTE
            options = route_options(state["drafts"], progress) if self.masked else base.options
        else:
            raise ValueError(contract.name)
        actual = replace(base, options=options)
        evidence = dict(state, progress=progress)
        before = len(self.events)
        if isinstance(self.backend, episode.EpisodeBackend):
            # EpisodeBackend.decide normally resets the question to the fixed contract.
            # A per-call copy retains the real meter, transport, model and event log.
            client = copy(self.backend)
            adapter = copy(client.adapters[actual.name])
            adapter.contract = actual
            client.adapters = {actual.name: adapter}
            choice = Backend.decide(client, actual, client.adapt(evidence))
        else:
            choice = self.backend.decide(actual, evidence)
        if choice not in dict(options):
            raise ValueError("Decision outside the active action space")
        self.decisions.append(dict(event=before, kind=contract.name, choice=choice,
                                   options=list(dict(options)), masked=options!=base.options,
                                   progress=progress))
        return choice


def run_episode(initial, level, backend, method):
    if method not in METHODS:
        raise ValueError(method)
    if method == "jev":
        return etp30.run_episode(initial, level, backend, "jev")
    policy = ProgressBackend(backend, method=="jev_progress_mask")
    result = etp30.run_episode(initial, level, policy, "jev")
    return dict(result, decisions=policy.decisions)
