"""Accuracy / token / tool-call table for the 14 earlier methods and the supplement runs.

Everything is recomputed from the retained traces with one rule so old and new rows are
comparable: router tokens = sum of decision usage (input+output); executor tokens = sum of
executor usage minus user-simulator keys; user-simulator tokens counted separately.
"End-task pass" exists only for the earlier methods (rubric v1 grading in the audit file);
supplement runs are graded in Stage 3.

  python scripts/toolsandbox_supplement/summary_table.py
"""

from __future__ import annotations

import json

import common
from common import OLD_TRACES, RESULTS, RUNS, old_rows, read_jsonl

NAMES = {"jev": "Jev 1.13", "deepseek": "DeepSeek JSON", "single": "Single agent (e1)", "gemini": "Gemini decision",
         "luna": "Luna decision", "clef2": "CLEF-2", "jev114": "Jev 1.14", "drex15": "Drex 1.5", "pplx13": "PPLX 1.3 (:free)",
         "luna_json": "Luna JSON", "qwen4": "Qwen3.5-35B JSON", "gemini38": "Gemini 3.8 Flash JSON", "liquid": "Liquid d1.3",
         "mammoth": "Mammoth 1", "random42": "Random seed 42", "random43": "Random seed 43", "random44": "Random seed 44",
         "fixed": "Fixed workflow", "laya": "Laya typed-decisions", "pplx11": "PPLX v1.1 27B (self-host)",
         "qwen38_27b": "Qwen3.8-27B (reasoning off)", "qwen25_7b": "Qwen2.5-7B-Instruct"}
NEW = {"random42": "random/full129-policyseed42", "random43": "random/full129-policyseed43",
       "random44": "random/full129-policyseed44", "fixed": "fixed/full129-s42", "laya": "laya/full129-s42",
       "pplx11": "pplx11/full129-s42", "qwen38_27b": "qwen38_27b/full129-s42", "qwen25_7b": "qwen25_7b/full129-s42"}


def tok(usage: dict, user: bool = False) -> int:
    total = 0
    for key, value in (usage or {}).items():
        if key in ("input_tokens", "output_tokens", "user_simulator_input_tokens", "user_simulator_output_tokens") \
                and isinstance(value, (int, float)) and key.startswith("user_simulator_") == user:
            total += value
    return int(total)


def summarize(public: dict, private: dict) -> dict:
    n = len(public)
    router = executor = user = 0
    invalid = 0
    for row in public.values():
        for event in row["trajectory"]:
            router += tok(event["decision"].get("usage"))
            invalid += not event["decision"].get("valid", True)
            usage = (event.get("executor") or {}).get("usage")
            executor += tok(usage)
            user += tok(usage, user=True)
    metrics = [private[t]["metrics"] for t in public]
    return {
        "n": n,
        "similarity": sum(m["similarity"] for m in metrics) / n,
        "milestone_similarity": sum(m["milestone_similarity"] for m in metrics) / n,
        "perfect": sum(m["similarity"] >= 0.999999 for m in metrics),
        "executor_steps": sum(r["executor_steps"] for r in public.values()) / n,
        "tool_calls": sum(r["tool_calls"] for r in public.values()) / n,
        "router_tokens": router, "executor_tokens": executor, "user_sim_tokens": user,
        "budget_exhausted": sum(r["termination_reason"] == "executor_budget" for r in public.values()),
        "invalid_router_outputs": invalid,
    }


def main() -> None:
    audit = json.loads(common.AUDIT.read_text(encoding="utf-8"))["metrics"]
    rows = {}
    for key in OLD_TRACES:
        public = old_rows(key)
        private = old_rows(key, "private_eval.jsonl")
        rows[key] = {**summarize(public, private), "group": "earlier", "end_task_pass": audit[key]["end_task_pass"],
                     "audit_executor_tokens": audit[key]["executor_tokens"], "audit_router_tokens": audit[key]["router_tokens"]}
    for key, folder in NEW.items():
        public = {r["task_id"]: r for r in read_jsonl(RUNS / folder / "public_trace.jsonl")}
        private = {r["task_id"]: r for r in read_jsonl(RUNS / folder / "private_eval.jsonl")}
        rows[key] = {**summarize(public, private), "group": "supplement", "end_task_pass": None}
    common.write_json(RESULTS / "summary_table.json", rows)
    lines = ["| Nhóm | Phương pháp | n | Similarity | Milestone sim. | ETP (rubric v1) | Hoàn hảo | Bước executor | Tool call | Token router | Token executor | Token user-sim | Hết budget | Output router sai |",
             "|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|"]
    for key, r in rows.items():
        etp = f"{r['end_task_pass']}/129 ({r['end_task_pass'] / 129:.1%})" if r["end_task_pass"] is not None else "chưa chấm"
        lines.append(f"| {'cũ' if r['group'] == 'earlier' else 'bổ sung'} | {NAMES[key]} | {r['n']} | {r['similarity']:.3f} | "
                     f"{r['milestone_similarity']:.3f} | {etp} | {r['perfect']} | {r['executor_steps']:.2f} | {r['tool_calls']:.2f} | "
                     f"{r['router_tokens']:,} | {r['executor_tokens']:,} | {r['user_sim_tokens']:,} | {r['budget_exhausted']} | {r['invalid_router_outputs']} |")
    (RESULTS / "summary_table.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("\n".join(lines))
    for key, r in rows.items():
        if "audit_router_tokens" in r:
            print(key, "router", r["router_tokens"], "audit", r["audit_router_tokens"], "| executor(+user)", r["executor_tokens"] + r["user_sim_tokens"], "audit", r["audit_executor_tokens"])


if __name__ == "__main__":
    main()
