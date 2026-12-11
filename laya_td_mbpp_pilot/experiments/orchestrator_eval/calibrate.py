"""Stage 2 - prefill / decode speed of the 4 pool workers on L4 (spec 6A, worker latency step 1).

Each request is sent alone after warm-up, with the original vLLM settings (prefix caching off so the
full request does not reuse the prefill-only one). Speeds are medians over 20 dev tasks (seed 2026):
  prefill_tps = prompt_tokens / prefill_s          (prefill_s = time of a max_tokens=1 request)
  decode_tps  = (completion_tokens - 1) / (total_s - prefill_s)
Worker latency estimate used later:  in / prefill_tps + out / decode_tps  (validated in Stage 5).

Writes results/worker_speed.json.   Usage:  python calibrate.py [--n 20]
"""
from __future__ import annotations

import argparse
import json
import statistics
from datetime import datetime, timezone

import modal

import data
from modal_eval import app, calibrate_worker
from run import perm_subset, spend


def summarise(worker: str, out: dict) -> dict:
    raw = data.worker_tokens()[worker]
    rows = out["rows"]
    pre = [r["prompt_tokens"] / r["prefill_s"] for r in rows]
    dec = [(r["completion_tokens"] - 1) / (r["total_s"] - r["prefill_s"]) for r in rows if r["completion_tokens"] > 1]
    p_tps, d_tps = statistics.median(pre), statistics.median(dec)
    errors = [abs(r["prompt_tokens"] / p_tps + r["completion_tokens"] / d_tps - r["total_s"]) / r["total_s"] for r in rows]
    return {
        "prefill_tps": p_tps, "decode_tps": d_tps,
        "in_sample_median_rel_error": statistics.median(errors),
        "prompt_tokens_match_raw": sum(r["prompt_tokens"] == raw[r["task_id"]][0] for r in rows),
        "completion_tokens_match_raw": sum(r["completion_tokens"] == raw[r["task_id"]][1] for r in rows),
        "n": len(rows), "meta": out["meta"],
        "rows": [{k: v for k, v in r.items() if k != "text"} for r in rows],
    }


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--n", type=int, default=20)
    args = ap.parse_args()
    tasks = perm_subset(args.n)
    workers = list(data.pool())
    with modal.enable_output(), app.run():
        outs = list(calibrate_worker.starmap([(w, tasks) for w in workers]))
    result = {"measured_at": datetime.now(timezone.utc).isoformat(), "tasks": tasks, "gpu": "L4",
              "method": __doc__.split("\n\n")[1], "workers": {w: summarise(w, o) for w, o in zip(workers, outs)}}
    (data.RESULTS / "worker_speed.json").write_text(json.dumps(result, indent=1) + "\n", encoding="utf-8")
    for w, o in zip(workers, outs):
        s = result["workers"][w]
        spend(2, "modal", f"calibrate_{w}", o["meta"]["usd_estimate"], {"total_s": o["meta"]["total_s"]})
        print(f"{w}: prefill {s['prefill_tps']:.0f} tok/s, decode {s['decode_tps']:.1f} tok/s, in-sample err "
              f"{s['in_sample_median_rel_error']:.1%}, tokens match raw {s['completion_tokens_match_raw']}/{s['n']}, "
              f"usd {o['meta']['usd_estimate']:.3f}")


if __name__ == "__main__":
    main()
