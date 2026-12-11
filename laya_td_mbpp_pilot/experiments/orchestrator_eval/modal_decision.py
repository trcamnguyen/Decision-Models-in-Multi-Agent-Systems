"""Self-hosted decision models on Modal (approved deviation, see CHANGELOG): A2 Drex v1.5 and A3 PPLX decider.

Each model runs with the inference code shipped in its own Hugging Face repo, pinned to one commit.
Requests are scored one at a time after warm-up, so each has its own latency (no network in it).

  download   CPU only: fetch the pinned checkpoint into the shared HF volume (once).
  drex_route L4:        kev `inference.decide` on System One payloads.
  pplx_route A100-80GB: autojev `DecisionModel.predict` on {state, question} rows.

  python -m modal run modal_decision.py::download --which drex|pplx
"""
from __future__ import annotations

import sys
import time

import modal

DREX = {"repo": "nace-ai/drex-v1.5", "revision": "652a34c1ba24f0f6882e0ecb291e05d92b8897f1"}
PPLX = {"repo": "perplexity-ai/pplx-decider-v1.1-27b", "revision": "61eca6f0005b60e4b5f673c51fa2fd0035071314"}
USD_PER_S = {"L4": 0.000206, "A100-80GB": 0.000747}     # modal.com/pricing, looked up 2026-12-11
_CONTAINER_T0 = time.time()

app = modal.App("kltn-orchestrator-decision")
hf_volume = modal.Volume.from_name("kltn-pool-selection-hf")
HF_MOUNT, HF_HOME = "/vol", "/vol/hf"
hf_secret = modal.Secret.from_name("huggingface")

download_image = (modal.Image.debian_slim(python_version="3.12")
                  .uv_pip_install("huggingface-hub==0.36.0", "hf_transfer==0.1.9")
                  .env({"HF_HOME": HF_HOME, "HF_HUB_ENABLE_HF_TRANSFER": "1"}))
# Drex requirements.txt: torch>=2.6,<2.9; transformers>=5.17,<6; pydantic>=2; huggingface_hub>=0.34
drex_image = (modal.Image.debian_slim(python_version="3.12")
              .uv_pip_install("torch==2.8.0", "transformers==5.17.0", "pydantic==2.12.0", "huggingface-hub==1.31.0")
              .env({"HF_HOME": HF_HOME, "HF_HUB_OFFLINE": "1"}))
# PPLX requirements.txt, exact pins as shipped in the repo
pplx_image = (modal.Image.debian_slim(python_version="3.12")
              .uv_pip_install("torch==2.14.0", "torchvision==0.29.0", "transformers==5.17.0", "accelerate==1.15.0",
                              "pillow==12.3.0", "kernels==0.16.1", "flash-linear-attention==0.5.2",
                              "safetensors==0.8.0", "numpy==2.5.3", "huggingface-hub==1.31.0")
              .env({"HF_HOME": HF_HOME, "HF_HUB_OFFLINE": "1"}))


@app.function(image=download_image, volumes={HF_MOUNT: hf_volume}, secrets=[hf_secret], cpu=2.0, memory=4096, timeout=3600)
def download_checkpoint(repo: str, revision: str) -> dict:
    from huggingface_hub import snapshot_download
    t = time.time()
    path = snapshot_download(repo, revision=revision)
    hf_volume.commit()
    return {"repo": repo, "revision": revision, "path": path, "seconds": time.time() - t}


def _local(spec: dict) -> str:
    from huggingface_hub import snapshot_download
    return snapshot_download(spec["repo"], revision=spec["revision"], local_files_only=True)


def _timed_loop(items, call, warmup):
    for item in items[:warmup]:                       # warm-up, not recorded; a failure here shows up again below
        try:
            call(item)
        except Exception:
            pass
    out = []
    for item in items:
        t = time.perf_counter()
        try:
            result, error = call(item), None
        except Exception as exc:                      # recorded per item; never retried
            result, error = None, f"{type(exc).__name__}: {exc}"[:500]
        out.append({"key": item["key"], "result": result, "error": error, "latency_s": time.perf_counter() - t})
    return out


@app.function(image=drex_image, gpu="L4", volumes={HF_MOUNT: hf_volume}, timeout=3600, scaledown_window=10)
def drex_route(items: list[dict], warmup: int = 2) -> dict:
    """items: [{"key", "payload": System One request}] -> kev decide() output per item."""
    import torch
    path = _local(DREX)
    # inference.py finds code/ via Path(__file__).resolve(), which in the HF cache resolves the symlink into
    # blobs/; put the snapshot's code/ on sys.path ourselves (repo code unchanged).
    sys.path[:0] = [path, f"{path}/code"]
    from inference import decide, load
    t = time.time()
    tok, model = load(path)
    load_s = time.time() - t
    results = _timed_loop(items, lambda item: decide(tok, model, item["payload"]), warmup)
    total = time.time() - _CONTAINER_T0
    return {"meta": {**DREX, "gpu_name": torch.cuda.get_device_name(0), "torch": torch.__version__, "load_s": load_s,
                     "total_s": total, "usd_estimate": total * USD_PER_S["L4"]}, "results": results}


@app.function(image=pplx_image, gpu="A100-80GB", volumes={HF_MOUNT: hf_volume}, timeout=3600, scaledown_window=10)
def pplx_route(items: list[dict], warmup: int = 2) -> dict:
    """items: [{"key", "row": {"state", "question"}}] -> autojev answer() + token count per item."""
    import torch
    from pathlib import Path
    path = Path(_local(PPLX))
    sys.path.insert(0, str(path / "source" / "src"))
    from autojev.model import DecisionModel, answer
    t = time.time()
    model = DecisionModel(path, device="cuda")
    load_s = time.time() - t

    def call(item):
        row = item["row"]
        tokens = model.prepare([row]).input_tokens
        probs = model.predict([row], batch_size=1)[0]
        return {"answer": answer(row["question"], probs), "input_tokens": tokens, "raw_probabilities": probs}

    results = _timed_loop(items, call, warmup)
    total = time.time() - _CONTAINER_T0
    return {"meta": {**PPLX, "gpu_name": torch.cuda.get_device_name(0), "torch": torch.__version__, "load_s": load_s,
                     "temperature": model.temperature, "total_s": total, "usd_estimate": total * USD_PER_S["A100-80GB"]},
            "results": results}


@app.local_entrypoint()
def download(which: str = "drex"):
    spec = {"drex": DREX, "pplx": PPLX}[which]
    print(download_checkpoint.remote(spec["repo"], spec["revision"]))
