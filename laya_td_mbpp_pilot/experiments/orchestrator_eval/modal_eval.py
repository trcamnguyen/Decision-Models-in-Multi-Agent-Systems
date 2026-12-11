"""Modal GPU jobs of the orchestrator evaluation (ephemeral `modal run` apps only).

  qwen_route        A6 (constrained: exact sequence log-prob of each option id, normalised over the 4 ids)
                    and A8 (free-form greedy text) with Qwen2.5-7B-Instruct on vLLM, same engine settings
                    as the pool-selection generation. One request at a time, after warm-up, so each
                    call has its own client-side latency.
  calibrate_worker  prefill / decode speed of one pool worker on L4 with the original vLLM settings (spec 6A).

The functions are called from run.py / calibrate.py; weights come from the pool-selection HF volume.
"""
from __future__ import annotations

import json
import sys
import time
from pathlib import Path

import modal

HERE = Path(__file__).resolve().parent
PROJECT = HERE.parents[1] if modal.is_local() else Path("/root")
POOL_DIR = PROJECT / "experiments/pool_selection" if modal.is_local() else Path("/root")
VLLM_VERSION = "0.21.0"
L4_USD_PER_S = 0.000206                      # configs/pool_workers.yaml pricing (modal.com/pricing, 2026-12-10)
_CONTAINER_T0 = time.time()

app = modal.App("kltn-orchestrator-eval")
hf_volume = modal.Volume.from_name("kltn-pool-selection-hf")
HF_MOUNT, HF_HOME = "/vol", "/vol/hf"
image = (modal.Image.from_registry("nvidia/cuda:12.9.0-devel-ubuntu22.04", add_python="3.12")
         .entrypoint([])
         .uv_pip_install(f"vllm=={VLLM_VERSION}", "transformers==5.8.1", "PyYAML==6.0.3")
         .env({"HF_HOME": HF_HOME, "HF_HUB_OFFLINE": "1"})
         .add_local_file(str(PROJECT / "data/private/mbpp_plus.jsonl"), "/data/mbpp_plus.jsonl")
         .add_local_dir(str(PROJECT / "src/slm_mas"), "/root/slm_mas")
         .add_local_dir(str(PROJECT / "prompts"), "/root/prompts")
         .add_local_file(str(PROJECT / "configs/pool_workers.yaml"), "/root/configs/pool_workers.yaml"))


def _engine(model: str, enable_prefix_caching: bool | None = None):
    """vLLM engine with exactly the pool-selection settings (dtype, max_model_len, seed, tokenizer source)."""
    import vllm
    from vllm import LLM
    sys.path.insert(0, "/root")
    from slm_mas.workers.pool import check_tokenizer_roundtrip, load_pool_config, tokenizer_source
    config = load_pool_config("/root/configs/pool_workers.yaml")
    gen = config["generation"]
    if vllm.__version__ != gen["vllm_version"]:
        raise RuntimeError(f"vLLM {vllm.__version__} != {gen['vllm_version']}")
    revision = config["backbones"][model]["revision"]
    tok_path = tokenizer_source(config, model, "/tmp/tokenizers")
    extra = {} if enable_prefix_caching is None else {"enable_prefix_caching": enable_prefix_caching}
    t0 = time.time()
    llm = LLM(model=model, revision=revision, tokenizer=tok_path, tokenizer_revision=revision if tok_path == model else None,
              dtype=gen["dtype"], quantization=None, max_model_len=gen["max_model_len"], seed=gen["seed"],
              generation_config="vllm", gpu_memory_utilization=0.90, **extra)
    check_tokenizer_roundtrip(llm.get_tokenizer())
    import torch
    meta = {"model": model, "revision": revision, "vllm_version": vllm.__version__, "gpu_name": torch.cuda.get_device_name(0),
            "llm_init_s": time.time() - t0, "prefix_caching": enable_prefix_caching}
    return llm, config, meta


