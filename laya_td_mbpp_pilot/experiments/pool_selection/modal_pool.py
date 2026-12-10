"""Job Modal cho thí nghiệm chọn pool (trục MBPP+).

Chỉ dùng `modal run` (app tạm thời), không `modal deploy`.
  - download : tải trọng số các backbone vào Volume bằng function CHỈ CPU (mục 3.4).
  - score_canonical : kiểm tra function chấm điểm CPU bằng lời giải tham chiếu (GĐ1 mục 9).
Function chấm điểm dùng lại slm_mas.evaluation.container_runner (EvalPlus 0.3.1) và
slm_mas.evaluation.evalplus_adapter.parse_results của framework.

Dùng (từ thư mục laya_td_mbpp_pilot):
  python -m modal run experiments/pool_selection/modal_pool.py::download --workers W_A,W_B,W_D,W_E
  python -m modal run experiments/pool_selection/modal_pool.py::score_canonical --n 5
"""
from datetime import datetime, timezone
import json
from pathlib import Path
import sys
import time

import modal

HERE = Path(__file__).resolve().parent
# Trong container, file này nằm ở /root/modal_pool.py: chỉ tính đường dẫn dự án khi chạy local.
PROJECT = HERE.parents[1] if modal.is_local() else Path("/root")
DATASET_LOCAL = PROJECT / "data/private/mbpp_plus.jsonl"
COST_LOG = HERE / "cost_log.json"
SCORE_CPU, SCORE_MEMORY_MB = 1.0, 2048
DOWNLOAD_CPU, DOWNLOAD_MEMORY_MB = 1.0, 2048

app = modal.App("kltn-pool-selection")
hf_volume = modal.Volume.from_name("kltn-pool-selection-hf", create_if_missing=True)
HF_MOUNT = "/vol"
HF_HOME = f"{HF_MOUNT}/hf"

download_image = (modal.Image.debian_slim(python_version="3.12")
                  .uv_pip_install("huggingface-hub==0.36.0", "hf_transfer==0.1.9")
                  .env({"HF_HOME": HF_HOME, "HF_HUB_ENABLE_HF_TRANSFER": "1"}))

score_image = (modal.Image.debian_slim(python_version="3.11")
               .pip_install("evalplus==0.3.1", "PyYAML==6.0.3")
               .env({"PYTHONDONTWRITEBYTECODE": "1"})
               .add_local_file(str(DATASET_LOCAL), "/data/mbpp_plus.jsonl")
               .add_local_dir(str(PROJECT / "src/slm_mas"), "/root/slm_mas"))


# ---------------------------------------------------------------- download (CPU only)
@app.function(image=download_image, volumes={HF_MOUNT: hf_volume}, cpu=DOWNLOAD_CPU,
              memory=DOWNLOAD_MEMORY_MB, timeout=3600)
def download_weights(model: str, revision: str):
    from huggingface_hub import HfApi, snapshot_download
    start = time.monotonic()
    files = HfApi().list_repo_files(model, revision=revision)
    weights = ["*.safetensors"] if any(f.endswith(".safetensors") for f in files) else ["*.bin"]
    path = snapshot_download(model, revision=revision, allow_patterns=["*.json", "*.txt", "*.jinja", "*.model", *weights],
                             ignore_patterns=["original/*"])
    hf_volume.commit()
    size = sum(p.stat().st_size for p in Path(path).rglob("*") if p.is_file())
    return {"model": model, "revision": revision, "path": path, "bytes": size, "wall_seconds": time.monotonic() - start}


# ---------------------------------------------------------------- scoring (CPU only)
@app.function(image=score_image, cpu=SCORE_CPU, memory=SCORE_MEMORY_MB, timeout=3600)
def score_batch(samples: list):
    """Chấm một lô {"task_id", "solution"} bằng EvalPlus 0.3.1 (container_runner của framework)."""
    import inspect
    import tempfile
    sys.path.insert(0, "/root")
    from slm_mas.evaluation import container_runner
    # KHÔNG import evalplus trước container_runner.main: evalplus đọc MBPP_OVERRIDE_PATH lúc import.
    start = time.monotonic()
    with tempfile.TemporaryDirectory() as root:
        root = Path(root)
        for sub in ["input", "output", "work"]:
            (root / sub).mkdir()
        (root / "input/samples.jsonl").write_text("\n".join(json.dumps(s) for s in samples) + "\n")
        container_runner.main(root / "input", "/data/mbpp_plus.jsonl", root / "output", root / "work")
        raw = json.loads((root / "output/results.json").read_text())
    from evalplus.evaluate import evaluate
    params = {k: v.default for k, v in inspect.signature(evaluate).parameters.items()
              if k in ("min_time_limit", "gt_time_limit_factor", "mini", "noextreme")}
    return {"raw": raw, "evalplus_defaults": params, "wall_seconds": time.monotonic() - start}


