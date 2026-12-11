"""Stage 2 - token lengths (Laya tokenizer) of the router input on all 377 tasks, and the card-placement rule.

Rule (spec section 4, fixed in advance): put the cards in the option descriptions (`criteria`) if all
4 cards fit Laya typed-decisions' option budget without any cut on EVERY task; otherwise put them
in the state. One placement for every router.

Writes results/input_lengths.csv (per task x placement) and results/input_measure.json (summary + decision).
Usage:  python measure_inputs.py
"""
from __future__ import annotations

import csv
import json
import statistics

import yaml

import data
import router_input
from routers.laya import count_tokens, load_agent, measure


def describe(values: list[int]) -> dict:
    values = sorted(values)
    q = lambda p: values[min(len(values) - 1, int(p * len(values)))]  # noqa: E731
    return {"min": values[0], "median": statistics.median(values), "p90": q(0.9), "max": values[-1],
            "mean": round(statistics.fmean(values), 1)}


def main() -> None:
    config = yaml.safe_load(data.ORCH_CONFIG.read_text(encoding="utf-8"))
    budget = config["token_budget"]
    agent = load_agent(config["routers"]["A1"])
    rows = []
    for split in data.SPLITS:
        for task in data.tasks(split):
            for placement in router_input.PLACEMENTS:
                inp = router_input.build(task, placement)
                m = measure(agent, inp, budget["max_len"], budget["head_max_len"])
                rows.append({"task_id": task.task_id, "split": split, "placement": placement,
                             "state_tokens": m["state_tokens"], "head_len": m["head_len"],
                             "options_text_len": m["options_text_len"], "max_option_len": max(m["option_lens"]),
                             "total_len": m["total_len"], "instruction_cut": m["instruction_cut"],
                             "any_option_cut": m["any_option_cut"], "state_tokens_dropped": m["state_tokens_dropped"],
                             "generative_prompt_tokens": count_tokens(agent, inp.prompt_text()),
                             "input_hash": inp.input_hash})
    out = data.RESULTS / "input_lengths.csv"
    with out.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, list(rows[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)

    summary = {"n_tasks": len(rows) // 2, "budget": budget, "option_token_cap_sdk": 48, "by_placement": {}}
    for placement in router_input.PLACEMENTS:
        sel = [r for r in rows if r["placement"] == placement]
        summary["by_placement"][placement] = {
            "state_tokens": describe([r["state_tokens"] for r in sel]),
            "total_len": describe([r["total_len"] for r in sel]),
            "head_len": describe([r["head_len"] for r in sel]),
            "max_option_len": max(r["max_option_len"] for r in sel),
            "generative_prompt_tokens": describe([r["generative_prompt_tokens"] for r in sel]),
            "n_instruction_cut": sum(r["instruction_cut"] for r in sel),
            "n_option_cut": sum(r["any_option_cut"] for r in sel),
            "n_state_dropped": sum(r["state_tokens_dropped"] > 0 for r in sel),
            "n_over_max_len": sum(r["total_len"] > budget["max_len"] for r in sel),
        }
    crit = summary["by_placement"]["criteria"]
    cards_fit = crit["n_option_cut"] == 0 and crit["n_instruction_cut"] == 0
    summary["rule"] = "criteria if no card/instruction is cut on any task, else state"
    summary["placement"] = "criteria" if cards_fit else "state"
    chosen = summary["by_placement"][summary["placement"]]
    summary["chosen_has_any_truncation"] = bool(chosen["n_state_dropped"] or chosen["n_option_cut"] or chosen["n_instruction_cut"])
    (data.RESULTS / "input_measure.json").write_text(json.dumps(summary, indent=1) + "\n", encoding="utf-8")
    print(json.dumps(summary, indent=1))


if __name__ == "__main__":
    main()
