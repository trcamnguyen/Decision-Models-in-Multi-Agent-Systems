"""Run one or more routers on a split and log one decision per (task, option order, repeat).

Examples (from this folder, with the pilot .venv):
  python run.py --router A1 --split dev --tag smoke --limit 2 --repeats 3 --fixtures      # Stage 2 smoke
  python run.py --router A1 A6 A8 --split dev --tag dev                                     # Stage 3
  python run.py --router A1 --split dev --tag perm --perm-subset 20 --perms 0 1 2 3         # Stage 3 order check
  python run.py --router A1 --split test --tag test                                         # Stage 5 (needs freeze tag)
  python run.py --router A2 A3 A6 A8 --session stage3      # smoke + dev + permutations, one model load per router

Log: logs/<tag>/<router>.jsonl, one episode per line (M11-compatible: MBPP+ = one step per episode).
The outcome is a lookup in matrix.csv (eps = 0); an invalid decision counts as wrong with 0 worker tokens.
Re-running skips episodes already in the log (resume). Transport retries only (routers/base.py).
"""
from __future__ import annotations

import argparse
import json
import random
import subprocess
import sys
from dataclasses import dataclass
from datetime import datetime, timezone

import yaml

import baselines
import data
import router_input
import routers
from routers.base import finalize

FREEZE_TAG = "orchestrator-eval-frozen"
FROZEN_PATHS = ["configs/orchestrators.yaml", "configs/pricing.yaml", "experiments/orchestrator_eval"]
# Capability conditions C1-C3 (stage 6): their own tag; the cached embeddings and clusters are frozen with the code.
CAP_FREEZE_TAG = "capcards-frozen"
CAP_FROZEN_PATHS = FROZEN_PATHS + ["configs/capability_cards.yaml"]


def load_config() -> dict:
    return yaml.safe_load(data.ORCH_CONFIG.read_text(encoding="utf-8"))


def require_frozen(tag: str = FREEZE_TAG, paths: list[str] = FROZEN_PATHS, strict: tuple[str, ...] = ()) -> None:
    """Spec rule 3: test is only touched after the freeze tag, with code/config identical to it.
    `strict`: paths under the excluded results folder that must be identical as well."""
    def git(*args):
        return subprocess.run(["git", *args], cwd=data.PROJECT, capture_output=True, text=True)
    if git("rev-parse", "-q", "--verify", f"refs/tags/{tag}").returncode != 0:
        raise SystemExit(f"tag {tag} does not exist: freeze before running on test")
    diff = git("diff", "--quiet", tag, "--", *paths, ":(exclude)experiments/orchestrator_eval/logs",
               ":(exclude)experiments/orchestrator_eval/results", ":(exclude)experiments/orchestrator_eval/fixtures")
    if diff.returncode != 0 or (strict and git("diff", "--quiet", tag, "--", *strict).returncode != 0):
        raise SystemExit(f"config/adapters differ from {tag}; test runs must use the frozen code")


def require_capcards_frozen() -> None:
    require_frozen(CAP_FREEZE_TAG, CAP_FROZEN_PATHS, ("experiments/orchestrator_eval/results/capability",))


def check_budget(inputs: list[router_input.RouterInput], config: dict) -> list[dict]:
    """Laya lengths (before any cut) of every input; stops the run if one is over the shared budget."""
    limit = config["token_budget"]["max_len"]
    lengths = [router_input.laya_lengths(i) for i in inputs]
    over = [(i.task_id, i.card_variant, n) for i, n in zip(inputs, lengths) if max(n.values()) > limit]
    if over:
        raise SystemExit(f"{len(over)} inputs over {limit} Laya tokens, e.g. {over[:3]}: stop and report")
    return lengths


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
        "router_in_tokens_laya": laya_len["generative" if generative else "decision"],
        "usd": d.usd, "latency_s": d.latency_s, "input_hash": inp.input_hash,
        "model": spec.get("model"), "model_version": d.model_version, "provider": spec.get("provider"),
        "called_at": called_at, "extra": d.extra,
    }
    return {"schema": "episode_v1", "episode_id": f"{tag}/{router_id}/{inp.task_id}/p{perm}/r{rep}", "dataset": "mbpp_plus",
            "task_id": inp.task_id, "split": inp.split, "router": router_id, "tag": tag, "perm": perm, "repeat": rep,
            "placement": inp.placement, "design": inp.design, "steps": [step], "outcome": outcome}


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


