"""M4 validation only. Compose the two experimental adapters in an isolated worker."""
from functools import partial
import json
from . import ts_sr_flat, ts_user_turn
from .litemas_v2 import ROOT, SPEC

VERSION = "ts-sr-flat-turn-v1"
RUN = "ts_combined_validation_s42"
MANIFEST = ROOT / "runs/toolsandbox/native-systems/paired-s42/manifests/validation.json"


def unit(context, task, send, *, scenarios, gates=None):
    ids = {x["task_id"] for x in json.loads(MANIFEST.read_bytes())["episodes"]}
    if (len(ids) != 13 or context.get("task") not in ids or task["task_id"] != context["task"]
            or context.get("method") != "M4" or context.get("benchmark") != "toolsandbox"
            or context.get("router") not in SPEC["routers"] or context.get("seed") != 42
            or context.get("split") != "validation13" or context.get("phase") not in ("offline","pilot")
            or (context["phase"] == "pilot" and context.get("run") != RUN)):
        raise ValueError("Restricted to the combined M4 validation protocol")
    result, ledger, replies = ts_user_turn._with_turns(
        context, task, send, scenarios=scenarios, gates=gates,
        runner=partial(ts_sr_flat._flat_unit, version=VERSION))
    result[0]["dialogue_adapter"] = "ts-user-turn-1"
    return result, ledger, replies
