"""Opt-in ToolSandbox M4 SR adapter. One isolated episode per worker process, as in v2."""
import json
from threading import Lock, get_ident
from unittest.mock import patch
from jsonschema import Draft202012Validator

from .litemas_v2 import SPEC, systems
from .litemas_v2 import toolsandbox as v2
from .toolsandbox.parsing import OUTCOME_ARTIFACT_SCHEMA

VERSION = "ts-sr-v2.1"
_ORIGINAL = v2.decode
_BUSY = Lock()
_FIELDS = set(OUTCOME_ARTIFACT_SCHEMA["required"])


def _closed(**properties):
    return dict(type="object", properties=properties, required=list(properties),
                additionalProperties=False)


def output_format(tools, remaining):
    """Constrain the private generation. Local validation remains authoritative."""
    properties = dict(OUTCOME_ARTIFACT_SCHEMA["properties"])
    properties["content"] = properties.pop("message_to_user")
    response = dict(type="string", enum=["response"])
    branches = [
        OUTCOME_ARTIFACT_SCHEMA,
        _closed(type=response, **properties),
        _closed(type=response, content=dict(type="string", pattern=r"^[^{}\[\]\r\n]*\?$")),
    ]
    if tools and remaining > 0:
        actions = [
            _closed(action_id=dict(type="integer", enum=[i]),
                    arguments=tool["function"]["parameters"])
            for i, tool in enumerate(tools)
        ]
        branches.append(_closed(
            type=dict(type="string", enum=["tool_calls"]),
            actions=dict(type="array", minItems=1, maxItems=remaining,
                         items=dict(anyOf=actions))))
    return dict(type="json_schema", json_schema=dict(
        name="toolsandbox_sr", strict=True, schema=dict(type="object", anyOf=branches)))


def decode(raw, tools, remaining, prefix):
    """Only re-encode explicit report fields. Never invent missing metadata."""
    data = json.loads(raw, object_pairs_hook=v2.unique)
    json.dumps(data, allow_nan=False)
    if not isinstance(data, dict):
        raise ValueError("Expected object")
    report = None
    if set(data) == _FIELDS:
        report = data
    elif data.get("type") == "response":
        if set(data) == {"type", "content"} and isinstance(data["content"], dict):
            report = data["content"]
        elif set(data) == (_FIELDS - {"message_to_user"}) | {"type", "content"}:
            report = {k: data["content" if k == "message_to_user" else k]
                      for k in OUTCOME_ARTIFACT_SCHEMA["required"]}
    if report is not None:
        raw = json.dumps(dict(type="response", content=json.dumps(report, ensure_ascii=False)),
                         ensure_ascii=False)
    return _ORIGINAL(raw, tools, remaining, prefix)


def adapt_request(body):
    """Change only the response format on a private REVISE request."""
    messages = body.get("messages") or []
    if (body.get("model") != SPEC["expert"] or not messages
            or messages[-1].get("role") != "user"
            or not (messages[-1].get("content") or "").startswith(v2.REPAIR)):
        return body
    if (body.get("tools") or body.get("response_format") != {"type": "json_object"}
            or len(messages) < 2 or messages[-2].get("role") != "user"
            or not messages[-2]["content"].startswith("Private review of an unexecuted draft.")):
        raise ValueError("Unexpected SR protocol")
    info = json.loads(messages[-1]["content"][len(v2.REPAIR):])
    fmt = output_format(info["visible_tools"], info["max_calls"])
    return dict(body, response_format=fmt)


def unit(context, task, send, *, scenarios, gates=None):
    """Use the frozen controller and ledger. Do not alter baseline, API-Bank or v2 files."""
    if (context["benchmark"], context["method"]) != ("toolsandbox", "M4"):
        raise ValueError("Adapter restricted to ToolSandbox M4")
    if not _BUSY.acquire(blocking=False):
        raise RuntimeError("Use a separate process for each concurrent episode")
    owner = get_ident()
    formats = []

    def scoped_decode(*args, **kwargs):
        return (decode if get_ident() == owner else _ORIGINAL)(*args, **kwargs)

    def adapted_send(url, body, auth, timeout):
        request = adapt_request(body)
        reply = send(url, request, auth, timeout)
        if request is not body:
            formats.append(request["response_format"]["json_schema"]["schema"])
        return reply

    try:
        if v2.decode is not _ORIGINAL:
            raise RuntimeError("Unexpected decoder override")
        with patch.object(v2, "decode", scoped_decode):
            result, ledger, responses = systems.unit(
                context, task, adapted_send, scenarios=scenarios, gates=gates)
        framework = result[0]["framework"]
        framework["sr_adapter"] = VERSION
        # Diagnostic only, after evaluation. A provider may ignore structured outputs.
        repairs = [c for c in framework["checks"] if "sr_raw" in c]
        framework["sr_requests"] = len(formats)
        for check, schema in zip(repairs, formats):
            try:
                data = json.loads(check["sr_raw"], object_pairs_hook=v2.unique)
                json.dumps(data, allow_nan=False)
                valid = Draft202012Validator(schema).is_valid(data)
            except (ValueError, TypeError, RecursionError, OverflowError):
                valid = False
            check["sr_schema_match"] = valid
        return result, ledger, responses
    finally:
        _BUSY.release()
