"""Protocol v7 ``RouterViewV7``: one compact, budgeted state view for every router.

Budget logic ported from ``laya_td_mbpp_pilot/src/slm_mas/context.py``
(``excerpt`` and ``ContextBuilder.routing``); ``routerlab`` does not import
``slm_mas``.

* Mandatory content is never cut. If it does not fit, ``RouterInputOverflow``.
* Optional ``code`` / ``findings`` / ``events`` share what is left 65/25/10.
  Budget a field does not need goes back to code first, then findings, then
  events. Every cut leaves a ``*_EXCERPT_INCOMPLETE`` marker.
* The rendered text is canonical JSON (``sort_keys``) for the mandatory part,
  followed by ``code:``, ``findings:`` and ``events:`` blocks, so every router
  reads exactly the same string.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any, Callable, Mapping

from .capabilities import QUESTION_INSTRUCTIONS_SHORT, router_option_descriptions
from .laya_render import Renderer, digest, public_measurement
from .router_errors import RouterInputOverflow, RouterInputTruncated


MARKERS = {
    "code": "CODE_EXCERPT_INCOMPLETE",
    "findings": "FINDINGS_EXCERPT_INCOMPLETE",
    "events": "EVENTS_EXCERPT_INCOMPLETE",
    "summary": "SUMMARY_EXCERPT_INCOMPLETE",
    "error": "ERROR_EXCERPT_INCOMPLETE",
}
OPTIONAL_FIELDS = ("code", "findings", "events")
SHARES = {"code": 0.65, "findings": 0.25}  # events take the remainder (~0.10)
REFILL_ORDER = ("code", "findings", "events")
SUMMARY_MAX_TOKENS = 96
VIEW_FORMAT = "router_view_v7"


def canonical(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def excerpt(text: str, allowance: int, count: Callable[[str], int], kind: str) -> str:
    """Cut ``text`` to ``allowance`` tokens, keeping a visible marker.

    code: line prefix:suffix about 2:1; events: newest lines first; others:
    leading lines. Returns ``""`` when not even the marker fits.
    """

    if count(text) <= allowance:
        return text
    marker = MARKERS[kind]
    if count(marker) > allowance:
        return ""
    lines = text.splitlines(keepends=True)
    if kind == "code":
        prefix: list[str] = []
        suffix: list[str] = []
        for line in lines:
            if count("".join(prefix) + line) > (allowance - count(marker)) * 2 // 3:
                break
            prefix.append(line)
        for line in reversed(lines[len(prefix) :]):
            candidate = "".join(prefix) + marker + "\n" + line + "".join(suffix)
            if count(candidate) > allowance:
                break
            suffix.insert(0, line)
        return "".join(prefix) + marker + "\n" + "".join(suffix)
    if kind == "events":
        lines = list(reversed(lines))
    kept: list[str] = []
    for line in lines:
        if count("".join(kept) + line + marker) > allowance:
            break
        kept.append(line)
    if kind == "events":
        kept.reverse()
        return marker + "\n" + "".join(kept)
    return "".join(kept) + marker


@dataclass(frozen=True)
class RouterViewSource:
    """Public, router-visible facts from which the v7 view is rendered."""

    task_prompt: str
    entry_point: str
    remaining_steps: int
    max_steps: int
    remaining_base_executions: int
    max_base_executions: int
    code: str | None
    code_version: int
    base_feedback: Mapping[str, Any] | None
    latest_generation_failure: Mapping[str, Any] | None
    findings: tuple[Mapping[str, Any], ...] = ()
    findings_based_on_code_version: int | None = None
    events: tuple[Mapping[str, Any], ...] = ()


@dataclass(frozen=True)
class RouterViewV7:
    text: str
    legal_actions: tuple[str, ...]
    question: str
    options: Mapping[str, str]
    option_style: str
    budget_mode: str
    max_len: int
    router_view_hash: str
    rendered_input_hash: str
    token_count_method: str
    mandatory: Mapping[str, Any]
    field_tokens_before: Mapping[str, int]
    field_tokens_after: Mapping[str, int]
    dropped_tokens: Mapping[str, int]
    excerpted: Mapping[str, bool]
    measurement: Mapping[str, Any] = field(default_factory=dict)

    def to_log(self) -> dict[str, Any]:
        return {
            "view_format": VIEW_FORMAT,
            "legal_actions": list(self.legal_actions),
            "option_order": list(self.options),
            "option_style": self.option_style,
            "router_view_budget": self.budget_mode,
            "router_view_max_len": self.max_len,
            "router_view_hash": self.router_view_hash,
            "rendered_input_hash": self.rendered_input_hash,
            "token_count_method": self.token_count_method,
            "head_len": self.measurement.get("head_len"),
            "state_len": self.measurement.get("state_len"),
            "total_len": self.measurement.get("total_len"),
            "options_distinct": self.measurement.get("options_distinct"),
            "option_truncated": self.measurement.get("option_truncated"),
            "instruction_truncated": self.measurement.get("instruction_truncated"),
            "state_tokens_dropped": self.measurement.get("state_tokens_dropped"),
            "field_tokens_before": dict(self.field_tokens_before),
            "field_tokens_after": dict(self.field_tokens_after),
            "dropped_tokens": dict(self.dropped_tokens),
            "excerpted": dict(self.excerpted),
        }


def question_for_style(style: str) -> str:
    if style == "short":
        return QUESTION_INSTRUCTIONS_SHORT
    from .decision_models import QUESTION_INSTRUCTIONS

    return QUESTION_INSTRUCTIONS


def _mandatory(source: RouterViewSource, count: Callable[[str], int]) -> dict[str, Any]:
    feedback = None
    if source.base_feedback is not None:
        raw = dict(source.base_feedback)
        summary = str(raw.get("summary") or "")
        feedback = {
            "status": raw.get("status"),
            "passed": raw.get("passed"),
            "passed_tests": raw.get("passed_tests"),
            "total_tests": raw.get("total_tests"),
            "failure_kind": raw.get("failure_kind"),
            "summary": excerpt(summary, SUMMARY_MAX_TOKENS, count, "summary"),
            "code_version": raw.get("code_version"),
        }
    failure = None
    if source.latest_generation_failure:
        raw_failure = dict(source.latest_generation_failure)
        failure = {
            "role": raw_failure.get("role"),
            "reason": raw_failure.get("reason") or raw_failure.get("failure_origin"),
            "message": excerpt(
                str(raw_failure.get("message") or ""), SUMMARY_MAX_TOKENS, count, "error"
            ),
        }
    return {
        "task": source.task_prompt,
        "entry_point": source.entry_point,
        "budget": {
            "remaining_steps": source.remaining_steps,
            "max_steps": source.max_steps,
            "remaining_base_runs": source.remaining_base_executions,
            "max_base_runs": source.max_base_executions,
        },
        "code_exists": source.code is not None,
        "code_version": source.code_version,
        "latest_base_feedback": feedback,
        "latest_generation_failure": failure,
        "findings_based_on_code_version": source.findings_based_on_code_version,
    }


def _findings_text(findings: tuple[Mapping[str, Any], ...]) -> str:
    lines = []
    for item in findings:
        claim = str(item.get("claim", "")).strip()
        if claim:
            lines.append(f"- [{item.get('source', item.get('category', 'finding'))}] {claim}\n")
    return "".join(lines)


def _events_text(events: tuple[Mapping[str, Any], ...]) -> str:
    keep = ("event", "role", "status", "action", "passed", "reason", "code_version")
    return "".join(
        canonical({k: e[k] for k in keep if k in e and e[k] is not None}) + "\n"
        for e in events
    )


def _render(mandatory: Mapping[str, Any], fields: Mapping[str, str]) -> str:
    blocks = [canonical(mandatory)]
    blocks.extend(f"{key}:\n{fields[key]}" for key in OPTIONAL_FIELDS)
    return "\n".join(blocks)


def build_router_view(
    source: RouterViewSource,
    *,
    legal_actions: tuple[str, ...],
    option_style: str,
    renderer: Renderer,
    budget_mode: str = "laya_shared",
) -> RouterViewV7:
    """Render the shared v7 view so that it fits ``renderer.max_len`` untruncated."""

    count = renderer.count
    max_len = renderer.max_len
    question = question_for_style(option_style)
    options = router_option_descriptions(option_style, legal_actions)
    mandatory = _mandatory(source, count)
    original = {
        "code": source.code or "",
        "findings": _findings_text(source.findings),
        "events": _events_text(source.events),
    }
    empty = {key: "" for key in OPTIONAL_FIELDS}
    baseline = renderer.measure(_render(mandatory, empty), question, options)
    if baseline["instruction_truncated"] or baseline["option_truncated"]:
        raise RouterInputTruncated(
            "question or option descriptions are cut by the SDK head budget",
            measurement=public_measurement(baseline),
        )
    if baseline["total_len"] > max_len or baseline["state_tokens_dropped"]:
        raise RouterInputOverflow(
            "mandatory router view does not fit",
            measurement=public_measurement(baseline),
        )

    remaining = max_len - baseline["total_len"]
    allowances = {key: int(remaining * share) for key, share in SHARES.items()}
    allowances["events"] = remaining - sum(allowances.values())
    needs = {key: count(original[key]) for key in OPTIONAL_FIELDS}
    unused = 0
    for key in OPTIONAL_FIELDS:
        unused += max(0, allowances[key] - needs[key])
        allowances[key] = min(allowances[key], needs[key])
    for key in REFILL_ORDER:
        added = min(unused, max(0, needs[key] - allowances[key]))
        allowances[key] += added
        unused -= added

    while True:
        fields = {
            key: excerpt(original[key], allowances[key], count, key)
            for key in OPTIONAL_FIELDS
        }
        text = _render(mandatory, fields)
        measured = renderer.measure(text, question, options)
        if measured["total_len"] <= max_len and not measured["state_tokens_dropped"]:
            break
        key = max(allowances, key=allowances.get)
        if allowances[key] == 0:
            raise RouterInputOverflow(
                "rendered router view overflows after removing optional fields",
                measurement=public_measurement(measured),
            )
        overflow = max(1, measured["total_len"] - max_len)
        allowances[key] = max(0, allowances[key] - overflow)
    if measured["input_truncated"]:
        raise RouterInputTruncated(
            "rendered router view is truncated", measurement=public_measurement(measured)
        )

    after = {key: count(fields[key]) for key in OPTIONAL_FIELDS}
    dropped = {}
    for key in OPTIONAL_FIELDS:
        kept = fields[key].replace(MARKERS[key], "")
        dropped[key] = max(0, needs[key] - count(kept))
    return RouterViewV7(
        text=text,
        legal_actions=tuple(legal_actions),
        question=question,
        options=options,
        option_style=option_style,
        budget_mode=budget_mode,
        max_len=max_len,
        router_view_hash=digest(text),
        rendered_input_hash=measured["rendered_input_hash"],
        token_count_method=renderer.token_count_method,
        mandatory=mandatory,
        field_tokens_before=needs,
        field_tokens_after=after,
        dropped_tokens=dropped,
        excerpted={key: fields[key] != original[key] for key in OPTIONAL_FIELDS},
        measurement=public_measurement(measured),
    )


class RouterViewBuilder:
    """Holds the renderer and protocol settings used for every v7 routing step."""

    def __init__(self, renderer: Renderer, *, option_style: str, budget_mode: str) -> None:
        self.renderer = renderer
        self.option_style = option_style
        self.budget_mode = budget_mode

    def build(self, source: RouterViewSource, legal_actions: tuple[str, ...]) -> RouterViewV7:
        return build_router_view(
            source,
            legal_actions=legal_actions,
            option_style=self.option_style,
            renderer=self.renderer,
            budget_mode=self.budget_mode,
        )
