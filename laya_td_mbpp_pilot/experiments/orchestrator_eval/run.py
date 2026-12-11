"""Run one or more routers on a split and log one decision per (task, option order, repeat).

Examples (from this folder, with the pilot .venv):
  python run.py --router A1 --split dev --tag smoke --limit 2 --repeats 3 --fixtures      # Stage 2 smoke
  python run.py --router A1 A6 A8 --split dev --tag dev                                     # Stage 3
  python run.py --router A1 --split dev --tag perm --perm-subset 20 --perms 0 1 2 3         # Stage 3 order check
  python run.py --router A1 --split test --tag test                                         # Stage 5 (needs freeze tag)

Log: logs/<tag>/<router>.jsonl, one episode per line (M11-compatible: MBPP+ = one step per episode).
The outcome is a lookup in matrix.csv (eps = 0); an invalid decision counts as wrong with 0 worker tokens.
Re-running skips episodes already in the log (resume). Transport retries only (routers/base.py).
"""
from __future__ import annotations

import argparse
import csv
import json
import random
import subprocess
import sys
from datetime import datetime, timezone

import yaml

import baselines
import data
import router_input
import routers
from routers.base import finalize

FREEZE_TAG = "orchestrator-eval-frozen"
FROZEN_PATHS = ["configs/orchestrators.yaml", "configs/pricing.yaml", "experiments/orchestrator_eval"]


def load_config() -> dict:
    return yaml.safe_load(data.ORCH_CONFIG.read_text(encoding="utf-8"))


def require_frozen() -> None:
    """Spec rule 3: test is only touched after the freeze tag, with code/config identical to it."""
    def git(*args):
        return subprocess.run(["git", *args], cwd=data.PROJECT, capture_output=True, text=True)
    if git("rev-parse", "-q", "--verify", f"refs/tags/{FREEZE_TAG}").returncode != 0:
        raise SystemExit(f"tag {FREEZE_TAG} does not exist: freeze (Stage 4) before running on test")
    diff = git("diff", "--quiet", FREEZE_TAG, "--", *FROZEN_PATHS, ":(exclude)experiments/orchestrator_eval/logs",
               ":(exclude)experiments/orchestrator_eval/results", ":(exclude)experiments/orchestrator_eval/fixtures")
    if diff.returncode != 0:
        raise SystemExit(f"config/adapters differ from {FREEZE_TAG}; test runs must use the frozen code")


def laya_input_tokens() -> dict[tuple[str, str], dict]:
    """Router input length in the common (Laya) tokenizer, from measure_inputs.py."""
    with (data.RESULTS / "input_lengths.csv").open(encoding="utf-8") as f:
        return {(r["task_id"], r["placement"]): r for r in csv.DictReader(f)}


def perm_subset(n: int) -> list[str]:
    return sorted(random.Random(data.SEED).sample(list(data.split_ids()["dev"]), n), key=lambda t: int(t.split("/")[1]))


def episode(tag, router_id, spec, inp, perm, rep, d, laya_len, called_at) -> dict:
    invalid = d.choice is None
    outcome = {"worker": d.choice, "invalid": invalid, "pass": 0, "worker_in": 0, "worker_out": 0}
    if not invalid:
        look = baselines.lookup(inp.task_id, d.choice)
        outcome.update({k: look[k] for k in ("pass", "worker_in", "worker_out")})
    generative = spec["adapter"] in ("openrouter_chat", "vllm_modal")
    step = {
        "step": 0, "option_order": list(inp.order), "choice": d.choice, "probs": d.probs, "confidence": d.confidence,
        "error_type": d.error_type, "retries": d.retries, "method": d.method,
        "router_in_tokens": d.in_tokens, "router_out_tokens": d.out_tokens, "router_reasoning_tokens": d.reasoning_tokens,
        "router_in_tokens_laya": int(laya_len["generative_prompt_tokens" if generative else "total_len"]),
        "usd": d.usd, "latency_s": d.latency_s, "input_hash": inp.input_hash,
        "model": spec.get("model"), "model_version": d.model_version, "provider": spec.get("provider"),
        "called_at": called_at, "extra": d.extra,
    }
    return {"schema": "episode_v1", "episode_id": f"{tag}/{router_id}/{inp.task_id}/p{perm}/r{rep}", "dataset": "mbpp_plus",
            "task_id": inp.task_id, "split": inp.split, "router": router_id, "tag": tag, "perm": perm, "repeat": rep,
            "placement": inp.placement, "steps": [step], "outcome": outcome}


