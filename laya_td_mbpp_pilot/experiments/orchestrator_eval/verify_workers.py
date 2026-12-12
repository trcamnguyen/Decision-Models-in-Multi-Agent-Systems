"""Stage 5 - worker verification on 30 test tasks (seed 2026): matrix lookup, latency estimate, deployment eps.

For every pool worker (a superset of the (task, worker) pairs the routers choose):
  batch   rerun exactly the original generation batches that contain the tasks (batch_id and row order of
          pool_selection/main/raw, same function `generate_backbone`), score with EvalPlus and compare Plus
          pass with matrix.csv. Required: 30/30 for the worker each router chose; otherwise stop and report.
  single  one request at a time after warm-up (`calibrate_worker`): measured latency against the estimate
          in / prefill_tps + out / decode_tps (accepted if the median relative error is <= 15%), and the same
          outputs scored, so pass/fail flips against the matrix = eps under single-request deployment.

--split dev is a plumbing rehearsal only: batches are cut down to their dev tasks, so no test task is ever
generated before the freeze, but the batches are then not the original ones and equality is not expected.

  python verify_workers.py --split dev --workers W_A --n 10      # rehearsal
  python verify_workers.py --split test                          # Stage 5 (needs the freeze tag)
  python verify_workers.py --split test --report-only            # recompute the report from the saved outputs

Writes logs/verify_<split>/<worker>.json (outputs, saved before scoring) and results/<split>/worker_verification.json.
"""
from __future__ import annotations

import argparse
import json
import random
import statistics
import sys
from datetime import datetime, timezone

import data
from run import perm_subset, require_frozen, spend, verify_subset

BATCH_SIZE = 100                 # configs/pool_workers.yaml generation.batch_size
MAX_LATENCY_ERROR = 0.15         # spec 6A
ROUTERS = [f"A{i}" for i in range(1, 9)]


def raw_rows(worker: str) -> list[dict]:
    path = data.POOL_DIR / f"main/raw/{worker}.jsonl"
    return [json.loads(l) for l in path.read_text(encoding="utf-8").splitlines() if l.strip()]


def check_tasks(split: str, n: int) -> list[str]:
    if split == "test":
        return verify_subset()
    pool = [t for t in data.split_ids()["dev"] if t not in set(perm_subset(20))]      # not used for calibration
    return sorted(random.Random(data.SEED).sample(pool, n), key=lambda t: int(t.split("/")[1]))


def original_batches(worker: str, tasks: list[str], split: str) -> list[list[str]]:
    """Task ids of every original batch that contains one of `tasks`, in the original order."""
    rows, batches = raw_rows(worker), {}
    for r in rows:
        batches.setdefault(r["batch_id"], []).append(r["task_id"])
    sizes = [len(batches[b]) for b in sorted(batches)]
    if any(s != BATCH_SIZE for s in sizes[:-1]):
        raise SystemExit(f"{worker}: original batch sizes {sizes} are not {BATCH_SIZE}, ..., rest")
    need = [batches[b] for b in sorted(batches) if set(batches[b]) & set(tasks)]
    if split == "dev":
        dev = set(data.split_ids()["dev"])
        need = [[t for t in b if t in dev] for b in need]
    return need


