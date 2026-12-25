"""Experimental schema projection only. Not the v2.1 pilot or a production default."""
import json
from jsonschema import Draft202012Validator

from . import ts_sr_journal
from .toolsandbox.parsing import OUTCOME_ARTIFACT_SCHEMA


def flat_format(fmt):
    """One native artifact (including needs_input) or the unchanged ordered batch."""
    if fmt.get("json_schema", {}).get("name") != "toolsandbox_sr":
        return fmt
    spec = fmt["json_schema"]
    branches = spec["schema"]["anyOf"]
    if branches[0] != OUTCOME_ARTIFACT_SCHEMA or len(branches) not in (3, 4):
        raise ValueError("Unexpected v2.1 schema")
    batch = [b for b in branches if "actions" in b["properties"]]
    if len(batch) != len(branches)-3:
        raise ValueError("Unexpected batch schema")
    schema = dict(type="object", anyOf=[branches[0], *batch]) if batch else branches[0]
    return dict(fmt, json_schema=dict(spec, schema=schema))


def unit(context, task, send, *, scenarios, gates=None):
    """Opt-in, offline only. Keep actual format compliance separate from compatibility decoding."""
    if context.get("phase") != "offline":
        raise ValueError("Offline experiment only")
    return _flat_unit(context, task, send, scenarios=scenarios, gates=gates)


def _flat_unit(context, task, send, *, scenarios, gates=None, version="ts-sr-flat-offline"):
    schemas = []
    def flat_send(url, body, auth, timeout):
        fmt = body.get("response_format") or {}
        flat = flat_format(fmt)
        if flat is fmt:
            return send(url, body, auth, timeout)
        reply = send(url, dict(body, response_format=flat), auth, timeout)
        schemas.append(flat["json_schema"]["schema"])
        return reply

    result, ledger, replies = ts_sr_journal.unit(context, task, flat_send, scenarios=scenarios, gates=gates)
    fw = result[0]["framework"]
    fw["sr_adapter"] = version
    checks = [c for c in fw["checks"] if "sr_raw" in c]
    if len(checks) != len(schemas):
        raise ValueError("Unmatched repair")
    for check, schema in zip(checks, schemas):
        check["sr_schema_match"] = bool(check["sr_schema_match"] and
            Draft202012Validator(schema).is_valid(json.loads(check["sr_raw"])))
    return result, ledger, replies