def score_samples(samples, chunk=25):
    """Chia lô và chấm song song trên CPU; trả về {task_id: {base_pass, plus_pass, ...}} và chi phí."""
    sys.path.insert(0, str(PROJECT / "src"))
    from slm_mas.evaluation.evalplus_adapter import parse_results
    chunks = [samples[i:i + chunk] for i in range(0, len(samples), chunk)]
    results, seconds, params = {}, 0.0, None
    for part, out in zip(chunks, score_batch.map(chunks)):
        results.update(parse_results(out["raw"], part))
        seconds += out["wall_seconds"]
        params = out["evalplus_defaults"]
    return results, seconds, params


# ---------------------------------------------------------------- cost log
def cpu_cost(seconds, cpu, memory_mb):
    import yaml
    price = yaml.safe_load((PROJECT / "configs/pool_workers.yaml").read_text(encoding="utf-8"))["pricing"]
    return seconds * (cpu * price["cpu_usd_per_core_second"] + memory_mb / 1024 * price["memory_usd_per_gib_second"])


def log_cost(entry):
    log = json.loads(COST_LOG.read_text(encoding="utf-8")) if COST_LOG.exists() else {"entries": []}
    entry["timestamp"] = datetime.now(timezone.utc).isoformat()
    log["entries"].append(entry)
    log["total_usd_estimate"] = round(sum(e["usd_estimate"] for e in log["entries"]), 6)
    COST_LOG.write_text(json.dumps(log, indent=1) + "\n", encoding="utf-8", newline="\n")
    print(f"cost: +${entry['usd_estimate']:.4f}, total ${log['total_usd_estimate']:.4f}")


# ---------------------------------------------------------------- entrypoints
@app.local_entrypoint()
def download(workers: str = "W_A,W_B,W_C,W_D,W_E"):
    sys.path.insert(0, str(PROJECT / "src"))
    from slm_mas.workers.pool import load_pool_config, worker_spec
    config = load_pool_config()
    specs = {}
    for wid in workers.split(","):
        spec = worker_spec(config, wid)
        specs[(spec["model"], spec["revision"])] = spec
    args = list(specs)
    for result in download_weights.starmap(args):
        print(f"{result['model']}@{result['revision'][:7]}: {result['bytes'] / 1e9:.1f} GB in {result['wall_seconds']:.0f}s")
        log_cost({"stage": 1, "kind": "cpu_download", "model": result["model"], "seconds": result["wall_seconds"],
                  "usd_estimate": cpu_cost(result["wall_seconds"], DOWNLOAD_CPU, DOWNLOAD_MEMORY_MB)})


@app.local_entrypoint()
def score_canonical(n: int = 5):
    split = json.loads((HERE / "split.json").read_text(encoding="utf-8"))
    rows = {r["task_id"]: r for r in map(json.loads, DATASET_LOCAL.read_text(encoding="utf-8").splitlines())}
    ids = split["dev"][:n]
    samples = [{"task_id": t, "solution": rows[t]["canonical_solution"]} for t in ids]
    results, seconds, params = score_samples(samples)
    for t in ids:
        print(t, results[t]["base_pass"], results[t]["plus_pass"])
    ok = all(results[t]["base_pass"] and results[t]["plus_pass"] for t in ids)
    (HERE / "scorer_check.json").write_text(json.dumps(
        {"task_ids": ids, "results": results, "all_pass": ok, "evalplus_version": "0.3.1",
         "evalplus_defaults": params, "cpu": SCORE_CPU, "memory_mb": SCORE_MEMORY_MB}, indent=1) + "\n",
        encoding="utf-8", newline="\n")
    log_cost({"stage": 1, "kind": "cpu_score_canonical", "seconds": seconds,
              "usd_estimate": cpu_cost(seconds, SCORE_CPU, SCORE_MEMORY_MB)})
    print("ALL PASS" if ok else "SCORER CHECK FAILED")
    if not ok:
        raise SystemExit(1)
