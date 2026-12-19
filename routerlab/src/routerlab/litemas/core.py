"""Public-state observations. No evaluator, model, benchmark or action-selection rules."""
from dataclasses import dataclass
from enum import Enum
import json
import math

VERSION = "litemas-v1"
MAX_REVISIONS = 2


class Mode(str, Enum):
    ROUTING = "routing_only"
    BASE = "litemas"
    PROGRESS = "litemas_progress"


@dataclass(frozen=True)
class Draft:
    author: str
    signature: tuple
    tool: str | None = None
    arguments: dict | None = None
    valid: bool | None = None
    error: str | None = None
    failed: bool | None = None


def streak(values):
    n = 0
    for value in reversed(values):
        if value != values[-1]:
            break
        n += 1
    return n


def features(drafts, remaining, reviews, revisions):
    current = drafts[-1] if drafts else None
    previous = drafts[-2] if len(drafts) > 1 else None
    changed = None
    if (previous and current.tool and current.tool == previous.tool
            and previous.arguments is not None and current.arguments is not None):
        a, b = previous.arguments, current.arguments
        changed = sum(k not in a or k not in b or a[k] != b[k] for k in a.keys() | b.keys())
    return dict(
        current_expert=current.author if current else None,
        consecutive_same_drafts=streak([d.signature for d in drafts]),
        consecutive_same_expert=streak([d.author for d in drafts]),
        argument_change_count=changed,
        schema_valid=current.valid if current else None,
        error_type=current.error if current else None,
        previous_execution_failed=current.failed if current else None,
        remaining_task_budget=remaining,
        previous_review_count=reviews,
        revision_count=revisions,
    )


class Session:
    """One session per episode. Base and Progress never differ in their legal actions."""
    def __init__(self, mode):
        self._mode = Mode(mode)
        self.events = []
        self.reviews = 0

    @property
    def mode(self):
        return self._mode

    def project(self, stage, state, drafts, remaining, revisions):
        if stage not in ("screen", "next_action") or (stage == "screen" and self.mode == Mode.ROUTING):
            raise ValueError("Unexpected decision checkpoint")
        if "progress" in state:
            raise ValueError("Reserved field progress")
        if self.mode != Mode.PROGRESS:
            return dict(state)
        return dict(state, progress=features(drafts, remaining, self.reviews, revisions))

    def record(self, stage, request, choice, options, **audit):
        if choice not in options:
            raise ValueError("Decision outside legal options")
        self.events.append(dict(stage=stage, choice=choice, options=list(options),
                                progress=request.get("progress"), **audit))

    def trace(self):
        return dict(version=VERSION, mode=self.mode.value, reviews=self.reviews, decisions=self.events)


def _value(value, schema):
    kind = schema.get("type")
    if isinstance(kind, list):
        for option in kind:
            try:
                return _value(value, dict(schema, type=option))
            except ValueError:
                pass
        raise ValueError("Invalid type")
    if kind in ("integer", "number"):
        if type(value) not in (int, float) or not math.isfinite(value):
            raise ValueError("Invalid numeric input")
        if kind == "integer" and value != int(value):
            raise ValueError("Not an integer")
        return ("numeric", value)
    types = {"string": str, "boolean": bool, "object": dict, "array": list, "null": type(None)}
    if kind in types and type(value) is not types[kind]:
        raise ValueError("Wrong JSON type")
    return ("literal", json.dumps(value, sort_keys=True, ensure_ascii=False, allow_nan=False))


def _inspect(call, schemas):
    name = call.get("name")
    args = call.get("arguments", call.get("args"))
    if not isinstance(name, str) or not name or not isinstance(args, dict):
        return ("invalid", json.dumps(call, sort_keys=True)), None, "format"
    schema = schemas.get(name, {})
    props = schema.get("properties", {})
    error = None
    if name not in schemas:
        error = "unavailable_tool"
    elif schema.get("additionalProperties") is False and args.keys() - props.keys():
        error = "unexpected_argument"
    elif set(schema.get("required", [])) - args.keys():
        error = "missing_argument"
    normalized = {}
    for k, v in args.items():
        try:
            normalized[k] = _value(v, props.get(k, {}))
        except (ValueError, OverflowError):
            normalized[k] = ("invalid", repr(v))
            error = error or "invalid_type"
    return (name, normalized), normalized, error


def native_draft(author, calls, schemas, failures, *, text=""):
    """Public OpenAI tool schemas. A batch has one ordered signature and no scalar key delta."""
    if not calls:
        return Draft(author, ("text", text))
    items = [_inspect(call, schemas) for call in calls]
    signatures = tuple(row[0] for row in items)
    errors = [row[2] for row in items if row[2]]
    failed = None
    if failures is not None and all(row[1] is not None for row in items):
        failed = any(_inspect(f, schemas)[0] in signatures for f in failures)
    return Draft(author, signatures, signatures[0][0] if len(items)==1 else None,
                 items[0][1] if len(items)==1 else None, not errors, errors[0] if errors else None, failed)


def parameters(tools):
    return {t["function"]["name"]: t["function"]["parameters"] for t in tools}
