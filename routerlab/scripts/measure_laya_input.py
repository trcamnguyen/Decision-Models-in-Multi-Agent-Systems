"""Measure what the Laya router actually receives, for protocol v6 and v7.

Loads only the pinned Laya tokenizer (no weights, no inference) and calls the
SDK's own ``laya.common.build_head`` / ``build_sequence``:

* v6 baseline: ``RoutingStateV6.to_router_payload()`` serialized exactly as
  ``LayaAdapter.decide`` sends it, with the v6 question and five capability
  cards, ``max_len`` from the v6 config (1024) and the ``head_max_len`` that
  ``Agent.predict`` falls back to (the checkpoint config value, else 192).
* v7: the shared ``RouterViewV7`` with short options, masked legal actions,
  explicit ``max_len=1024`` and ``head_max_len=256``.

States come from ``verification/laya_input_states.json`` and are built through
the real workflow session code, not by hand. Output files are evidence for the
report: do not edit the numbers.

    HF_HUB_OFFLINE=1 python scripts/measure_laya_input.py            # both
    python scripts/measure_laya_input.py --only v6
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from routerlab.action_mask import MaskView, legal_actions  # noqa: E402
from routerlab.budget import BudgetTracker  # noqa: E402
from routerlab.capabilities import ROUTER_CAPABILITY_CARDS  # noqa: E402
from routerlab.config import BudgetConfig, ProtocolConfig  # noqa: E402
from routerlab.contracts import (  # noqa: E402
    BaseTestFeedback,
    EvaluationSnapshot,
    ExecutorResult,
    ModelUsage,
    TaskSpec,
)
from routerlab.decision_models import QUESTION_INSTRUCTIONS  # noqa: E402
from routerlab.evaluator import CodeEvaluator  # noqa: E402
from routerlab.laya_render import (  # noqa: E402
    LAYA_GAUGE_CHECKPOINT,
    LAYA_GAUGE_REVISION,
    LayaRenderer,
    public_measurement,
)
from routerlab.router_errors import RouterError  # noqa: E402
from routerlab.router_view import build_router_view  # noqa: E402
from routerlab.workflows import _Session  # noqa: E402

V6_MAX_LEN = 1024  # context_limit in mbpp_e3_laya_*_v6.yaml
V7_MAX_LEN = 1024
V7_HEAD_MAX_LEN = 256
SDK_DEFAULT_HEAD_MAX_LEN = 192
BUDGET = BudgetConfig(max_steps=7, max_base_executions=20, max_wall_time_seconds=1e9)


class _StoredEvaluator(CodeEvaluator):
    def __init__(self, check):
        self.check = check

    def evaluate(self, task, code, *, include_plus):
        passed = self.check["status"] == "pass"
        feedback = BaseTestFeedback(
            code_version=code.version,
            status=self.check["status"],
            passed=passed,
            passed_tests=self.check["passed"],
            total_tests=self.check["total"],
            failure_count=self.check["total"] - self.check["passed"],
            summary=(
                f"Base Tests: {self.check['status']}; "
                f"{self.check['passed']}/{self.check['total']} passed"
            ),
        )
        return feedback, EvaluationSnapshot(task.task_id, code.version, passed, None)


def _synthetic_code(chars: int) -> str:
    lines = ["import re", "", "def sort_numeric_strings(lst):"]
    index = 0
    while sum(len(line) + 1 for line in lines) < chars:
        lines.append(f"    # step {index}: normalise token and keep a stable order")
        lines.append(f"    value_{index} = [item.strip() for item in lst if item]")
        index += 1
    lines.append("    return sorted(int(item) for item in lst)")
    return "\n".join(lines)[:chars]


def build_session(spec: dict, protocol: ProtocolConfig) -> _Session:
    task = TaskSpec(spec["task"]["task_id"], spec["task"]["prompt"], spec["task"]["entry_point"])
    check = spec.get("check") or {"status": "fail", "passed": 0, "total": 1}
    session = _Session(
        task=task,
        method="e3",
        evaluator=_StoredEvaluator(check),
        budget=BudgetTracker(BUDGET),
        protocol=protocol,
    )
    code = spec.get("code")
    if spec.get("synthetic_code_chars"):
        code = _synthetic_code(int(spec["synthetic_code_chars"]))
    if code is not None:
        session.apply_executor(
            ExecutorResult("coder", raw_output=code, usage=ModelUsage(), latency_ms=0.0, code=code)
        )
    for role, claims in (spec.get("findings") or {}).items():
        session.apply_executor(
            ExecutorResult(role, raw_output="", usage=ModelUsage(), latency_ms=0.0, findings=tuple(claims))
        )
    while session.budget.steps < spec.get("steps_used", 0):
        session.budget.steps += 1
    while session.budget.base_executions < spec.get("base_used", 0):
        session.budget.base_executions += 1
    return session


def _surviving_keys(renderer: LayaRenderer, measured: dict, payload: dict) -> dict:
    head_len = measured["head_len"]
    used = measured["state_tokens_used"]
    ids = measured["rendered_token_ids"][head_len : head_len + used]
    kept_text = renderer.tok.decode(ids)
    full = json.dumps(payload, ensure_ascii=False)
    present, cut = [], []
    for key, value in payload.items():
        fragment = json.dumps({key: value}, ensure_ascii=False)[1:-1]
        start = full.find(fragment)
        end = start + len(fragment)
        if end <= len(kept_text):
            present.append(key)
        elif start < len(kept_text):
            cut.append(key)
    dropped = [key for key in payload if key not in present and key not in cut]
    return {
        "top_level_keys_complete": present,
        "top_level_key_cut_midway": cut,
        "top_level_keys_dropped": dropped,
        "kept_state_chars": len(kept_text),
        "full_state_chars": len(full),
    }


def measure_v6(spec: dict, renderer: LayaRenderer) -> dict:
    session = build_session(spec, ProtocolConfig(version="v6", feedback_policy="sanitized_diagnostic_v2"))
    payload = session.routing_state().to_router_payload()
    state_text = json.dumps(payload, ensure_ascii=False)  # what laya serialize_state does
    measured = renderer.measure(state_text, QUESTION_INSTRUCTIONS, ROUTER_CAPABILITY_CARDS)
    result = public_measurement(measured)
    result.pop("rendered_input_hash", None)
    result.update(_surviving_keys(renderer, measured, payload))
    return result


def measure_v7(spec: dict, renderer: LayaRenderer) -> dict:
    protocol = ProtocolConfig(version="v7", feedback_policy="sanitized_diagnostic_v2")
    session = build_session(spec, protocol)
    budget = session.budget
    legal = legal_actions(
        MaskView(
            code_exists=session.code is not None,
            remaining_steps=budget.remaining_steps,
            within_wall_time=True,
            can_run_base=budget.can_run_base(reserve_final=True),
        )
    )
    try:
        view = build_router_view(
            session.router_view_source(),
            legal_actions=legal,
            option_style="short",
            renderer=renderer,
        )
    except RouterError as exc:
        return {"error_category": exc.category, "error": str(exc), **exc.details}
    log = view.to_log()
    log.update(
        {
            "option_tokens": view.measurement.get("option_tokens"),
            "option_tokens_kept": view.measurement.get("option_tokens_kept"),
            "instruction_tokens": view.measurement.get("instruction_tokens"),
            "instruction_tokens_kept": view.measurement.get("instruction_tokens_kept"),
            "tokens_per_option": view.measurement.get("tokens_per_option"),
            "rendered_len": view.measurement.get("rendered_len"),
            "view_chars": len(view.text),
        }
    )
    return log


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--states", default=str(ROOT / "verification" / "laya_input_states.json"))
    parser.add_argument("--out-dir", default=str(ROOT / "verification"))
    parser.add_argument("--only", choices=["v6", "v7"], default=None)
    args = parser.parse_args()
    states = json.loads(Path(args.states).read_text(encoding="utf-8"))["states"]

    from huggingface_hub import snapshot_download

    root = Path(
        snapshot_download(
            LAYA_GAUGE_CHECKPOINT,
            revision=LAYA_GAUGE_REVISION,
            allow_patterns=["tokenizer/*", "rl_agent_config.json"],
        )
    )
    checkpoint_cfg = json.loads((root / "rl_agent_config.json").read_text(encoding="utf-8"))
    v6_head = int(checkpoint_cfg.get("head_max_len", SDK_DEFAULT_HEAD_MAX_LEN))
    common = {
        "checkpoint": LAYA_GAUGE_CHECKPOINT,
        "revision": LAYA_GAUGE_REVISION,
        "states_file": "verification/laya_input_states.json",
    }
    if args.only in (None, "v6"):
        renderer = LayaRenderer.from_pretrained(
            LAYA_GAUGE_CHECKPOINT, revision=LAYA_GAUGE_REVISION,
            max_len=V6_MAX_LEN, head_max_len=v6_head,
        )
        out = {
            **common,
            "protocol": "v6",
            "max_len": V6_MAX_LEN,
            "head_max_len": v6_head,
            "head_max_len_source": (
                "LayaAdapter passes no head_max_len; Agent.predict uses the checkpoint "
                f"config value ({v6_head}); the SDK default without it is {SDK_DEFAULT_HEAD_MAX_LEN}"
            ),
            "question": "decision_models.QUESTION_INSTRUCTIONS",
            "options": "capabilities.ROUTER_CAPABILITY_CARDS (5 actions, always)",
            "states": {spec["name"]: measure_v6(spec, renderer) for spec in states},
        }
        path = Path(args.out_dir) / "laya_input_v6_baseline.json"
        path.write_text(json.dumps(out, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        print(f"wrote {path}")
    if args.only in (None, "v7"):
        renderer = LayaRenderer.from_pretrained(
            LAYA_GAUGE_CHECKPOINT, revision=LAYA_GAUGE_REVISION,
            max_len=V7_MAX_LEN, head_max_len=V7_HEAD_MAX_LEN,
        )
        out = {
            **common,
            "protocol": "v7",
            "max_len": V7_MAX_LEN,
            "head_max_len": V7_HEAD_MAX_LEN,
            "question": "capabilities.QUESTION_INSTRUCTIONS_SHORT",
            "options": "capabilities.ROUTER_OPTION_DESCRIPTIONS_SHORT, masked",
            "states": {spec["name"]: measure_v7(spec, renderer) for spec in states},
        }
        path = Path(args.out_dir) / "laya_input_v7.json"
        path.write_text(json.dumps(out, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        print(f"wrote {path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