def generate(workers: list[str], tasks: list[str], split: str) -> dict[str, dict]:
    import modal
    import modal_eval
    import modal_pool
    specs = data.worker_specs()
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S")
    tag = f"orch_verify_{split}_{stamp}"             # fresh volume folder: nothing is resumed or overwritten
    plans = {w: original_batches(w, tasks, split) for w in workers}
    # One generate_backbone job per original batch: the same llm.generate calls as the original run.
    args = [(specs[w]["model"], [{"worker_id": w, "run": 1, "log_name": f"{w}_b{k}", "task_ids": b}
                                 for k, b in enumerate(plans[w])], tag, BATCH_SIZE, 0) for w in workers]
    out = {w: {"worker": w, "split": split, "tasks": tasks, "volume_tag": tag,
               "batch_sizes": [len(b) for b in plans[w]]} for w in workers}
    with modal.enable_output(), modal_pool.app.run():
        for w, timing in zip(workers, modal_pool.generate_backbone.starmap(args)):
            rows = []
            for k in range(len(plans[w])):
                blob = b"".join(modal_pool.runs_volume.read_file(f"{tag}/raw/{w}_b{k}.jsonl")).decode("utf-8")
                rows += [json.loads(l) for l in blob.splitlines() if l.strip()]
            out[w].update(batch=rows, batch_timing=timing)
            spend(5 if split == "test" else 4, "modal", f"verify_batch_{w}", modal_pool.gpu_cost(timing["total_s"]),
                  {"split": split, "total_s": timing["total_s"]})
    with modal.enable_output(), modal_eval.app.run():
        for w, r in zip(workers, modal_eval.calibrate_worker.starmap([(w, tasks) for w in workers])):
            out[w].update(single=r["rows"], single_meta=r["meta"])
            spend(5 if split == "test" else 4, "modal", f"verify_single_{w}", r["meta"]["usd_estimate"],
                  {"split": split, "total_s": r["meta"]["total_s"]})
    return out


def score(out: dict[str, dict], split: str) -> None:
    """Plus pass of the checked tasks, for batch and single outputs (failed extraction = fail, as in the matrix)."""
    import modal
    import modal_pool
    sys.path.insert(0, str(data.PROJECT / "src"))
    from slm_mas.workers.pool import extract_last_python_block
    seconds = 0.0
    with modal.enable_output(), modal_pool.app.run():
        for w, o in out.items():
            batch = {r["task_id"]: r["code"] for r in o["batch"] if r["task_id"] in set(o["tasks"])}
            single = {r["task_id"]: extract_last_python_block(r["text"]) for r in o["single"]}
            for name, codes in (("batch", batch), ("single", single)):
                if set(codes) != set(o["tasks"]):
                    raise SystemExit(f"{w} {name}: outputs missing for {set(o['tasks']) - set(codes)}")
                todo = [{"task_id": t, "solution": c} for t, c in codes.items() if c is not None]
                res, s, _ = modal_pool.score_samples(todo) if todo else ({}, 0.0, None)
                seconds += s
                o[f"{name}_pass"] = {t: int(bool(codes[t] is not None and res[t]["plus_pass"])) for t in o["tasks"]}
    spend(5 if split == "test" else 4, "modal", "verify_score",
          modal_pool.cpu_cost(seconds, modal_pool.SCORE_CPU, modal_pool.SCORE_MEMORY_MB), {"split": split, "seconds": seconds})


def worker_report(o: dict) -> dict:
    w, tasks = o["worker"], o["tasks"]
    truth = {t: data.matrix()[t]["pass"][w] for t in tasks}
    raw = {r["task_id"]: r for r in raw_rows(w)}
    batch, single = {r["task_id"]: r for r in o["batch"]}, {r["task_id"]: r for r in o["single"]}
    speed = json.loads((data.RESULTS / "worker_speed.json").read_text(encoding="utf-8"))["workers"][w]
    estimate = {t: r["prompt_tokens"] / speed["prefill_tps"] + r["completion_tokens"] / speed["decode_tps"]
                for t, r in single.items()}
    errors = {t: abs(estimate[t] - r["total_s"]) / r["total_s"] for t, r in single.items()}
    flips = [t for t in tasks if o["single_pass"][t] != truth[t]]
    return {"n": len(tasks), "batch_sizes": o["batch_sizes"],
            "batch_match_matrix": sum(o["batch_pass"][t] == truth[t] for t in tasks),
            "batch_mismatch_tasks": [t for t in tasks if o["batch_pass"][t] != truth[t]],
            "batch_text_identical": sum(batch[t]["raw_output"] == raw[t]["raw_output"] for t in tasks),
            "single_text_identical": sum(single[t]["text"] == raw[t]["raw_output"] for t in tasks),
            "single_flips": {"pass_to_fail": [t for t in flips if truth[t]], "fail_to_pass": [t for t in flips if not truth[t]]},
            "eps_single_request": len(flips) / len(tasks),
            "latency_median_rel_error": statistics.median(errors.values()),
            "latency_estimate_accepted": statistics.median(errors.values()) <= MAX_LATENCY_ERROR,
            "latency_s": {t: {"measured": single[t]["total_s"], "estimated": estimate[t]} for t in tasks}}