def save_fixture(router_id, ep, d) -> None:
    out = data.FIXTURES / router_id / f"{ep['tag']}_{ep['task_id'].replace('/', '_')}_p{ep['perm']}_r{ep['repeat']}.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps({"request": d.request, "response": d.response, "episode": ep}, indent=1, ensure_ascii=False,
                              default=str) + "\n", encoding="utf-8")


def spend(stage: int, source: str, router_id: str, usd: float | None, detail: dict) -> None:
    data.LOGS.mkdir(exist_ok=True)
    with (data.LOGS / "spend_log.jsonl").open("a", encoding="utf-8") as f:
        f.write(json.dumps({"stage": stage, "source": source, "router": router_id, "usd": usd, "detail": detail,
                            "timestamp": datetime.now(timezone.utc).isoformat()}) + "\n")


def run_router(router_id, config, args) -> None:
    spec = config["routers"][router_id]
    placement = config["card_placement"]
    ids = perm_subset(args.perm_subset) if args.perm_subset else list(data.split_ids()[args.split])
    if args.tasks:
        ids = args.tasks
    ids = ids[:args.limit] if args.limit else ids
    tasks = {t.task_id: t for t in data.tasks(args.split)}
    log_path = data.LOGS / args.tag / f"{router_id}.jsonl"
    log_path.parent.mkdir(parents=True, exist_ok=True)
    done = set()
    if log_path.exists():
        done = {json.loads(l)["episode_id"] for l in log_path.read_text(encoding="utf-8").splitlines() if l.strip()}
    jobs = [(tasks[t], p, r) for t in ids for p in args.perms for r in range(args.repeats)
            if f"{args.tag}/{router_id}/{t}/p{p}/r{r}" not in done]
    if not jobs:
        print(f"{router_id}: nothing to do ({len(done)} episodes already logged)")
        return
    inputs = [router_input.build(t, placement, router_input.rotation(p)) for t, p, _ in jobs]
    lengths = laya_input_tokens()
    router = routers.build(router_id, config)
    if hasattr(router, "decide_batch"):
        decisions = router.decide_batch(inputs)
        stamps = [datetime.now(timezone.utc).isoformat()] * len(inputs)
        spend(args.stage, "modal", router_id, router.last_meta.get("usd_estimate"), {"tag": args.tag, **router.last_meta})
    else:
        router.decide(inputs[0])                       # warm-up, not logged (latency after warm-up only)
        decisions, stamps = [], []
        for inp in inputs:
            stamps.append(datetime.now(timezone.utc).isoformat())
            decisions.append(router.decide(inp))
    usd = 0.0
    with log_path.open("a", encoding="utf-8") as f:
        for (task, perm, rep), inp, d, stamp in zip(jobs, inputs, decisions, stamps):
            d = finalize(d, inp)
            ep = episode(args.tag, router_id, spec, inp, perm, rep, d, lengths[(task.task_id, placement)], stamp)
            f.write(json.dumps(ep, ensure_ascii=False) + "\n")
            usd += d.usd or 0.0
            if args.fixtures:
                save_fixture(router_id, ep, d)
    if spec["adapter"] in ("systemone", "openai_decisions", "openrouter_chat"):
        spend(args.stage, spec.get("provider", "api"), router_id, usd, {"tag": args.tag, "calls": len(inputs) + 1,
                                                                         "note": "usd as reported by the API; warm-up call not included"})
    n_err = sum(d.error_type is not None for d in decisions)
    print(f"{router_id}: {len(jobs)} episodes -> {log_path.relative_to(data.HERE)} (errors: {n_err})")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--router", nargs="+", required=True)
    ap.add_argument("--split", choices=data.SPLITS, required=True)
    ap.add_argument("--tag", required=True, help="smoke | dev | perm | test | determinism ...")
    ap.add_argument("--stage", type=int, default=2)
    ap.add_argument("--perms", type=int, nargs="+", default=[0], help="cyclic rotations of the option order")
    ap.add_argument("--perm-subset", type=int, default=0, help="use N dev tasks sampled with seed 2026")
    ap.add_argument("--tasks", nargs="*", help="explicit task ids")
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--repeats", type=int, default=1)
    ap.add_argument("--fixtures", action="store_true", help="save request/response of every call")
    args = ap.parse_args()
    if args.split == "test":
        require_frozen()
    config = load_config()
    if config["card_placement"] not in router_input.PLACEMENTS:
        raise SystemExit("card_placement not set: run measure_inputs.py first")
    for router_id in args.router:
        run_router(router_id, config, args)


if __name__ == "__main__":
    sys.exit(main())
