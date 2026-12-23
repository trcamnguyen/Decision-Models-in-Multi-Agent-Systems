"""Structured regeneration of one rejected API-Bank action (episode or next call)."""
import json
import keyword

from .validated import parse

REPAIR = (
    " Your only job now is to repair the rejected, unexecuted draft. The reviewer has "
    "decided REVISE. Apply the reviewer's correction now. Do not reconsider the verdict "
    "or repeat the rejected operation unchanged. Keep correct details. Resolve parameters "
    "from the user's request, visible schemas and observations. When a sequence is given, "
    "output ONLY the first pending action. Keep the original task and output protocol."
)
COMMON = (
    " For this repair, output exactly one JSON object without markdown or explanation."
    " Use the integer action_id from action_names (zero-based list index)."
    " Use actual schema keys and typed JSON values. Use {} for no arguments."
    " Do not wrap a call in a string. Do not execute anything."
)
STRUCTURED = (
    ' Regenerate the entire corrected action. Return {"action_id":integer,"arguments":object}.'
    ' To finish, use the Finish id with arguments {"answer":string}.'
)


def names(state, *, strict):
    ids = [t["name"] for t in state["task"]["tools"]] + ([] if strict else ["Finish"])
    if len(set(ids)) != len(ids):
        raise ValueError("duplicate name")
    return ids


def unique(pairs):
    if len(dict(pairs)) != len(pairs):
        raise ValueError("duplicate key")
    return dict(pairs)


def check(ok):
    if not ok:
        raise ValueError("invalid structured action")


def decode(state, raw, *, strict):
    """Resolve the model's action ID only against the visible list."""
    obj = json.loads(raw, object_pairs_hook=unique, parse_constant=lambda _: check(False))
    check(isinstance(obj, dict) and set(obj) == {"action_id", "arguments"})
    idx, args = obj["action_id"], obj["arguments"]
    ids = names(state, strict=strict)
    check(type(idx) is int and 0 <= idx < len(ids) and isinstance(args, dict))
    return ids[idx], args


def render(name, args):
    """Do not infer missing arguments or change the model's values."""
    check(name.isidentifier() and not keyword.iskeyword(name))
    check(all(k.isidentifier() and not keyword.iskeyword(k) for k in args))
    json.dumps(args, allow_nan=False)
    raw = "[" + name + "(" + ", ".join(k+"="+repr(v) for k,v in args.items()) + ")]"
    check(parse(raw) == (name, args))
    return raw