def router_report(split: str, out: dict[str, dict]) -> dict:
    """Per router: matrix lookup against the real run of the worker it chose on each checked task."""
    rep = {}
    for r in ROUTERS:
        path = data.LOGS / ("test" if split == "test" else "v2_dev") / f"{r}.jsonl"
        if not path.exists():
            continue
        eps = {e["task_id"]: e["outcome"]
               for e in map(json.loads, filter(str.strip, path.read_text(encoding="utf-8").splitlines()))}
        match = flips = n = invalid = 0
        for t in next(iter(out.values()))["tasks"]:
            o = eps.get(t)
            if o is None or (not o["invalid"] and o["worker"] not in out):
                continue                             # not decided yet, or worker outside a partial rehearsal
            n += 1
            if o["invalid"]:                         # no worker to run: counted wrong by definition
                invalid += 1
                match += 1
                continue
            match += out[o["worker"]]["batch_pass"][t] == o["pass"]
            flips += out[o["worker"]]["single_pass"][t] != o["pass"]
        rep[r] = {"n": n, "match": match, "single_request_flips": flips, "invalid_decisions": invalid}
    return rep


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--split", choices=data.SPLITS, required=True)
    ap.add_argument("--workers", nargs="+", default=list(data.pool()), choices=data.pool())
    ap.add_argument("--n", type=int, default=10, help="dev rehearsal only; test always uses the 30 fixed tasks")
    ap.add_argument("--report-only", action="store_true")
    args = ap.parse_args()
    if args.split == "test":
        require_frozen()
    folder = data.LOGS / f"verify_{args.split}"
    if args.report_only:
        out = {w: json.loads((folder / f"{w}.json").read_text(encoding="utf-8")) for w in args.workers}
    else:
        if any((folder / f"{w}.json").exists() for w in args.workers):
            raise SystemExit(f"{folder} already has outputs for these workers: use --report-only")
        out = generate(args.workers, check_tasks(args.split, args.n), args.split)
        folder.mkdir(parents=True, exist_ok=True)

        def save():
            for w, o in out.items():
                (folder / f"{w}.json").write_text(json.dumps(o, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
        save()                                       # GPU outputs are kept even if scoring fails
        score(out, args.split)
        save()
    workers, by_router = {w: worker_report(o) for w, o in out.items()}, router_report(args.split, out)
    ok = all(r["batch_match_matrix"] == r["n"] for r in workers.values())
    latency_ok = all(r["latency_estimate_accepted"] for r in workers.values())
    report = {"split": args.split, "tasks": next(iter(out.values()))["tasks"], "original_batches": args.split == "test",
              "matrix_check_ok": ok, "latency_check_ok": latency_ok, "workers": workers, "routers": by_router}
    path = data.RESULTS / args.split / "worker_verification.json"
    path.write_text(json.dumps(report, indent=1) + "\n", encoding="utf-8")
    for w, r in workers.items():
        f = r["single_flips"]
        print(f"{w}: batch = matrix {r['batch_match_matrix']}/{r['n']} (text identical {r['batch_text_identical']}); single: "
              f"flips {len(f['pass_to_fail'])} pass->fail, {len(f['fail_to_pass'])} fail->pass, text identical "
              f"{r['single_text_identical']}; latency median error {r['latency_median_rel_error']:.1%}")
    for r, v in by_router.items():
        print(f"{r}: lookup = real run {v['match']}/{v['n']}, single-request flips {v['single_request_flips']}")
    if args.split == "test" and not (ok and latency_ok):
        raise SystemExit("verification failed: stop and report")


if __name__ == "__main__":
    main()
