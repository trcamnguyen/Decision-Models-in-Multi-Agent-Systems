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
# HF_TOKEN cho model gated (Llama-3.1); tạo bằng `modal secret create huggingface HF_TOKEN=...`.
hf_secret = modal.Secret.from_name("huggingface")

download_image = (modal.Image.debian_slim(python_version="3.12")
                  .uv_pip_install("huggingface-hub==0.36.0", "hf_transfer==0.1.9")
                  .env({"HF_HOME": HF_HOME, "HF_HUB_ENABLE_HF_TRANSFER": "1"}))

score_image = (modal.Image.debian_slim(python_version="3.11")
               .pip_install("evalplus==0.3.1", "PyYAML==6.0.3")
               .env({"PYTHONDONTWRITEBYTECODE": "1"})
               .add_local_file(str(DATASET_LOCAL), "/data/mbpp_plus.jsonl")
               .add_local_dir(str(PROJECT / "src/slm_mas"), "/root/slm_mas"))


# ---------------------------------------------------------------- download (CPU only)
@app.function(image=download_image, volumes={HF_MOUNT: hf_volume}, secrets=[hf_secret], cpu=DOWNLOAD_CPU,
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


@app.function(image=download_image.uv_pip_install("transformers==5.8.1", "jinja2", "PyYAML==6.0.3")
              .add_local_file(str(DATASET_LOCAL), "/data/mbpp_plus.jsonl")
              .add_local_dir(str(PROJECT / "src/slm_mas"), "/root/slm_mas")
              .add_local_dir(str(PROJECT / "prompts"), "/root/prompts")
              .add_local_file(str(PROJECT / "configs/pool_workers.yaml"), "/root/configs/pool_workers.yaml"),
              volumes={HF_MOUNT: hf_volume}, cpu=DOWNLOAD_CPU, memory=DOWNLOAD_MEMORY_MB, timeout=1800)
def prompt_lengths(worker_id: str):
    """Giống check_prompts.py nhưng chạy trên Modal CPU, dùng tokenizer đã có trong Volume (model gated)."""
    import os
    os.environ["HF_HUB_OFFLINE"] = "1"
    sys.path.insert(0, "/root")
    from transformers import AutoTokenizer
    from slm_mas.workers.pool import (build_messages, chat_token_ids, check_tokenizer_roundtrip, load_pool_config,
                                      load_template, tokenizer_source, worker_spec)
    start = time.monotonic()
    config = load_pool_config("/root/configs/pool_workers.yaml")
    spec = worker_spec(config, worker_id)
    source = tokenizer_source(config, spec["model"], "/tmp/tokenizers")
    tok = AutoTokenizer.from_pretrained(source, **({} if source != spec["model"] else {"revision": spec["revision"]}))
    check_tokenizer_roundtrip(tok)
    template = load_template(config, spec["prompt_id"])
    rows = [json.loads(l) for l in Path("/data/mbpp_plus.jsonl").read_text().splitlines() if l.strip()]
    lengths = {r["task_id"]: len(chat_token_ids(tok, build_messages(config, spec["prompt_id"], r["prompt"], template)))
               for r in rows}
    worst = max(lengths, key=lengths.get)
    limit = config["generation"]["max_model_len"]
    return {"status": "ok", "max_prompt_tokens": lengths[worst], "worst_task": worst, "max_new_tokens": spec["max_new_tokens"],
            "over_limit": [t for t, n in lengths.items() if n + spec["max_new_tokens"] > limit],
            "source": "modal_cpu_volume_tokenizer", "wall_seconds": time.monotonic() - start}


# ---------------------------------------------------------------- scoring (CPU only)
@app.function(image=score_image, cpu=SCORE_CPU, memory=SCORE_MEMORY_MB, timeout=3600)
def score_batch(samples: list):
    """Chấm một lô {"task_id", "solution"} bằng EvalPlus 0.3.1 (container_runner của framework)."""
    import inspect
    import tempfile
    start = time.monotonic()
    with tempfile.TemporaryDirectory() as root:
        root = Path(root)
        for sub in ["input", "output", "work"]:
            (root / sub).mkdir()
        (root / "input/samples.jsonl").write_text("\n".join(json.dumps(s) for s in samples) + "\n")
        # Tiến trình riêng cho mỗi lô: evalplus đọc MBPP_OVERRIDE_PATH lúc import, và Modal có thể
        # dùng lại container giữa các lô (giống mỗi lô một container Docker mới trong pilot).
        import subprocess
        subprocess.run([sys.executable, "-c", "import sys; sys.path.insert(0, '/root'); "
                        "from slm_mas.evaluation import container_runner as c; c.main(*sys.argv[1:])",
                        str(root / "input"), "/data/mbpp_plus.jsonl", str(root / "output"), str(root / "work")],
                       check=True)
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


@app.local_entrypoint()
def check_prompt_lengths(workers: str = "W_F"):
    path = HERE / "prompt_check.json"
    report = json.loads(path.read_text(encoding="utf-8"))
    for wid, result in zip(workers.split(","), prompt_lengths.map(workers.split(","))):
        seconds = result.pop("wall_seconds")
        report["workers"][wid] = result
        print(wid, result)
        log_cost({"stage": 1, "kind": "cpu_prompt_check", "worker": wid, "seconds": seconds,
                  "usd_estimate": cpu_cost(seconds, DOWNLOAD_CPU, DOWNLOAD_MEMORY_MB)})
    path.write_text(json.dumps(report, indent=1) + "\n", encoding="utf-8", newline="\n")
    if any(report["workers"][w]["over_limit"] for w in workers.split(",")):
        raise SystemExit(1)


# ================================================================ GPU generation (GĐ2–3)
# Sinh batch offline bằng vllm.LLM(...).generate (mục 3.1). Mỗi backbone nạp MỘT lần cho mọi
# worker dùng nó (W_B, W_C, W_B rerun cùng container – mục 3.3). Prompt và trích xuất code đi
# qua slm_mas.workers.pool, cùng hàm với orchestrator. Log ghi sau MỖI lô và commit Volume,
# chạy lại thì bỏ qua (task_id, worker_id, run) đã có (mục 3.2).
_CONTAINER_T0 = time.time()
runs_volume = modal.Volume.from_name("kltn-pool-selection-runs", create_if_missing=True)
RUNS_MOUNT = "/runs"
VLLM_VERSION = "0.21.0"

gen_image = (modal.Image.from_registry("nvidia/cuda:12.9.0-devel-ubuntu22.04", add_python="3.12")
             .entrypoint([])
             .uv_pip_install(f"vllm=={VLLM_VERSION}", "transformers==5.8.1", "PyYAML==6.0.3")
             .env({"HF_HOME": HF_HOME, "HF_HUB_OFFLINE": "1"})
             .add_local_file(str(DATASET_LOCAL), "/data/mbpp_plus.jsonl")
             .add_local_file(str(HERE / "split.json"), "/root/split.json")
             .add_local_dir(str(PROJECT / "src/slm_mas"), "/root/slm_mas")
             .add_local_dir(str(PROJECT / "prompts"), "/root/prompts")
             .add_local_file(str(PROJECT / "configs/pool_workers.yaml"), "/root/configs/pool_workers.yaml"))


def _read_log(path):
    if not path.exists():
        return []
    return [json.loads(l) for l in path.read_text().splitlines() if l.strip()]


@app.function(image=gen_image, gpu="L4", volumes={HF_MOUNT: hf_volume, RUNS_MOUNT: runs_volume},
              timeout=3600, scaledown_window=10, retries=modal.Retries(max_retries=2, initial_delay=5.0))
def generate_backbone(model: str, jobs: list, tag: str, batch_size: int = 100, stop_after_batches: int = 0):
    """jobs: [{"worker_id", "run", "log_name", "task_ids"(thứ tự sinh)}]; tất cả dùng chung `model`."""
    import torch
    import vllm
    from vllm import LLM, SamplingParams
    from vllm.inputs import TokensPrompt
    sys.path.insert(0, "/root")
    from slm_mas.workers.pool import (build_messages, chat_token_ids, check_tokenizer_roundtrip, extract_last_python_block,
                                      load_pool_config, load_template, tokenizer_source, worker_spec)

    root = Path(RUNS_MOUNT) / tag
    (root / "raw").mkdir(parents=True, exist_ok=True)
    attempts_path = root / f"attempts_{model.replace('/', '__')}.json"
    # Modal giữ nguyên function call id khi tự retry (preemption/lỗi hạ tầng): đếm số lần thử của call này.
    attempts = json.loads(attempts_path.read_text()) if attempts_path.exists() else {}
    call_id = modal.current_function_call_id() or "local"
    attempts.setdefault(call_id, []).append(datetime.now(timezone.utc).isoformat())
    attempts_path.write_text(json.dumps(attempts))
    runs_volume.commit()
    infra_retries = len(attempts[call_id]) - 1

    config = load_pool_config("/root/configs/pool_workers.yaml")
    gen = config["generation"]
    if vllm.__version__ != gen["vllm_version"]:
        raise RuntimeError(f"vLLM {vllm.__version__} != {gen['vllm_version']}")
    split = json.loads(Path("/root/split.json").read_text())
    split_of = {**{t: "dev" for t in split["dev"]}, **{t: "test" for t in split["test"]}, **{t: "excluded" for t in split["excluded"]}}
    prompts = {r["task_id"]: r["prompt"] for r in map(json.loads, Path("/data/mbpp_plus.jsonl").read_text().splitlines())}
    revision = config["backbones"][model]["revision"]

    t_load = time.time()
    tokenizer_path = tokenizer_source(config, model, "/tmp/tokenizers")
    llm = LLM(model=model, revision=revision, tokenizer=tokenizer_path,
              tokenizer_revision=revision if tokenizer_path == model else None, dtype=gen["dtype"], quantization=None, max_model_len=gen["max_model_len"],
              seed=gen["seed"], generation_config="vllm", gpu_memory_utilization=0.90)
    tokenizer = llm.get_tokenizer()
    check_tokenizer_roundtrip(tokenizer)
    t_loaded = time.time()
    gpu_name = torch.cuda.get_device_name(0)
    timing = {"model": model, "container_start_to_loaded_s": t_loaded - _CONTAINER_T0, "llm_init_s": t_loaded - t_load,
              "jobs": [], "gpu": gpu_name, "tokenizer": type(tokenizer).__name__, "vllm_version": vllm.__version__, "infra_retries": infra_retries}
    batches_done = 0
    for job in jobs:
        spec = worker_spec(config, job["worker_id"])
        if spec["model"] != model:
            raise RuntimeError("job/backbone mismatch")
        template = load_template(config, spec["prompt_id"])
        params = SamplingParams(temperature=gen["temperature"], top_p=gen["top_p"], seed=gen["seed"],
                                max_tokens=spec["max_new_tokens"], repetition_penalty=1.0)
        log_path = root / "raw" / f"{job['log_name']}.jsonl"
        done = {(r["task_id"], r["worker_id"], r["run"]) for r in _read_log(log_path)}
        todo = [t for t in job["task_ids"] if (t, job["worker_id"], job["run"]) not in done]
        t_job = time.time()
        for b in range(0, len(todo), batch_size):
            batch = todo[b:b + batch_size]
            ids = [chat_token_ids(tokenizer, build_messages(config, spec["prompt_id"], prompts[t], template)) for t in batch]
            if max(len(i) for i in ids) + spec["max_new_tokens"] > gen["max_model_len"]:
                raise RuntimeError("prompt exceeds max_model_len")  # không cắt prompt
            outputs = llm.generate([TokensPrompt(prompt_token_ids=i) for i in ids], params, use_tqdm=False)
            batch_id = len(done) // batch_size + b // batch_size + 1
            with log_path.open("a") as f:
                for t, i, out in zip(batch, ids, outputs):
                    o = out.outputs[0]
                    code = extract_last_python_block(o.text)
                    f.write(json.dumps({
                        "task_id": t, "split": split_of[t], "worker_id": job["worker_id"], "model": model,
                        "revision": revision, "prompt_id": spec["prompt_id"], "run": job["run"], "raw_output": o.text,
                        "code": code, "extraction_failed": code is None, "finish_reason": o.finish_reason,
                        "pass_base": None, "pass_plus": None, "error_type": "extraction_failed" if code is None else None,
                        "prompt_tokens": len(i), "completion_tokens": len(o.token_ids), "infra_retries": infra_retries,
                        "batch_id": batch_id, "vllm_version": vllm.__version__, "gpu": "L4", "gpu_name": gpu_name,
                        "timestamp": datetime.now(timezone.utc).isoformat()}) + "\n")
            runs_volume.commit()
            batches_done += 1
            if stop_after_batches and batches_done >= stop_after_batches:
                timing["jobs"].append({"log_name": job["log_name"], "generated": b + len(batch), "gen_s": time.time() - t_job})
                timing["interrupted"] = True
                timing["total_s"] = time.time() - _CONTAINER_T0
                return timing
        timing["jobs"].append({"log_name": job["log_name"], "generated": len(todo), "gen_s": time.time() - t_job})
    timing["total_s"] = time.time() - _CONTAINER_T0
    return timing


def plan_jobs(task_ids, rerun_ids):
    """Gom job theo backbone. W_B rerun: dev đã xáo bằng seed 2026, run=2, log riêng."""
    import random
    sys.path.insert(0, str(PROJECT / "src"))
    from slm_mas.workers.pool import load_pool_config
    config = load_pool_config()
    by_model = {}
    for w in config["workers"]:
        by_model.setdefault(w["model"], []).append({"worker_id": w["id"], "run": 1, "log_name": w["id"], "task_ids": task_ids})
        if w["id"] == "W_B" and rerun_ids:
            shuffled = list(rerun_ids)
            random.Random(2026).shuffle(shuffled)
            by_model[w["model"]].append({"worker_id": "W_B", "run": 2, "log_name": "W_B_rerun", "task_ids": shuffled})
    return config, by_model


def gpu_cost(seconds):
    import yaml
    price = yaml.safe_load((PROJECT / "configs/pool_workers.yaml").read_text(encoding="utf-8"))["pricing"]
    return seconds * price["l4_usd_per_second"]


@app.local_entrypoint()
def generate(tag: str = "smoke", n_dev: int = 5, batch_size: int = 100, stop_after_batches: int = 0,
             models: str = "", parallel: bool = False):
    """tag=smoke: n_dev bài dev đầu (cố định) + W_B rerun trên chúng; tag=main: 378 bài + W_B rerun trên 100 dev."""
    split = json.loads((HERE / "split.json").read_text(encoding="utf-8"))
    if tag == "main":
        rows = DATASET_LOCAL.read_text(encoding="utf-8").splitlines()
        task_ids = sorted((json.loads(l)["task_id"] for l in rows if l.strip()), key=lambda t: int(t.split("/")[-1]))
        rerun_ids = split["dev"]
    else:
        task_ids = rerun_ids = split["dev"][:n_dev]
    config, by_model = plan_jobs(task_ids, rerun_ids)
    selected = [m for m in by_model if not models or m in models.split(",")]
    budget = config["budget"]["ceiling_usd"] * config["budget"]["stop_fraction"]
    args = [(m, by_model[m], tag, batch_size, stop_after_batches) for m in selected]
    results = generate_backbone.starmap(args) if parallel else (generate_backbone.remote(*a) for a in args)
    for timing in results:
        gen_s = sum(j["gen_s"] for j in timing["jobs"])
        print(json.dumps(timing))
        log_cost({"stage": 2 if tag == "smoke" else 3, "kind": "gpu_generate", "tag": tag, "model": timing["model"],
                  "seconds": timing["total_s"], "load_s": timing["container_start_to_loaded_s"], "gen_s": gen_s,
                  "jobs": timing["jobs"], "infra_retries": timing["infra_retries"], "interrupted": timing.get("interrupted", False),
                  "vllm_version": timing["vllm_version"], "gpu_name": timing["gpu"], "usd_estimate": gpu_cost(timing["total_s"])})
        total = json.loads(COST_LOG.read_text(encoding="utf-8"))["total_usd_estimate"]
        if total >= budget:
            raise SystemExit(f"Chi phí tích lũy ${total:.2f} chạm {budget:.2f} (80% trần) – dừng")


@app.local_entrypoint()
def score(tag: str = "smoke"):
    """Tải log thô từ Volume, chấm các dòng chưa chấm trên Modal CPU, ghi experiments/pool_selection/<tag>/raw/."""
    out_dir = HERE / tag / "raw"
    out_dir.mkdir(parents=True, exist_ok=True)
    names = [e.path.split("/")[-1] for e in runs_volume.listdir(f"{tag}/raw")]
    records = {}
    for name in names:
        data = b"".join(runs_volume.read_file(f"{tag}/raw/{name}")).decode("utf-8")
        local = {}
        local_path = out_dir / name
        if local_path.exists():
            for r in map(json.loads, local_path.read_text(encoding="utf-8").splitlines()):
                local[(r["task_id"], r["worker_id"], r["run"])] = r
        records[name] = [local.get((r["task_id"], r["worker_id"], r["run"]), r)
                         for r in map(json.loads, data.splitlines()) if r]
    todo = [r for rs in records.values() for r in rs if r["pass_plus"] is None and not r["extraction_failed"]]
    # Mỗi (task, solution) là một mẫu; EvalPlus cần task_id duy nhất trong một lô nên chia theo worker/run.
    groups = {}
    for r in todo:
        groups.setdefault((r["worker_id"], r["run"]), []).append(r)
    seconds = 0.0
    for (wid, run), rs in groups.items():
        results, s, _ = score_samples([{"task_id": r["task_id"], "solution": r["code"]} for r in rs])
        seconds += s
        for r in rs:
            res = results[r["task_id"]]
            r["pass_base"], r["pass_plus"] = res["base_pass"], res["plus_pass"]
            r["error_type"] = None if res["plus_pass"] else "failed_tests"
    for rs in records.values():
        for r in rs:
            if r["extraction_failed"]:
                r["pass_base"] = r["pass_plus"] = False
    for name, rs in records.items():
        (out_dir / name).write_text("".join(json.dumps(r) + "\n" for r in rs), encoding="utf-8", newline="\n")
        print(name, len(rs), "rows")
    if todo:
        log_cost({"stage": 2 if tag == "smoke" else 3, "kind": "cpu_score", "tag": tag, "samples": len(todo),
                  "seconds": seconds, "usd_estimate": cpu_cost(seconds, SCORE_CPU, SCORE_MEMORY_MB)})