def verify_subset(n: int = 30) -> list[str]:
    """The 30 test tasks of the Stage 5 checks (matrix lookup and determinism), seed 2026."""
    return sorted(random.Random(data.SEED).sample(list(data.split_ids()["test"]), n), key=lambda t: int(t.split("/")[1]))


@dataclass(frozen=True)
class Group:
    """One log (logs/<tag>/<router>.jsonl): tasks x option rotations x repeats, under one input design.

    order = "rotation": every rotation in `perms`; order = "balanced": the task's own rotation
    (router_input.balanced_rotations). cards_fixed: Workers block stays in canonical order (diagnostic D3).
    """
    tag: str
    split: str
    task_ids: tuple[str, ...]
    perms: tuple[int, ...] = (0,)
    repeats: int = 1
    fixtures: bool = False
    card_variant: str = "t1"
    option_description: str = "empty"
    order: str = "rotation"
    cards_fixed: bool = False

    def rotations(self, task_id: str) -> tuple[int, ...]:
        if self.order == "balanced":
            return (router_input.balanced_rotations(self.split)[task_id],)
        return self.perms


# Main condition after Stage 3 (approved 2026-12-11): no-cost cards, description = worker id, balanced order.
MAIN = {"card_variant": "t1-nocost", "option_description": "id", "order": "balanced"}
# Capability conditions C1-C3: MAIN with another card variant. In order of priority.
CAP_VARIANTS = {"cap_devstats": "t1-devstats", "cap_devknn": "t1-devknn", "cap_devcat": "t1-devcat"}


def session_groups(name: str) -> list[Group]:
    """Every call a router makes in one stage, so a self-hosted model is loaded once per stage."""
    dev = data.split_ids()["dev"]
    sub = tuple(perm_subset(20))
    if name == "stage3":                     # initial design (t1 cards, empty descriptions, fixed order); kept as logged
        return [Group("smoke", "dev", dev[:2], repeats=3, fixtures=True),
                Group("dev", "dev", dev),
                Group("perm", "dev", sub, perms=(1, 2, 3))]   # rotation 0 = the dev log
    if name == "stage3_v2":                  # main condition on dev + diagnostics D1, D3 (report only)
        fix = {"option_description": "id"}
        return [Group("v2_dev", "dev", dev, fixtures=False, **MAIN),
                Group("v2_d1_nocost", "dev", sub, perms=(0, 1, 2, 3), card_variant="t1-nocost", **fix),
                Group("v2_d1_cost", "dev", sub, perms=(0, 1, 2, 3), card_variant="t1", **fix),
                Group("v2_d3", "dev", sub, perms=(1, 2, 3), card_variant="t1-nocost", cards_fixed=True, **fix)]
    if name == "stage5":                     # main condition on test + 30-task determinism rerun
        return [Group("test", "test", data.split_ids()["test"], **MAIN),
                Group("determinism", "test", tuple(verify_subset()), **MAIN)]
    if name == "stage6_smoke":               # capability cards on 5 dev tasks; one tag per variant (episode ids must differ)
        return [Group(f"cap_smoke_{tag[4:]}", "dev", dev[:5], fixtures=True, **{**MAIN, "card_variant": v})
                for tag, v in CAP_VARIANTS.items()]
    if name == "stage6":                     # capability cards on test; C0 = the stage5 logs, not rerun
        return [Group(tag, "test", data.split_ids()["test"], **{**MAIN, "card_variant": v}) for tag, v in CAP_VARIANTS.items()]
    raise SystemExit(f"unknown session {name}")


def done_episodes(tag: str, router_id: str) -> set[str]:
    path = data.LOGS / tag / f"{router_id}.jsonl"
    if not path.exists():
        return set()
    return {json.loads(l)["episode_id"] for l in path.read_text(encoding="utf-8").splitlines() if l.strip()}


def build_input(g: Group, task: data.Task, k: int, placement: str) -> router_input.RouterInput:
    return router_input.build(task, placement, router_input.rotation(k), card_variant=g.card_variant,
                              option_description=g.option_description,
                              card_order=router_input.rotation(0) if g.cards_fixed else None)


