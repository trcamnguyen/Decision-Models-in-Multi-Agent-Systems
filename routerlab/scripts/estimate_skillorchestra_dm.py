"""Offline replay of recorded public prefixes for token and cost planning. No inference."""
import argparse
import csv
import json
from pathlib import Path

from tokenizers import Tokenizer

from routerlab.decision_models import _systemone_question
from routerlab.toolsandbox import skill_dm as dm
from routerlab.toolsandbox.native_bridge import NativeEpisode
from routerlab.toolsandbox.native_cli import _prepare
from skillorchestra_dm import DATA, ROOT, arms, setup, digest

TOKENIZER = Path.home()/(".cache/huggingface/hub/models--Qwen--Qwen2.5-Coder-3B-Instruct/"
                         "snapshots/488639f1ff808d1d3d0ba301aef8c11461451ec5/tokenizer.json")


def replay(record, ep, prompt, tokenizer):
    totals = {dm.BASE: 0, dm.PROGRESS: 0}
    history = []
    for i, step in enumerate(record["trajectory"]):
        choices = dm.options(ep.roles, i == ep.budget["dispatches"] - 1)
        if (step["mode"], step["role"]) not in choices.values():
            raise ValueError(f"Unavailable action in historical episode {ep.task_id}")
        contract = dm.contract_for(ep.roles, choices)
        for variant in totals:
            state = dm.project(ep.task, history, prompt, ep.budget,
                               ep.config["skillorchestra"]["lambda_cost"], variant)
            body = json.dumps(dict(state=state, questions=_systemone_question(contract)),
                              ensure_ascii=False, separators=(",", ":"))
            totals[variant] += len(tokenizer.encode(body, add_special_tokens=False).ids)
        history.append(dict(mode=step["mode"], worker=step["role"],
                            output=dict(report=step["report"], observations=step["observations"])))
    if len(history) != record["executor_steps"]:
        raise ValueError("Dispatch count mismatch")
    return totals


def estimate(data, tokenizer):
    settings, config, prompt = setup(data)
    rows = []
    for split, archive in [("validation", "skillorchestra-validation-maps-data3"),
                           ("test", "skillorchestra")]:
        original = data/archive
        snapshot = json.loads((original/"experiment_config.json").read_bytes())
        if snapshot["handbook_sha256"] != settings["handbook_sha256"]:
            raise ValueError("Mixed handbooks")
        scenarios, specs = _prepare(config, data/"manifests"/(split+".json"), None, offline=True)
        records = [json.loads(s) for s in (original/"public_trace.jsonl").read_text(encoding="utf8").splitlines()]
        if sorted(t["task_id"] for t in records) != sorted(x["task_id"] for x in specs):
            raise ValueError("Mismatched cohort")
        tokens = {dm.BASE: 0, dm.PROGRESS: 0}
        calls = 0
        costs = {"orchestrator": 0., "worker": 0., "user": 0.}
        for t in records:
            ep = NativeEpisode(t["task_id"], scenarios, config, {})
            for variant, count in replay(t, ep, prompt, tokenizer).items():
                tokens[variant] += count
            calls += t["executor_steps"]
            for role in costs:
                usage = t["usage_by_component"][role]
                if usage:
                    costs[role] += usage["cost_usd"]
        for name, variant in arms(list(settings["routers"])):
            profile = settings["routers"][name]
            if name == "control":
                fee = costs["orchestrator"]
                basis = "native_orchestrator_proxy"
            else:
                rate = profile.get("usd_per_m_input", profile.get("usd_per_m_input_equivalent"))
                fee = tokens[variant] * rate / 1e6
                basis = "typed_input" if profile["kind"] == "typed" else "chat_effective_rate"
            rows.append(dict(split=split, router=name, variant=variant, episodes=len(records),
                             recorded_dispatches=calls, input_token_proxy=tokens[variant], basis=basis,
                             router_usd=round(fee, 9), worker_usd=round(costs["worker"], 9),
                             simulator_usd=round(costs["user"], 9),
                             estimate_usd=round(fee + costs["worker"] + costs["user"], 9)))
    return rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path, default=DATA)
    parser.add_argument("--tokenizer", type=Path, default=TOKENIZER)
    parser.add_argument("--out", type=Path, default=ROOT/"reports/skillorchestra_dm")
    args = parser.parse_args()
    rows = estimate(args.data, Tokenizer.from_file(str(args.tokenizer)))
    args.out.mkdir(parents=True, exist_ok=True)
    with (args.out/"estimates.csv").open("w", encoding="utf8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=rows[0], lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    print("Tokenizer SHA256", digest(args.tokenizer))
    for split in ("validation", "test"):
        for names in (("jev", "nemotron"), ("jev", "nemotron", "control"),
                      ("jev", "nemotron", "gemini", "deepseek")):
            group = [r for r in rows if r["split"] == split and r["router"] in names]
            print(split, names, sum(r["episodes"] for r in group), round(sum(r["estimate_usd"] for r in group), 6))


if __name__ == "__main__":
    main()
