"""Shared helpers for the ToolSandbox v1 supplement (S1-S7).

Nothing here changes the frozen harness. Scripts import ``routerlab`` from ``src`` and the
existing batch helpers from ``scripts/`` without editing either.
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]                      # routerlab/
SCRIPTS = ROOT / "scripts"
SUPPLEMENT_CONFIGS = ROOT / "configs" / "toolsandbox" / "v1_supplement"
ORIGINAL_CONFIGS = ROOT / "configs" / "toolsandbox" / "v1_report"
RESULTS = ROOT / "docs" / "results" / "toolsandbox_v1_supplement"
AUDIT = ROOT / "docs" / "results" / "toolsandbox_v1" / "toolsandbox_results_129_audit.json"
MANIFEST = ROOT / "manifests" / "toolsandbox_inventory_s42.json"
RUNS = ROOT / "runs" / "toolsandbox" / "v1-supplement"

for path in (ROOT / "src", SCRIPTS):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))


def log_root() -> Path:
    """Read-only logs of the 14 original runs (untracked, in the main checkout)."""
    configured = os.getenv("TS_LOG_ROOT")
    if configured:
        return Path(configured)
    # routerlab/ -> KLTN-ts-supplement/ -> parent folder that holds the main KLTN checkout
    return ROOT.parents[1] / "KLTN" / "log" / "log_toolsandbox"


# Original method key (audit JSON) -> trace files that together hold its 129 tasks.
# Later files replace rows of earlier files with the same task_id (documented reruns).
OLD_TRACES: dict[str, tuple[str, ...]] = {
    "jev": ("state24-jev-v5-cap7-evidence-only-step12-tool16-streaks-s42",
            "remaining105-jev-v5-step12-tool16-s42"),
    "deepseek": ("state24-deepseek-v5-cap7-evidence-only-step12-tool16-streaks-s42",
                 "remaining105-deepseek-v5-step12-tool16-s42"),
    "single": ("state24-single-v5-step12-tool16-s42", "remaining105-single-v5-step12-tool16-s42"),
    "gemini": ("full129-gemini-decision-v5-step12-tool16-s42",),
    "luna": ("luna129/s42",),
    "clef2": ("clef2-129/s42",),
    "jev114": ("jev114-129/s42",),
    "drex15": ("drex15-129/s42",),
    "pplx13": ("pplx-decider13-27b-129/s42",),
    "luna_json": ("gpt6-luna-json-129/s42",),
    "qwen4": ("qwen4-35b-json-129/s42",),
    "gemini38": ("gemini38-flash-json-129/s42",),
    "liquid": ("liquid-d13-ultra-129/s42",),
    "mammoth": ("baseten-mammoth1-129/s42",),
}
OLD_DECISION_MODELS = ("jev", "gemini", "luna", "clef2", "jev114", "drex15", "pplx13", "liquid", "mammoth")
OLD_JSON_LLMS = ("deepseek", "luna_json", "qwen4", "gemini38")
OLD_ROUTERS = OLD_DECISION_MODELS + OLD_JSON_LLMS


def read_jsonl(path: Path) -> list[dict]:
    with path.open(encoding="utf-8") as handle:
        return [json.loads(line) for line in handle if line.strip()]


def old_rows(method: str, filename: str = "public_trace.jsonl") -> dict[str, dict]:
    rows: dict[str, dict] = {}
    for folder in OLD_TRACES[method]:
        for row in read_jsonl(log_root() / folder / filename):
            rows[row["task_id"]] = row
    return rows


def task_ids() -> list[str]:
    manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
    return [episode["task_id"] for episode in manifest["episodes"]]


def task_groups() -> dict[str, str]:
    audit = json.loads(AUDIT.read_text(encoding="utf-8"))
    return {task: value["criterion"] for task, value in audit["end_task_pass_by_id"].items()}


def write_json(path: Path, value: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