def run_router(router_id: str, config: dict, groups: list[Group], stage: int) -> None:
    spec = config["routers"][router_id]
    placement = config["card_placement"]
    tasks = {t.task_id: t for split in data.SPLITS for t in data.tasks(split)}
    jobs = []                                                  # (group, task, rotation, repeat)
    for g in groups:
        done = done_episodes(g.tag, router_id)
        jobs += [(g, tasks[t], p, r) for t in g.task_ids for p in g.rotations(t) for r in range(g.repeats)
                 if f"{g.tag}/{router_id}/{t}/p{p}/r{r}" not in done]
    if not jobs:
        print(f"{router_id}: nothing to do (all episodes already logged)")
        return
    inputs = [build_input(g, t, p, placement) for g, t, p, _ in jobs]
    lengths = check_budget(inputs, config)
    router = routers.build(router_id, config)
    if hasattr(router, "decide_batch"):                        # self-hosted on Modal: one container per session
        decisions = router.decide_batch(inputs)
        stamps = [datetime.now(timezone.utc).isoformat()] * len(inputs)
        spend(stage, "modal", router_id, router.last_meta.get("usd_estimate"),
              {"tags": sorted({g.tag for g in groups}), **router.last_meta})
    else:
        router.decide(inputs[0])                               # warm-up, not logged (latency after warm-up only)
        decisions, stamps = [], []
        for inp in inputs:
            stamps.append(datetime.now(timezone.utc).isoformat())
            decisions.append(router.decide(inp))
    usd = 0.0
    for g in groups:
        path = data.LOGS / g.tag / f"{router_id}.jsonl"
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a", encoding="utf-8") as f:
            for (jg, task, perm, rep), inp, d, stamp, length in zip(jobs, inputs, decisions, stamps, lengths):
                if jg is not g:
                    continue
                d = finalize(d, inp)
                ep = episode(g.tag, router_id, spec, inp, perm, rep, d, length, stamp)
                f.write(json.dumps(ep, ensure_ascii=False) + "\n")
                usd += d.usd or 0.0
                if g.fixtures:
                    save_fixture(router_id, ep, d)
    if spec["adapter"] in ("systemone", "openai_decisions", "openrouter_chat"):
        spend(stage, spec.get("provider", "api"), router_id, usd,
              {"tags": sorted({g.tag for g in groups}), "calls": len(inputs) + 1,
               "note": "usd as reported by the API; warm-up call not included"})
    n_err = sum(d.error_type is not None for d in decisions)
    print(f"{router_id}: {len(jobs)} episodes in {[g.tag for g in groups]} (errors: {n_err})")


SESSIONS = {"stage3": 3, "stage3_v2": 3, "stage5": 5, "stage6_smoke": 6, "stage6": 6}     # session -> stage in spend_log


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--router", nargs="+", required=True)
    ap.add_argument("--session", choices=list(SESSIONS), help="predefined groups of one stage (one model load)")
    ap.add_argument("--split", choices=data.SPLITS)
    ap.add_argument("--tag", help="smoke | dev | perm | test | determinism ...")
    ap.add_argument("--stage", type=int, default=2)
    ap.add_argument("--perms", type=int, nargs="+", default=[0], help="cyclic rotations of the option order")
    ap.add_argument("--perm-subset", type=int, default=0, help="use N dev tasks sampled with seed 2026")
    ap.add_argument("--tasks", nargs="*", help="explicit task ids")
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--repeats", type=int, default=1)
    ap.add_argument("--fixtures", action="store_true", help="save request/response of every call")
    args = ap.parse_args()
    if args.session:
        groups = session_groups(args.session)
        args.stage = SESSIONS[args.session]
    else:
        if not (args.split and args.tag):
            ap.error("--split and --tag are required without --session")
        ids = perm_subset(args.perm_subset) if args.perm_subset else list(data.split_ids()[args.split])
        ids = args.tasks or ids
        ids = ids[:args.limit] if args.limit else ids
        groups = [Group(args.tag, args.split, tuple(ids), tuple(args.perms), args.repeats, args.fixtures)]
    if any(g.split == "test" for g in groups):
        require_capcards_frozen() if args.session == "stage6" else require_frozen()
    config = load_config()
    if config["card_placement"] not in router_input.PLACEMENTS:
        raise SystemExit("card_placement not set: run measure_inputs.py first")
    for router_id in args.router:
        run_router(router_id, config, groups, args.stage)


if __name__ == "__main__":
    sys.exit(main())