# ------------------------------------------------------------------ A6 / A8 router
@app.function(image=image, gpu="L4", volumes={HF_MOUNT: hf_volume}, timeout=3600, scaledown_window=10)
def qwen_route(model: str, items: list[dict], option_ids: list[str], modes: list[str],
               max_new_tokens: int = 16, warmup: int = 2) -> dict:
    """items: [{"key", "prompt_text"}]. Returns per item and mode the router output, tokens and latency."""
    import math
    from vllm import SamplingParams
    from vllm.inputs import TokensPrompt

    # Prefix caching off: cached prefix tokens would carry no prompt logprobs, and A6/A8 latencies
    # should not depend on which request warmed the cache. Every other engine setting is unchanged.
    llm, _, meta = _engine(model, enable_prefix_caching=False)
    tok = llm.get_tokenizer()
    option_tokens = {o: tok.encode(o, add_special_tokens=False) for o in option_ids}
    greedy = SamplingParams(temperature=0, top_p=1, seed=2026, max_tokens=max_new_tokens)
    scoring = SamplingParams(temperature=0, top_p=1, seed=2026, max_tokens=1, prompt_logprobs=1)

    def chat_ids(text):
        return list(tok.apply_chat_template([{"role": "user", "content": text}], tokenize=True,
                                            add_generation_prompt=True, return_dict=False))

    def constrained(ids):
        prompts = [TokensPrompt(prompt_token_ids=ids + option_tokens[o]) for o in option_ids]
        t = time.perf_counter()
        outs = llm.generate(prompts, scoring, use_tqdm=False)
        latency = time.perf_counter() - t
        seq_lp = {}
        for o, out in zip(option_ids, outs):
            # prompt_logprobs[i] is the distribution at position i; read the logprob of the actual id tokens
            pl = out.prompt_logprobs[len(ids):]
            seq_lp[o] = sum(pos[tid].logprob for pos, tid in zip(pl, option_tokens[o]))
        m = max(seq_lp.values())
        z = sum(math.exp(v - m) for v in seq_lp.values())
        probs = {o: math.exp(v - m) / z for o, v in seq_lp.items()}
        return {"probs": probs, "seq_logprobs": seq_lp, "latency_s": latency}

    def freeform(ids):
        t = time.perf_counter()
        out = llm.generate([TokensPrompt(prompt_token_ids=ids)], greedy, use_tqdm=False)[0].outputs[0]
        return {"text": out.text, "out_tokens": len(out.token_ids), "finish_reason": out.finish_reason,
                "latency_s": time.perf_counter() - t}

    for item in items[:warmup]:                        # warm-up, not recorded
        ids = chat_ids(item["prompt_text"])
        if "constrained" in modes:
            constrained(ids)
        if "freeform" in modes:
            freeform(ids)
    results = []
    for item in items:
        ids = chat_ids(item["prompt_text"])
        row = {"key": item["key"], "prompt_tokens": len(ids)}
        if "constrained" in modes:
            row["constrained"] = constrained(ids)
        if "freeform" in modes:
            row["freeform"] = freeform(ids)
        results.append(row)
    meta.update({"option_tokens": option_tokens, "total_s": time.time() - _CONTAINER_T0})
    meta["usd_estimate"] = meta["total_s"] * L4_USD_PER_S
    return {"meta": meta, "results": results}


# ------------------------------------------------------------------ worker speed calibration
@app.function(image=image, gpu="L4", volumes={HF_MOUNT: hf_volume}, timeout=3600, scaledown_window=10)
def calibrate_worker(worker_id: str, task_ids: list[str], warmup: int = 2) -> dict:
    """Per task, sent alone after warm-up: prefill time (max_tokens=1) and full generation time.

    Prefix caching is disabled so the full request does not reuse the prefill-only request's KV cache.
    """
    from vllm import SamplingParams
    from vllm.inputs import TokensPrompt
    sys.path.insert(0, "/root")
    from slm_mas.workers.pool import build_messages, chat_token_ids, load_template, worker_spec

    import yaml
    config = yaml.safe_load(Path("/root/configs/pool_workers.yaml").read_text())
    spec = worker_spec(config, worker_id)
    llm, config, meta = _engine(spec["model"], enable_prefix_caching=False)
    gen = config["generation"]
    tok = llm.get_tokenizer()
    template = load_template(config, spec["prompt_id"])
    prompts = {r["task_id"]: r["prompt"] for r in map(json.loads, Path("/data/mbpp_plus.jsonl").read_text().splitlines())}
    one = SamplingParams(temperature=gen["temperature"], top_p=gen["top_p"], seed=gen["seed"], max_tokens=1)
    full = SamplingParams(temperature=gen["temperature"], top_p=gen["top_p"], seed=gen["seed"],
                          max_tokens=spec["max_new_tokens"], repetition_penalty=1.0)

    def timed(ids, params):
        t = time.perf_counter()
        out = llm.generate([TokensPrompt(prompt_token_ids=ids)], params, use_tqdm=False)[0].outputs[0]
        return time.perf_counter() - t, out

    rows = []
    for i, task_id in enumerate(task_ids[:warmup] + task_ids):
        ids = chat_token_ids(tok, build_messages(config, spec["prompt_id"], prompts[task_id], template))
        t_prefill, _ = timed(ids, one)
        t_total, out = timed(ids, full)
        if i >= warmup:
            rows.append({"task_id": task_id, "prompt_tokens": len(ids), "completion_tokens": len(out.token_ids),
                         "prefill_s": t_prefill, "total_s": t_total, "text": out.text})
    meta.update({"worker_id": worker_id, "total_s": time.time() - _CONTAINER_T0})
    meta["usd_estimate"] = meta["total_s"] * L4_USD_PER_S
    return {"meta": meta, "rows": rows}
