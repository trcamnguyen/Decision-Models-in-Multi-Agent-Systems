"""Gate A cost / RapidAPI estimate from the 14 retained v1 traces (no API calls).

Cost split per decision and per dispatch is read from the traces:
  decision.usage.cost_usd                -> router
  executor.usage.cost_usd                -> executor (user simulator excluded)
  executor.usage.user_simulator_cost_usd -> user simulator
"""

from __future__ import annotations

import json
import statistics

import common
from common import OLD_DECISION_MODELS, OLD_JSON_LLMS, OLD_ROUTERS, old_rows
from routerlab.toolsandbox.official import RAPID_API_TOOLS

PRICES = {  # looked up 2026-12-16
    "modal_usd_per_s": {"A100-80GB": 0.000747, "L4": 0.000206, "cpu_core": 0.0000131, "mem_gib": 0.00000222},
    "openrouter_qwen38_27b_crusoe_bf16_per_token": {"prompt": 0.25e-6, "completion": 2.0e-6},
}
S7_STATES, S7_ORDERS = 54, 8          # frozen s7_states.json holds 54 states


def method_stats(method: str) -> dict:
    rows = old_rows(method)
    decisions = dispatches = rapid = 0
    router_usd = executor_usd = sim_usd = 0.0
    router_in = router_out = 0
    for row in rows.values():
        for event in row["trajectory"]:
            usage = event["decision"].get("usage", {}) or {}
            decisions += 1
            router_usd += usage.get("cost_usd", 0) or 0
            router_in += usage.get("input_tokens", 0) or 0
            router_out += usage.get("output_tokens", 0) or 0
            ex = event.get("executor")
            if ex:
                dispatches += 1
                executor_usd += ex["usage"].get("cost_usd", 0) or 0
                sim_usd += ex["usage"].get("user_simulator_cost_usd", 0) or 0
                rapid += sum(call.get("tool") in RAPID_API_TOOLS for call in ex["tool_calls"])
    n = len(rows)
    return {"tasks": n, "decisions": decisions, "dispatches": dispatches,
            "router_usd": router_usd, "executor_usd": executor_usd, "user_sim_usd": sim_usd,
            "router_usd_per_decision": router_usd / decisions,
            "router_in_per_decision": router_in / decisions, "router_out_per_decision": router_out / decisions,
            "executor_usd_per_dispatch": executor_usd / dispatches,
            "user_sim_usd_per_dispatch": sim_usd / dispatches,
            "rapidapi_calls": rapid, "attempts": sum(r.get("attempt_count", 1) for r in rows.values())}


def main() -> int:
    stats = {m: method_stats(m) for m in OLD_ROUTERS}
    per_dispatch = statistics.fmean(s["executor_usd_per_dispatch"] + s["user_sim_usd_per_dispatch"] for s in stats.values())
    mean_dispatch = statistics.fmean(s["dispatches"] / s["tasks"] for s in stats.values())
    max_dispatch = max(s["dispatches"] / s["tasks"] for s in stats.values())
    rapid_per_run = statistics.fmean(s["rapidapi_calls"] for s in stats.values())
    rapid_max = max(s["rapidapi_calls"] for s in stats.values())
    in_tok = statistics.fmean(stats[m]["router_in_per_decision"] for m in OLD_JSON_LLMS)
    decisions_per_task = statistics.fmean(s["decisions"] / s["tasks"] for s in stats.values())
    q = PRICES["openrouter_qwen38_27b_crusoe_bf16_per_token"]
    qwen_decision = in_tok * q["prompt"] + 10 * q["completion"]

    # Random: P(STOP)=1/7 per decision, at most 12 dispatches; expected dispatches:
    exp_random = sum((6 / 7) ** k for k in range(1, 13))
    executor_task = {"mean_router": mean_dispatch * per_dispatch, "fixed": 6 * per_dispatch,
                     "random": exp_random * per_dispatch, "worst_12": 12 * per_dispatch}
    runs = {
        "S1_random_x3": 3 * 129 * executor_task["random"],
        "S2_fixed": 129 * executor_task["fixed"],
        "S3_laya": 129 * executor_task["mean_router"],
        "S4_pplx11_executor": 129 * executor_task["mean_router"],
        "S5_qwen38_executor": 129 * executor_task["mean_router"],
        "S5_qwen38_router": 129 * decisions_per_task * qwen_decision,
        "S6_qwen25_executor": 129 * executor_task["mean_router"],
    }
    s7_calls = {m: S7_STATES * S7_ORDERS for m in OLD_ROUTERS}
    s7_old = {m: S7_STATES * S7_ORDERS * stats[m]["router_usd_per_decision"] for m in OLD_ROUTERS}
    runs["S7_old_routers"] = sum(s7_old.values())
    runs["S7_qwen38"] = S7_STATES * S7_ORDERS * qwen_decision
    smoke = 6 * 3 * executor_task["worst_12"] + 3 * qwen_decision * 12
    openrouter_total = sum(runs.values()) + smoke

    a100, l4 = PRICES["modal_usd_per_s"]["A100-80GB"], PRICES["modal_usd_per_s"]["L4"]
    modal = {
        "S4_pplx11_run_hours_assumed": 0.75, "S4_pplx11_usd": 0.75 * 3600 * a100,
        "S4_smoke_and_warmup_hours": 0.3, "S4_smoke_usd": 0.3 * 3600 * a100,
        "S7_pplx11_hours": 0.3, "S7_pplx11_usd": 0.3 * 3600 * a100,
        "S6_qwen25_run_hours_assumed": 0.75, "S6_qwen25_usd": 0.75 * 3600 * l4,
        "S6_smoke_and_S7_hours": 0.5, "S6_smoke_S7_usd": 0.5 * 3600 * l4,
        "checkpoint_download_cpu_usd": 0.05,
    }
    modal["total_usd"] = sum(v for k, v in modal.items() if k.endswith("_usd"))
    report = {
        "prices": PRICES, "per_router_from_traces": stats,
        "executor_plus_user_sim_usd_per_dispatch": per_dispatch,
        "mean_dispatches_per_task_13_routers": mean_dispatch, "max_dispatches_per_task": max_dispatch,
        "expected_dispatches_random": exp_random, "executor_usd_per_task": executor_task,
        "decisions_per_task_mean": decisions_per_task,
        "qwen38_router_usd_per_decision": qwen_decision,
        "openrouter_usd_by_part": runs, "openrouter_smoke_usd": smoke, "openrouter_total_usd": openrouter_total,
        "s7_calls_per_router": S7_STATES * S7_ORDERS, "s7_old_router_usd": s7_old,
        "modal": modal,
        "rapidapi": {"calls_per_129_run_mean": rapid_per_run, "calls_per_129_run_max": rapid_max,
                     "runs_with_executor": 8, "estimate_mean": 8 * rapid_per_run, "estimate_max": 8 * rapid_max,
                     "smoke_max": 18 * 3},
    }
    common.write_json(common.RESULTS / "gate_a_cost_estimate.json", report)
    print(json.dumps({k: v for k, v in report.items() if k not in ("per_router_from_traces", "prices")}, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
